"""
SPEC-026 / ADR-011 — El procesador de modelos 3D de esta instancia.

    python manage.py procesar_modelos_3d --esperar      # el servicio: mira la cola cada 5 s
    python manage.py procesar_modelos_3d --pendientes   # procesa lo que haya en cola y termina
    python manage.py procesar_modelos_3d --plato 12     # solo el trabajo de ese plato
    python manage.py procesar_modelos_3d --limpiar      # retirados vencidos y huérfanos

Uno por instancia (un restaurante = una base, SPEC-009). En desarrollo es la cuarta terminal
(GUION-DEMO.md); en producción, un servicio de systemd con la memoria y la red acotadas. Ningún
trabajo pesado corre dentro de una petición web (D2): la subida solo encola.

Ante SIGTERM o Ctrl-C termina el trabajo en curso y sale; un segundo Ctrl-C lo abandona, y la
fila se recupera en el siguiente arranque (`devolver_abandonados`, S15). El registro va a
stdout (en producción, al journal).
"""

import logging
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connections

from menu import modelos_3d
from menu.modelos_3d import (
    barrer_huerfanos,
    binario_node,
    candado,
    devolver_abandonados,
    latiendo,
    procesar,
    reclamar_siguiente,
    retirar_vencidos,
    tocar_latido,
)

BARRIDO_CADA_S = 60 * 60  # los huérfanos, una vez por hora

logger = logging.getLogger("menu.modelos_3d")


class Command(BaseCommand):
    help = "Optimiza y reescala los modelos 3D que esperan en la cola (SPEC-026)"

    def add_arguments(self, parser):
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument(
            "--esperar", action="store_true",
            help="Se queda corriendo: mira la cola cada MODELO_3D_INTERVALO_S segundos y late",
        )
        modo.add_argument("--pendientes", action="store_true", help="Procesa lo que haya en la cola y termina")
        modo.add_argument("--plato", type=int, metavar="ID", help="Procesa solo el trabajo en cola de ese plato")
        modo.add_argument(
            "--limpiar", action="store_true",
            help="Borra los archivos retirados vencidos y los huérfanos, y termina",
        )

    def handle(self, *args, **opciones):
        with self._registro():
            if opciones["limpiar"]:
                self._limpiar()
                return
            self._anunciar_node()
            if opciones["esperar"]:
                self._esperar()
            else:
                self._procesar_cola(opciones["plato"])

    # --- Registro ----------------------------------------------------------------

    @contextmanager
    def _registro(self):
        """Lo que registra `menu.modelos_3d` sale por la salida del comando, con la hora."""
        manejador = logging.StreamHandler(self.stdout)
        manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        nivel_anterior = logger.level
        logger.addHandler(manejador)
        logger.setLevel(logging.INFO)
        try:
            yield
        finally:
            logger.removeHandler(manejador)
            logger.setLevel(nivel_anterior)

    def _anunciar_node(self):
        script = Path(settings.MODELO_3D_SCRIPT)
        if not script.is_file():
            logger.error("SPEC-026: no existe el optimizador %s: los trabajos quedarán en error", script)
        node = binario_node()
        if node is None:
            logger.error(
                "SPEC-026: no se encontró Node (MODELO_3D_NODE=%s): los trabajos quedarán en error",
                settings.MODELO_3D_NODE,
            )
            return
        try:
            version = subprocess.run(
                [node, "--version"], capture_output=True, text=True, timeout=10, check=False,
            ).stdout.strip() or "desconocida"
        except (OSError, subprocess.SubprocessError):
            version = "desconocida"
        logger.info("SPEC-026: procesador de modelos 3D con %s (%s) y %s", version, node, script)

    # --- Modos -----------------------------------------------------------------

    def _limpiar(self):
        retirados = retirar_vencidos()
        huerfanos = barrer_huerfanos()
        self.stdout.write(f"Archivos retirados vencidos borrados: {retirados}. Huérfanos borrados: {huerfanos}.")

    def _procesar_cola(self, plato_id):
        devolver_abandonados()
        retirar_vencidos()
        hechos = 0
        with candado(settings.MODELO_3D_CANDADO) as tengo_turno:
            if not tengo_turno:
                self.stdout.write("Otro procesador tiene el turno en este servidor; no se procesó nada.")
                return
            while modelo := reclamar_siguiente(plato_id):
                with latiendo():
                    procesar(modelo)
                hechos += 1
                if plato_id is not None:
                    break
        if plato_id is not None and not hechos:
            self.stdout.write(f"El plato {plato_id} no tiene un trabajo en cola.")
        else:
            self.stdout.write(f"Trabajos procesados: {hechos}.")

    def _esperar(self):
        modelos_3d.reanudar()
        anteriores = {senal: signal.signal(senal, self._al_recibir_senal) for senal in (signal.SIGTERM, signal.SIGINT)}
        logger.info("SPEC-026: el procesador espera trabajos cada %s s", settings.MODELO_3D_INTERVALO_S)
        ultimo_barrido = None
        try:
            while not modelos_3d.detencion_pedida():
                try:
                    barrer = ultimo_barrido is None or time.monotonic() - ultimo_barrido >= BARRIDO_CADA_S
                    if barrer:
                        ultimo_barrido = time.monotonic()
                    if self._vuelta(barrer=barrer):
                        continue  # hubo un trabajo: se mira la cola otra vez sin esperar
                except Exception:
                    # Una caída de la base (un reinicio de PostgreSQL) no debe tumbar el servicio.
                    logger.exception("SPEC-026: falló una vuelta del procesador; se reintenta")
                    connections.close_all()
                modelos_3d.esperar(settings.MODELO_3D_INTERVALO_S)
        finally:
            for senal, anterior in anteriores.items():
                signal.signal(senal, anterior)
            modelos_3d.reanudar()
            logger.info("SPEC-026: procesador detenido")

    def _vuelta(self, *, barrer):
        """Una vuelta del bucle. Devuelve True si procesó un trabajo."""
        tocar_latido()
        devolver_abandonados()
        retirar_vencidos()
        if barrer:
            barrer_huerfanos()
        with candado(settings.MODELO_3D_CANDADO) as tengo_turno:
            if tengo_turno and (modelo := reclamar_siguiente()):
                with latiendo():
                    procesar(modelo)
                return True
        return False

    def _al_recibir_senal(self, numero, _marco):
        if modelos_3d.detencion_pedida():
            raise KeyboardInterrupt  # el segundo aviso abandona el trabajo en curso
        logger.info("SPEC-026: se recibió %s; el procesador sale al terminar el trabajo en curso", signal.Signals(numero).name)
        modelos_3d.pedir_detencion()

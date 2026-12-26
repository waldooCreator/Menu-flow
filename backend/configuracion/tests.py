"""Pruebas de la configuración. Por ahora, las de SPEC-026 (etapas 4 y 5 del plan)."""

import importlib
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.apps import apps as registro
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from .management.commands import cargar_configuracion_demo as demo
from .models import Parametro
from nucleo.pruebas import con_rol

# El nombre empieza por un número: solo se puede importar así (precedente: nucleo/tests.py).
migracion = importlib.import_module("configuracion.migrations.0009_realidad_aumentada")
migracion_hoja = importlib.import_module("configuracion.migrations.0010_textos_hoja_detalle")

CLAVE_INTERRUPTOR = "realidad-aumentada-activa"
CLAVES_AR = [CLAVE_INTERRUPTOR, *(clave for clave, *_ in migracion.TEXTOS)]
CLAVES_HOJA = [clave for clave, *_ in migracion_hoja.TEXTOS]

# DRF entrega 100 por página y el panel de Configuración no pide la segunda
# (`backend/nucleo/settings.py`, PAGE_SIZE; riesgo RG19 del plan de SPEC-026).
TOPE_POR_PAGINA = 100


def cargar_demo(prueba):
    """El comando de demostración copia imágenes: van a una carpeta temporal, no a /media."""
    medios = Path(tempfile.mkdtemp(prefix="spec026-config-"))
    prueba.addCleanup(shutil.rmtree, medios, ignore_errors=True)
    with override_settings(MEDIA_ROOT=medios):
        call_command("cargar_configuracion_demo", stdout=StringIO(), stderr=StringIO())


class Spec026Parametros(TransactionTestCase):
    """
    SPEC-026, K1, K2 y K4: el interruptor general y los textos de la AR.

    Lo que crea el `RunPython` de una migración no sobrevive en un `TransactionTestCase`
    (vacía las tablas al terminar cada prueba), así que cada prueba llama `crear` a mano.
    Antes se borran las claves de la AR, por si la base de pruebas todavía trae las de la
    migración: así todas arrancan igual, en cualquier orden.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        Parametro.objects.filter(clave__in=CLAVES_AR).delete()
        self.admin = con_rol(User.objects.create_user("spec026_admin", password="x"), "admin")

    def crear(self):
        migracion.crear(registro, None)

    def interruptor(self):
        return Parametro.objects.get(clave=CLAVE_INTERRUPTOR)

    def encender(self):
        Parametro.objects.filter(clave=CLAVE_INTERRUPTOR).update(valor="si")

    def publica(self):
        return APIClient().get("/api/configuracion/publica/").json()

    def cargar_demo(self):
        cargar_demo(self)

    # --- K1: el interruptor existe, en su grupo, y arranca apagado ---------

    def test_la_migracion_crea_el_interruptor_apagado(self):
        self.crear()
        p = self.interruptor()
        self.assertEqual(
            (p.tipo, p.grupo, p.etiqueta, p.valor),
            (Parametro.BOOLEANO, Parametro.GRUPO_REALIDAD_AUMENTADA, "Realidad aumentada en el menú", "no"),
        )
        self.assertIs(p.valor_resuelto(), False)
        self.assertIn("aunque estén publicados", p.ayuda)
        # Valida contra el modelo: el grupo nuevo está entre sus opciones y todo cabe.
        p.full_clean()

    def test_la_migracion_crea_cada_texto_con_su_valor_inicial(self):
        self.crear()
        for clave, etiqueta, valor, ayuda in migracion.TEXTOS:
            with self.subTest(clave=clave):
                p = Parametro.objects.get(clave=clave)
                self.assertEqual(
                    (p.tipo, p.grupo, p.etiqueta, p.valor, p.ayuda),
                    (Parametro.TEXTO, Parametro.GRUPO_REALIDAD_AUMENTADA, etiqueta, valor, ayuda),
                )
                p.full_clean()
        # Los de la tabla de parámetros del plan, ni uno más ni uno menos (las preguntas 21,
        # 23 y 24 se aceptaron, así que sus cinco textos se quedan).
        self.assertEqual(len(migracion.TEXTOS), 19)
        self.assertEqual(Parametro.objects.filter(grupo=Parametro.GRUPO_REALIDAD_AUMENTADA).count(), 20)

    def test_el_interruptor_va_de_primero_y_los_textos_en_el_orden_del_plan(self):
        self.crear()
        en_el_panel = list(
            Parametro.objects.filter(grupo=Parametro.GRUPO_REALIDAD_AUMENTADA).values_list("clave", flat=True)
        )
        self.assertEqual(en_el_panel, CLAVES_AR)

    def test_volver_a_correr_la_migracion_no_pisa_lo_cambiado(self):
        self.crear()
        self.encender()
        Parametro.objects.filter(clave="texto-ver-en-tu-mesa").update(valor="Míralo en tu mesa")
        Parametro.objects.filter(clave="texto-ar-aviso-presentacion").update(valor="")
        total = Parametro.objects.count()

        self.crear()

        self.assertEqual(Parametro.objects.count(), total)
        self.assertEqual(self.interruptor().valor, "si")
        self.assertEqual(Parametro.objects.get(clave="texto-ver-en-tu-mesa").valor, "Míralo en tu mesa")
        # Un texto vaciado a propósito (pregunta 23: vacío no se muestra) sigue vacío.
        self.assertEqual(Parametro.objects.get(clave="texto-ar-aviso-presentacion").valor, "")

    def test_la_api_publica_entrega_el_interruptor_como_booleano(self):
        self.crear()
        datos = self.publica()
        self.assertIs(datos[CLAVE_INTERRUPTOR], False)
        self.assertEqual(datos["texto-ver-en-tu-mesa"], "Ver en tu mesa")
        self.assertEqual(datos["texto-insignia-3d"], "3D")

    def test_tocar_el_interruptor_lo_guarda_y_el_cliente_lo_ve(self):
        """K1: lo mismo que hace el interruptor del panel, un PATCH con «si» o «no»."""
        self.crear()
        self.assertIs(self.publica()[CLAVE_INTERRUPTOR], False)
        admin = APIClient()
        admin.force_authenticate(self.admin)
        url = f"/api/configuracion/{self.interruptor().id}/"

        r = admin.patch(url, {"valor": "si"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIs(r.json()["valor_resuelto"], True)
        # Guardar invalida la caché de la configuración: no hay que esperar sus 60 s.
        self.assertIs(self.publica()[CLAVE_INTERRUPTOR], True)

        admin.patch(url, {"valor": "no"}, format="json")
        self.assertIs(self.publica()[CLAVE_INTERRUPTOR], False)

    def test_solo_el_administrador_cambia_el_interruptor(self):
        self.crear()
        mesero = User.objects.create_user("spec026_mesero", password="x")
        cliente = APIClient()
        cliente.force_authenticate(mesero)
        r = cliente.patch(f"/api/configuracion/{self.interruptor().id}/", {"valor": "si"}, format="json")
        self.assertEqual(r.status_code, 403)
        r = APIClient().patch(f"/api/configuracion/{self.interruptor().id}/", {"valor": "si"}, format="json")
        self.assertIn(r.status_code, (401, 403))
        self.assertEqual(self.interruptor().valor, "no")

    # --- K4: la configuración de demostración no lo apaga -------------------

    def test_la_demo_no_apaga_el_interruptor_ni_cambia_su_tipo(self):
        self.crear()
        self.encender()

        self.cargar_demo()

        p = self.interruptor()
        self.assertEqual((p.valor, p.tipo, p.grupo), ("si", Parametro.BOOLEANO, Parametro.GRUPO_REALIDAD_AUMENTADA))
        self.assertIs(self.publica()[CLAVE_INTERRUPTOR], True)
        self.assertEqual(Parametro.objects.filter(clave=CLAVE_INTERRUPTOR).count(), 1)

    def test_la_demo_crea_el_interruptor_apagado_si_no_existe(self):
        self.cargar_demo()
        p = self.interruptor()
        self.assertEqual((p.valor, p.tipo, p.grupo), ("no", Parametro.BOOLEANO, Parametro.GRUPO_REALIDAD_AUMENTADA))

    def test_despues_de_la_demo_el_interruptor_sigue_de_primero_en_su_grupo(self):
        """La demo vuelve a numerar el orden de sus textos: el interruptor no debe quedar al final."""
        self.crear()
        self.cargar_demo()
        primero = Parametro.objects.filter(grupo=Parametro.GRUPO_REALIDAD_AUMENTADA).first()
        self.assertEqual(primero.clave, CLAVE_INTERRUPTOR)

    def test_la_demo_trae_los_mismos_textos_que_la_migracion(self):
        """Si un texto cambia en un sitio y no en el otro, recargar la demo lo cambiaría."""
        en_la_demo = {fila[0]: fila for fila in demo.TEXTOS}
        for clave, etiqueta, valor, ayuda in migracion.TEXTOS:
            with self.subTest(clave=clave):
                self.assertEqual(
                    en_la_demo.get(clave),
                    (clave, etiqueta, Parametro.GRUPO_REALIDAD_AUMENTADA, Parametro.TEXTO, valor, ayuda),
                )
        self.assertNotIn(CLAVE_INTERRUPTOR, en_la_demo, "El interruptor no va en TEXTOS (K4)")

        clave, etiqueta, valor, ayuda = migracion.INTERRUPTOR
        self.assertIn((clave, etiqueta, Parametro.GRUPO_REALIDAD_AUMENTADA, valor, ayuda), demo.INTERRUPTORES)

    # --- K2: los otros dos sí/no conservan su valor --------------------------

    def test_la_migracion_no_toca_los_otros_si_no(self):
        estaciones = Parametro.objects.update_or_create(
            clave="estaciones-unificadas",
            defaults={"etiqueta": "Unificar estaciones", "grupo": Parametro.GRUPO_OPERACION,
                      "tipo": Parametro.BOOLEANO, "valor": "si"},
        )[0]
        meseros = Parametro.objects.update_or_create(
            clave="meseros-pueden-cobrar",
            defaults={"etiqueta": "Los meseros también pueden cobrar", "grupo": Parametro.GRUPO_COBRO,
                      "tipo": Parametro.BOOLEANO, "valor": "no"},
        )[0]
        self.crear()
        estaciones.refresh_from_db()
        meseros.refresh_from_db()
        self.assertEqual((estaciones.valor, estaciones.tipo), ("si", Parametro.BOOLEANO))
        self.assertEqual((meseros.valor, meseros.tipo), ("no", Parametro.BOOLEANO))


class Spec026TextosHoja(TransactionTestCase):
    """
    SPEC-026, etapa 5: los cinco textos de la hoja de detalle (H11), en su propia migración
    (D29). Como en `Spec026Parametros`, cada prueba borra las claves y llama `crear` a mano.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        Parametro.objects.filter(clave__in=CLAVES_HOJA).delete()

    def crear(self):
        migracion_hoja.crear(registro, None)

    def test_la_migracion_crea_cada_texto_en_identidad_con_su_valor_inicial(self):
        self.crear()
        for orden, (clave, etiqueta, valor, ayuda) in enumerate(migracion_hoja.TEXTOS, 240):
            with self.subTest(clave=clave):
                p = Parametro.objects.get(clave=clave)
                self.assertEqual(
                    (p.tipo, p.grupo, p.etiqueta, p.valor, p.ayuda, p.orden),
                    (Parametro.TEXTO, Parametro.GRUPO_IDENTIDAD, etiqueta, valor, ayuda, orden),
                )
                p.full_clean()
        # Las cinco de la tabla «Migración de la hoja» del plan, ni una más ni una menos.
        self.assertEqual(CLAVES_HOJA, [
            "texto-cerrar", "texto-agregar-al-pedido", "texto-en-el-pedido",
            "texto-reintentar", "texto-plato-no-disponible",
        ])

    def test_los_valores_iniciales_son_los_del_plan(self):
        self.crear()
        valores = dict(Parametro.objects.filter(clave__in=CLAVES_HOJA).values_list("clave", "valor"))
        self.assertEqual(valores, {
            "texto-cerrar": "Cerrar",
            "texto-agregar-al-pedido": "Agregar al pedido",
            "texto-en-el-pedido": "en el pedido",
            "texto-reintentar": "Reintentar",
            "texto-plato-no-disponible": "Ese plato ya no está en el menú.",
        })

    def test_volver_a_correr_la_migracion_no_pisa_lo_cambiado(self):
        self.crear()
        Parametro.objects.filter(clave="texto-agregar-al-pedido").update(valor="Lo quiero")
        Parametro.objects.filter(clave="texto-en-el-pedido").update(valor="")
        total = Parametro.objects.count()

        self.crear()

        self.assertEqual(Parametro.objects.count(), total)
        self.assertEqual(Parametro.objects.get(clave="texto-agregar-al-pedido").valor, "Lo quiero")
        self.assertEqual(Parametro.objects.get(clave="texto-en-el-pedido").valor, "")

    def test_la_api_publica_entrega_los_textos_de_la_hoja(self):
        self.crear()
        datos = APIClient().get("/api/configuracion/publica/").json()
        for clave, _etiqueta, valor, _ayuda in migracion_hoja.TEXTOS:
            with self.subTest(clave=clave):
                self.assertEqual(datos[clave], valor)

    def test_cambiar_un_texto_lo_ve_el_cliente_sin_esperar_la_cache(self):
        """H11: lo mismo que hace el panel de Configuración al guardar un texto."""
        self.crear()
        admin = con_rol(User.objects.create_user("spec026_admin_hoja", password="x"), "admin")
        cliente = APIClient()
        cliente.force_authenticate(admin)
        self.assertEqual(APIClient().get("/api/configuracion/publica/").json()["texto-cerrar"], "Cerrar")

        p = Parametro.objects.get(clave="texto-cerrar")
        r = cliente.patch(f"/api/configuracion/{p.id}/", {"valor": "Volver al menú"}, format="json")

        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(APIClient().get("/api/configuracion/publica/").json()["texto-cerrar"], "Volver al menú")

    def test_la_demo_trae_los_mismos_textos_que_la_migracion(self):
        """Si un texto cambia en un sitio y no en el otro, recargar la demo lo cambiaría."""
        en_la_demo = {fila[0]: fila for fila in demo.TEXTOS}
        for clave, etiqueta, valor, ayuda in migracion_hoja.TEXTOS:
            with self.subTest(clave=clave):
                self.assertEqual(
                    en_la_demo.get(clave),
                    (clave, etiqueta, Parametro.GRUPO_IDENTIDAD, Parametro.TEXTO, valor, ayuda),
                )

    def test_la_demo_crea_los_textos_si_no_existen(self):
        cargar_demo(self)
        self.assertEqual(Parametro.objects.filter(clave__in=CLAVES_HOJA).count(), len(CLAVES_HOJA))

    def test_con_todo_cargado_la_configuracion_cabe_en_una_pagina_del_panel(self):
        """RG19: con más de 100 parámetros, los últimos no llegarían al panel."""
        cargar_demo(self)
        self.crear()
        migracion.crear(registro, None)
        self.assertLessEqual(Parametro.objects.count(), TOPE_POR_PAGINA)


class Spec028PedidoDirecto(TransactionTestCase):
    """SPEC-028, C1: el interruptor existe, está en Operación y nace apagado."""

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.migracion = importlib.import_module("configuracion.migrations.0011_pedido_directo")
        Parametro.objects.filter(clave=self.migracion.CLAVE).delete()

    def test_nace_apagado_y_volver_a_correr_no_lo_apaga(self):
        self.migracion.crear(registro, None)
        p = Parametro.objects.get(clave="pedido-directo-en-mesa")
        self.assertEqual((p.tipo, p.grupo, p.valor), (Parametro.BOOLEANO, Parametro.GRUPO_OPERACION, "no"))
        self.assertIs(p.valor_resuelto(), False)
        p.full_clean()
        Parametro.objects.filter(pk=p.pk).update(valor="si")
        self.migracion.crear(registro, None)
        cargar_demo(self)
        p.refresh_from_db()
        self.assertIs(p.valor_resuelto(), True)

    def test_la_demo_dice_lo_mismo_que_la_migracion(self):
        m = self.migracion
        self.assertIn((m.CLAVE, m.ETIQUETA, Parametro.GRUPO_OPERACION, "no", m.AYUDA), demo.INTERRUPTORES)

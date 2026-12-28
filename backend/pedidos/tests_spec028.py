"""
Criterios de SPEC-028, secciones B (llamado), C (pedido directo) y D (mesero
de la mesa). La impresión (sección A) tiene sus pruebas en su propia app.
"""

import json
import threading
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from configuracion.models import Parametro
from estaciones.models import Comanda
from menu.models import Plato
from nucleo.pruebas import con_rol
from pedidos.llamados import revisar_llamados, texto_aviso
from pedidos.mesero_mesa import candidatos
from pedidos.models import AsignacionLlamado, Llamado, Mesa, Notificacion, Pedido
from pedidos.tests import Base
from ventas.models import Cuenta, Turno
from ventas.operaciones import cerrar_cuenta, cerrar_turno
from ventas.tests import en_paralelo


class Base028(Base):
    """El salón de siempre, con los avisos push capturados en `self.avisos`."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = con_rol(User.objects.create_user("adm", password="x"), "admin")
        self.avisos = []
        candado = threading.Lock()

        def anotar(usuarios, datos):
            json.dumps(datos)  # lo que no se pueda serializar, tampoco se enviaría
            with candado:
                self.avisos.append((sorted(usuarios), datos))

        parche = mock.patch("pedidos.push.enviar_en_segundo_plano", side_effect=anotar)
        parche.start()
        self.addCleanup(parche.stop)

    # --- ayudas ---

    def turno(self, *usuarios):
        for u in usuarios:
            Turno.objects.create(responsable=u)

    def cerrar_turno_de(self, usuario):
        cerrar_turno(Turno.objects.get(responsable=usuario, estado=Turno.ABIERTO), efectivo_contado=0)

    def encender(self, valor="si"):
        Parametro.objects.update_or_create(clave="pedido-directo-en-mesa", defaults={
            "etiqueta": "x", "grupo": "operacion", "tipo": "booleano", "valor": valor})
        cache.clear()

    def llamar(self, mesa=None, motivo="atencion"):
        r = Celular(mesa or self.m1).post("llamar", {"motivo": motivo})
        assert r.status_code in (200, 201), r.content
        return Llamado.objects.get(pk=r.json()["id"])

    def envejecer(self, llamado, segundos):
        """Como si llevara `segundos` más esperando, sin tener que esperarlos."""
        llamado.refresh_from_db()
        atras = timedelta(seconds=segundos)
        for campo in ("creado", "asignado_en", "avisado_en", "a_caja_en", "en_camino_en"):
            valor = getattr(llamado, campo)
            if valor:
                setattr(llamado, campo, valor - atras)
        llamado.save()

    def estado_publico(self, mesa=None):
        return APIClient().get(f"/api/mesas/{(mesa or self.m1).codigo}/llamado/").json()["llamado"]

    def lista(self, usuario):
        return self.api(usuario).get("/api/llamados/").json()

    def responder(self, usuario, llamado, que):
        return self.api(usuario).post(f"/api/llamados/{llamado.id}/{que}/")

    def habilitar(self, usuario=None, mesa=None, habilitado=True):
        return self.api(usuario or self.mesero).post(
            f"/api/mesas/{(mesa or self.m1).codigo}/habilitar-pedido/",
            {"habilitado": habilitado}, format="json")

    def enviar(self, items=None, mesa=None, clave=None, celular=None, **mio):
        """Un celular agrega lo suyo al carrito de la mesa y lo envía (SPEC-029)."""
        c = celular or Celular(mesa or self.m1)
        return c.agregar(items if items is not None else [
            {"plato": self.arroz.id, "cantidad": 2, "nota": "sin sal"}], **mio) or c.enviar(clave)


class Celular:
    """El teléfono de un cliente que escaneó el QR: su pase va en la galleta."""

    def __init__(self, mesa):
        self.mesa, self.api, self.version = mesa, APIClient(), None
        self.escanear()

    def escanear(self):
        return self.api.get(f"/m/{self.mesa.codigo}")

    def ruta(self, que):
        return f"/api/mesas/{self.mesa.codigo}/{que}/"

    def post(self, que, datos=None):
        return self.api.post(self.ruta(que), datos or {}, format="json")

    def ver(self, version=""):
        return self.api.get(self.ruta("pedido-directo"), {"version": version})

    def carrito(self, que="carrito", **datos):
        r = self.post(que, datos)
        if r.status_code == 200:
            self.version = r.json()["version"]
        return r

    def agregar(self, renglones, **mio):
        """`None` si quedó en el carrito; si no, la respuesta que lo rechazó."""
        r = self.carrito(renglones=renglones, **mio)
        return None if r.status_code == 200 else r

    def enviar(self, clave=None):
        return self.post("pedir", {"clave": str(clave or uuid4()), "version": self.version})


# ==========================================================================
# D. Mesero de la mesa
# ==========================================================================

class ContadorDelDia(Base028):
    def orden(self):
        return [u.username for u in candidatos()]

    def test_va_primero_quien_menos_pedidos_lleva_hoy(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        self.assertEqual(self.orden(), ["m2", "m1"])

    def test_no_cuentan_anulados_domicilios_ni_los_de_ayer(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m2, usuario=self.otro_mesero)
        anulado, ayer = self.pedir(self.m1), self.pedir(self.m1)
        self.pedir(domicilio=True)
        self.pedir(domicilio=True)
        Pedido.objects.filter(pk=anulado.pk).update(estado=Pedido.ANULADO)
        # Un minuto antes de la medianoche de Bogotá: en UTC ya es «hoy».
        medianoche = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        Pedido.objects.filter(pk=ayer.pk).update(creado=medianoche - timedelta(minutes=1))
        self.assertEqual(self.orden(), ["m1", "m2"])
        # Y justo después de la medianoche local sí cuenta (con otro, empata y pierde).
        Pedido.objects.filter(pk=ayer.pk).update(creado=medianoche + timedelta(seconds=1))
        self.pedir(self.m1)
        self.assertEqual(self.orden(), ["m2", "m1"])

    def test_empate_gana_quien_lleva_mas_sin_recibir_un_llamado(self):
        self.turno(self.mesero, self.otro_mesero)
        ll = Llamado.objects.create(mesa=self.m1)
        ahora = timezone.now()
        AsignacionLlamado.objects.create(llamado=ll, mesero=self.mesero, creada=ahora - timedelta(hours=1))
        # Quien nunca ha recibido va antes que quien recibió hace una hora.
        self.assertEqual(self.orden(), ["m2", "m1"])
        AsignacionLlamado.objects.create(llamado=ll, mesero=self.otro_mesero, creada=ahora)
        self.assertEqual(self.orden(), ["m1", "m2"])

    def test_solo_meseros_activos_en_turno_y_con_permiso(self):
        self.turno(self.mesero, self.otro_mesero, self.cajero, self.admin, self.cocinero)
        User.objects.create_superuser("jefe", password="x")
        self.turno(User.objects.get(username="jefe"))
        self.assertEqual(sorted(self.orden()), ["m1", "m2"])
        User.objects.filter(pk=self.mesero.pk).update(is_active=False)
        self.cerrar_turno_de(self.otro_mesero)
        self.assertEqual(self.orden(), [])


class LigarYSoltar(Base028):
    def mesero_de(self, mesa):
        mesa.refresh_from_db()
        return mesa.mesero

    def test_tomar_un_pedido_por_qr_liga_la_mesa(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        self.assertEqual(self.mesero_de(self.m1), self.mesero)
        # Otro que le toma un segundo pedido de paso no se la quita…
        self.pedir(self.m1, usuario=self.otro_mesero)
        self.assertEqual(self.mesero_de(self.m1), self.mesero)
        # …salvo que el primero ya no esté.
        Turno.objects.filter(responsable=self.mesero).update(estado=Turno.CERRADO)
        self.pedir(self.m1, usuario=self.otro_mesero)
        self.assertEqual(self.mesero_de(self.m1), self.otro_mesero)

    def test_un_domicilio_no_liga_ninguna_mesa(self):
        self.pedir(domicilio=True)
        self.assertFalse(Mesa.objects.filter(mesero__isnull=False).exists())

    def test_tomar_cambia_el_mesero_y_le_pasa_el_llamado(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        ll = self.llamar()
        r = self.api(self.otro_mesero).post("/api/mesas/M1/tomar/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["mesero"], {"id": self.otro_mesero.id, "nombre": "m2"})
        ll.refresh_from_db()
        self.assertEqual(ll.destinatario, self.otro_mesero)
        self.assertEqual(self.api(self.cocinero).post("/api/mesas/M1/tomar/").status_code, 403)
        self.assertEqual(self.api(self.mesero).post("/api/mesas/nope/tomar/").status_code, 404)

    def test_liberar_suelta_todo_y_calla_el_llamado(self):
        self.encender()
        self.turno(self.mesero)
        self.habilitar()
        ll = self.llamar()
        r = self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": "libre"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.mesero_de(self.m1))
        self.assertFalse(self.m1.pedido_habilitado)
        ll.refresh_from_db()
        self.assertEqual(ll.estado, Llamado.ATENDIDO)

    def test_apartar_u_ocupar_no_sueltan_la_mesa(self):
        self.pedir(self.m1)
        for estado in ("apartada", "ocupada"):
            self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": estado}, format="json")
            self.assertEqual(self.mesero_de(self.m1), self.mesero)

    def test_cobrar_limpia_la_mesa_aunque_no_se_libere(self):
        self.encender()
        self.turno(self.mesero)
        for liberar in (True, False):
            with self.subTest(liberar=liberar):
                self.habilitar()
                self.enviar()
                otro = self.llamar(self.m1, "cuenta")
                cuenta = Cuenta.objects.get(mesa=self.m1, estado=Cuenta.ABIERTA)
                cerrar_cuenta(cuenta, self.cajero, self.efectivo.id, liberar_mesa=liberar)
                self.assertIsNone(self.mesero_de(self.m1))
                self.assertFalse(self.m1.pedido_habilitado)
                self.assertEqual(self.m1.estado, Mesa.LIBRE if liberar else Mesa.OCUPADA)
                # Pidieron la cuenta y ya se cobró: deja de sonar.
                otro.refresh_from_db()
                self.assertEqual(otro.estado, Llamado.ATENDIDO)
                Llamado.objects.all().delete()

    def test_cerrar_turno_suelta_solo_sus_mesas(self):
        self.encender()
        self.turno(self.mesero, self.otro_mesero)
        self.habilitar(self.mesero, self.m1)
        self.pedir(self.m2, usuario=self.otro_mesero)
        self.cerrar_turno_de(self.mesero)
        self.assertIsNone(self.mesero_de(self.m1))
        self.assertTrue(self.m1.pedido_habilitado)
        self.assertEqual(self.mesero_de(self.m2), self.otro_mesero)

    def test_un_turno_que_no_se_pudo_cerrar_no_suelta_nada(self):
        from ventas.operaciones import OperacionInvalida
        self.turno(self.mesero)
        self.pedir(self.m1)
        turno = Turno.objects.get()
        self.cerrar_turno_de(self.mesero)
        Mesa.objects.filter(pk=self.m1.pk).update(mesero=self.mesero)
        with self.assertRaises(OperacionInvalida):
            cerrar_turno(turno, efectivo_contado=0)
        self.assertEqual(self.mesero_de(self.m1), self.mesero)

    def test_salon_trae_mesero_habilitado_y_el_modo(self):
        self.turno(self.mesero)
        datos = self.api(self.mesero).get("/api/mesas/salon/").json()
        self.assertIs(datos["pedido_directo"], False)
        self.assertEqual({m["mesero"] for m in datos["mesas"]}, {None})
        self.encender()
        self.habilitar()
        ll = self.llamar()
        self.responder(self.mesero, ll, "en-camino")
        datos = self.api(self.mesero).get("/api/mesas/salon/").json()
        self.assertIs(datos["pedido_directo"], True)
        m1 = next(m for m in datos["mesas"] if m["codigo"] == "M1")
        self.assertEqual(m1["mesero"], {"id": self.mesero.id, "nombre": "m1"})
        self.assertIs(m1["pedido_habilitado"], True)
        self.assertEqual(m1["llamado"]["estado"], "en_camino")


# ==========================================================================
# B. Llamado
# ==========================================================================

class DestinoDelLlamado(Base028):
    def test_va_a_uno_solo_el_de_menos_pedidos(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m2)
        ll = self.llamar()
        self.assertEqual(ll.destinatario, self.otro_mesero)
        self.assertEqual([u for u, _ in self.avisos], [[self.otro_mesero.id]])
        self.assertEqual(self.lista(self.mesero), [])
        suyo = self.lista(self.otro_mesero)[0]
        self.assertEqual((suyo["estado"], suyo["para_mi"], suyo["mio"]), ("pendiente", True, False))

    def test_llamados_seguidos_se_reparten(self):
        self.turno(self.mesero, self.otro_mesero)
        self.assertNotEqual(self.llamar(self.m1).destinatario, self.llamar(self.m2).destinatario)

    def test_mesa_con_mesero_va_al_suyo_aunque_tenga_mas_pedidos(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        self.pedir(self.m2)
        self.assertEqual(self.llamar().destinatario, self.mesero)

    def test_pedido_movido_de_mesa_conserva_su_mesero(self):
        from pedidos.novedades import cambiar_destino
        self.turno(self.mesero, self.otro_mesero)
        cambiar_destino(self.pedir(self.m1), self.mesero, mesa_codigo="M2")
        self.assertEqual(self.llamar(self.m2).destinatario, self.mesero)

    def test_sin_meseros_en_turno_va_a_caja(self):
        self.turno(self.cajero)
        ll = self.llamar()
        self.assertIsNone(ll.destinatario)
        self.assertEqual(self.avisos[0][0], sorted([self.cajero.id, self.admin.id]))
        self.assertTrue(self.lista(self.cajero)[0]["para_mi"])
        # El mesero que lo alcance a ver lo ve, pero no le suena a él.
        self.assertFalse(self.lista(self.mesero)[0]["para_mi"])

    def test_texto_respeta_el_nombre_de_la_mesa(self):
        for nombre, esperado in (
            ("Mesa 7", "Te solicitan en la Mesa 7"), ("mesa del patio", "Te solicitan en la mesa del patio"),
            ("12", "Te solicitan en la Mesa 12"), ("Barra 3", "Te solicitan en Barra 3"),
        ):
            self.assertEqual(texto_aviso(Mesa(nombre=nombre)), esperado)

    def test_el_push_dice_que_es_un_llamado(self):
        self.turno(self.mesero)
        self.llamar(motivo="cuenta")
        datos = self.avisos[0][1]
        self.assertEqual(datos["tipo"], "llamado")
        self.assertEqual(datos["titulo"], "Te solicitan en la Mesa 1")
        self.assertIn("Pide la cuenta", datos["cuerpo"])


class ResponderLlamado(Base028):
    def test_en_camino_liga_la_mesa_y_el_cliente_lo_ve(self):
        self.turno(self.mesero, self.otro_mesero)
        ll = self.llamar()
        quien = ll.destinatario
        otro = self.otro_mesero if quien == self.mesero else self.mesero
        r = self.responder(quien, ll, "en-camino")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["estado"], r.json()["mio"]), ("en_camino", True))
        self.assertEqual(self.estado_publico()["estado"], "en_camino")
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.mesero, quien)
        # Sigue en su lista hasta «ya los atendí»; en la del otro, no.
        self.assertEqual([x["id"] for x in self.lista(quien)], [ll.id])
        self.assertEqual(self.lista(otro), [])
        # Dos toques suyos no son un error; el del otro sí.
        self.assertEqual(self.responder(quien, ll, "en-camino").status_code, 200)
        self.assertEqual(self.responder(otro, ll, "en-camino").status_code, 409)
        self.assertEqual(self.responder(otro, ll, "atender").status_code, 409)
        # Cierra y desaparece.
        self.assertEqual(self.responder(quien, ll, "atender").status_code, 200)
        self.assertEqual(self.estado_publico()["estado"], "atendido")
        self.assertEqual(self.lista(quien), [])
        self.assertEqual(self.responder(quien, ll, "en-camino").status_code, 409)

    def test_responder_por_otro_no_le_quita_la_mesa(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        ll = self.llamar()
        self.assertEqual(self.responder(self.otro_mesero, ll, "en-camino").status_code, 200)
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.mesero, self.mesero)

    def test_permiso_e_inexistente(self):
        ll = self.llamar()
        self.assertEqual(self.responder(self.cocinero, ll, "en-camino").status_code, 403)
        self.assertEqual(self.api(self.mesero).post("/api/llamados/999999/en-camino/").status_code, 404)

    def test_dos_responden_a_la_vez_y_solo_uno_va(self):
        self.turno(self.mesero, self.otro_mesero)
        ll = self.llamar()
        quienes = [self.mesero, self.otro_mesero]
        codigos = en_paralelo(2, lambda i: self.responder(quienes[i], ll, "en-camino").status_code)
        self.assertEqual(sorted(codigos), [200, 409])
        ll.refresh_from_db()
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.mesero, ll.en_camino_por)

    def test_en_camino_no_se_repite_ni_escala(self):
        self.turno(self.mesero, self.otro_mesero)
        ll = self.llamar()
        self.responder(ll.destinatario, ll, "en-camino")
        self.avisos.clear()
        self.envejecer(ll, 600)
        self.estado_publico()
        self.assertEqual(self.avisos, [])

    def test_si_nadie_llego_el_cliente_puede_volver_a_llamar(self):
        self.turno(self.mesero)
        ll = self.llamar()
        self.responder(self.mesero, ll, "en-camino")
        self.assertEqual(self.llamar().id, ll.id, "recién dijo que va: es el mismo llamado")
        self.envejecer(ll, 181)
        nuevo = self.llamar()
        self.assertNotEqual(nuevo.id, ll.id)
        self.assertEqual((nuevo.estado, nuevo.destinatario), ("pendiente", self.mesero))


class Escalado(Base028):
    def setUp(self):
        super().setUp()
        self.tercero = con_rol(User.objects.create_user("m3", password="x"), "mesero")

    def test_repite_cada_30_segundos_al_mismo(self):
        self.turno(self.mesero)
        ll = self.llamar()
        self.avisos.clear()
        self.envejecer(ll, 29)
        self.estado_publico()
        self.assertEqual(self.avisos, [])
        self.envejecer(ll, 1)
        self.estado_publico()
        self.estado_publico()  # el sondeo siguiente no vuelve a avisar
        self.assertEqual([u for u, _ in self.avisos], [[self.mesero.id]])

    def test_pasa_por_todos_una_vez_y_termina_en_caja(self):
        self.turno(self.mesero, self.otro_mesero, self.tercero)
        ll = self.llamar()
        recibieron = [ll.destinatario]
        for _ in range(2):
            self.envejecer(ll, 120)
            self.estado_publico()
            ll.refresh_from_db()
            recibieron.append(ll.destinatario)
        self.assertEqual({u.username for u in recibieron}, {"m1", "m2", "m3"})
        # El que lo dejó pasar deja de verlo.
        self.assertEqual(self.lista(recibieron[0]), [])
        self.avisos.clear()
        self.envejecer(ll, 120)
        self.estado_publico()
        ll.refresh_from_db()
        self.assertIsNone(ll.destinatario)
        caja = sorted([self.cajero.id, self.admin.id])
        self.assertEqual([u for u, _ in self.avisos], [caja])
        self.assertTrue(self.lista(self.cajero)[0]["para_mi"])
        # En caja se queda: se repite, no vuelve a empezar la ronda.
        self.envejecer(ll, 300)
        self.estado_publico()
        ll.refresh_from_db()
        self.assertIsNone(ll.destinatario)
        self.assertEqual([u for u, _ in self.avisos], [caja, caja])

    def test_tambien_lo_mueve_el_sondeo_del_personal(self):
        self.turno(self.mesero, self.otro_mesero)
        ll = self.llamar()
        primero = ll.destinatario
        self.envejecer(ll, 120)
        self.lista(self.cajero)
        ll.refresh_from_db()
        self.assertNotEqual(ll.destinatario, primero)

    def test_mesa_con_mesero_no_cambia_y_avisa_a_caja_una_vez(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        ll = self.llamar()
        self.avisos.clear()
        self.envejecer(ll, 120)
        self.estado_publico()
        caja = sorted([self.cajero.id, self.admin.id])
        self.assertEqual(sorted(u for u, _ in self.avisos), sorted([caja, [self.mesero.id]]))
        self.avisos.clear()
        self.envejecer(ll, 300)
        self.estado_publico()
        # De nuevo a su mesero; a caja ya no.
        self.assertEqual([u for u, _ in self.avisos], [[self.mesero.id]])
        ll.refresh_from_db()
        self.assertEqual(ll.destinatario, self.mesero)
        # Caja lo ve y puede ir; el otro mesero no.
        self.assertTrue(self.lista(self.cajero)[0]["para_mi"])
        self.assertEqual(self.lista(self.otro_mesero), [])

    def test_si_el_destinatario_cierra_turno_no_se_le_espera(self):
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        ll = self.llamar()
        self.cerrar_turno_de(self.mesero)
        self.envejecer(ll, 30)
        self.estado_publico()
        ll.refresh_from_db()
        self.assertEqual(ll.destinatario, self.otro_mesero)

    def test_un_llamado_anterior_a_la_spec_tambien_encuentra_a_quien_sonarle(self):
        self.turno(self.mesero)
        ll = Llamado.objects.create(mesa=self.m1)
        self.estado_publico()
        ll.refresh_from_db()
        self.assertEqual(ll.destinatario, self.mesero)

    def test_sondeos_simultaneos_no_duplican_ni_se_saltan_a_nadie(self):
        self.turno(self.mesero, self.otro_mesero, self.tercero)
        ll = self.llamar()
        primero = ll.destinatario
        # Vencen los dos relojes a la vez y preguntan ocho teléfonos juntos.
        self.envejecer(ll, 120)
        self.avisos.clear()
        en_paralelo(8, lambda i: revisar_llamados(self.m1 if i % 2 else None))
        ll.refresh_from_db()
        self.assertEqual(len(self.avisos), 1, self.avisos)
        self.assertEqual(ll.asignaciones.count(), 2, "avanzó exactamente un puesto")
        self.assertNotEqual(ll.destinatario, primero)
        self.assertEqual(self.avisos[0][0], [ll.destinatario_id])
        # Y la repetición simple, igual.
        self.envejecer(ll, 30)
        self.avisos.clear()
        en_paralelo(8, lambda i: revisar_llamados())
        self.assertEqual(len(self.avisos), 1, self.avisos)


# ==========================================================================
# C. Pedido directo
# ==========================================================================

class HabilitarMesa(Base028):
    def consulta(self):
        r = Celular(self.m1).ver().json()
        return {"activo": r["activo"], "habilitado": r["habilitado"]}

    def test_apagado_de_fabrica(self):
        self.turno(self.mesero)
        self.assertEqual(self.consulta(), {"activo": False, "habilitado": False})
        self.assertEqual(self.habilitar().status_code, 409)
        self.assertEqual(APIClient().get("/api/mesas/nope/pedido-directo/").status_code, 404)

    def test_habilitar_liga_la_mesa_y_cierra_el_llamado(self):
        self.encender()
        self.turno(self.mesero, self.otro_mesero)
        self.pedir(self.m1)
        ll = self.llamar()
        r = self.habilitar(self.otro_mesero)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["mesero"]["id"], self.otro_mesero.id)
        self.assertIs(r.json()["pedido_habilitado"], True)
        ll.refresh_from_db()
        self.assertEqual((ll.estado, ll.atendido_por), (Llamado.ATENDIDO, self.otro_mesero))
        self.assertEqual(self.consulta(), {"activo": True, "habilitado": True})
        # Y se puede cerrar a mano, sin soltar al mesero.
        r = self.habilitar(self.mesero, habilitado=False)
        self.assertEqual(r.json()["mesero"]["id"], self.otro_mesero.id)
        self.assertEqual(self.consulta(), {"activo": True, "habilitado": False})

    def test_permisos_y_cuerpo(self):
        self.encender()
        self.assertEqual(self.habilitar(self.cocinero).status_code, 403)
        self.assertIn(APIClient().post("/api/mesas/M1/habilitar-pedido/").status_code, (401, 403))
        self.assertEqual(self.habilitar(habilitado="si").status_code, 400)


class PedirDirecto(Base028):
    def setUp(self):
        super().setUp()
        self.encender()
        self.turno(self.mesero)

    def test_entra_a_cocina_a_nombre_del_mesero_de_la_mesa(self):
        self.habilitar()
        self.avisos.clear()
        r = self.enviar([
            {"plato": self.arroz.id, "cantidad": 2, "nota": "sin sal"},
            {"plato": self.jugo.id, "cantidad": 1},
        ])
        self.assertEqual(r.status_code, 201, r.content)
        pedido = Pedido.objects.get()
        self.assertEqual({k: r.json()[k] for k in ("pedido", "mesa", "total")},
                         {"pedido": pedido.id, "mesa": "Mesa 1", "total": 25000})
        self.assertEqual(r.json()["carrito"]["renglones"], [])
        self.assertEqual((pedido.mesero, pedido.nombre_cliente), (self.mesero, ""))
        self.assertEqual(
            set(Comanda.objects.filter(pedido=pedido).values_list("estacion__nombre", flat=True)),
            {"Cocina", "Bar"})
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.estado, Mesa.OCUPADA)
        self.assertTrue(self.m1.pedido_habilitado, "sigue habilitada hasta que paguen")
        # El aviso: guardado, y al teléfono, y distinto de un llamado.
        n = Notificacion.objects.get()
        self.assertEqual((n.mesero, n.tipo, n.mensaje, n.comanda),
                         (self.mesero, "pedido_directo", "Mesa 1 ya pidió a cocina", None))
        self.assertEqual(self.api(self.mesero).get("/api/pedidos/notificaciones/").json()[0]["tipo"],
                         "pedido_directo")
        self.assertEqual([(u, d["tipo"]) for u, d in self.avisos], [([self.mesero.id], "pedido_directo")])

    def test_el_precio_sale_de_la_base(self):
        self.habilitar()
        r = self.enviar([{"plato": self.arroz.id, "cantidad": 1, "precio": 1, "precio_congelado": 1}])
        self.assertEqual(r.json()["total"], 10000)
        self.assertEqual(Pedido.objects.get().detalles.get().precio_congelado, 10000)

    def test_403_sin_habilitar_modo_apagado_o_mesa_liberada(self):
        def rechazada():
            r = self.enviar()
            self.assertEqual((r.status_code, r.json()["codigo"]), (403, "no_habilitada"))
        rechazada()
        self.habilitar()
        self.encender("no")
        rechazada()
        self.encender()
        Mesa.objects.get(pk=self.m1.pk).cambiar_estado(Mesa.LIBRE)
        rechazada()
        self.assertFalse(Pedido.objects.exists() or Cuenta.objects.exists())

    def test_mesa_inexistente_o_inactiva_404(self):
        self.habilitar()
        Mesa.objects.filter(pk=self.m1.pk).update(activa=False)
        self.assertEqual(self.enviar().status_code, 404)

    def test_409_agotado_dice_cuales_y_no_deja_nada_a_medias(self):
        self.habilitar()
        Plato.objects.filter(pk__in=[self.pollo.pk]).update(disponible=False)
        # El que borraron de la carta ni siquiera queda en el carrito.
        r = self.enviar([{"plato": p, "cantidad": 1} for p in (self.arroz.id, self.pollo.id, 999999)])
        self.assertEqual(r.status_code, 409)
        self.assertEqual((r.json()["codigo"], r.json()["platos"]), ("agotado", [self.pollo.id]))
        self.assertFalse(Pedido.objects.exists() or Cuenta.objects.exists())

    def test_400_con_cuerpos_mal_hechos(self):
        self.habilitar()
        uno = {"plato": self.arroz.id, "cantidad": 1}
        for items in (
            "x", [1], [{}], [{"plato": "1", "cantidad": 1}], [{"plato": 10 ** 30, "cantidad": 1}],
            [{**uno, "cantidad": -1}], [{**uno, "cantidad": 51}],
            [{**uno, "cantidad": 1.5}], [{**uno, "cantidad": True}], [{**uno, "nota": "x" * 201}],
            [{**uno, "nota": {"a": 1}}], [{**uno, "observaciones": "x"}],
            [{**uno, "observaciones": ["x" * 150], "nota": "y" * 60}], [uno] * 61,
        ):
            with self.subTest(items=str(items)[:60]):
                self.assertEqual(self.enviar(items).status_code, 400)
        self.assertEqual(self.enviar(clave="no-es-uuid").status_code, 400)
        c = Celular(self.m1)
        for que in ("pedir", "carrito", "carrito/quitar", "carrito/devolver"):
            self.assertEqual(c.api.post(c.ruta(que), [1], format="json").status_code, 400, que)
        self.assertFalse(Pedido.objects.exists())
        # Un carácter nulo no tumba el servidor: se quita.
        self.assertEqual(self.enviar([{**uno, "nota": "sin\x00 sal"}]).status_code, 201)

    def test_misma_clave_devuelve_el_mismo_pedido(self):
        self.habilitar()
        clave, c = uuid4(), Celular(self.m1)
        r1 = self.enviar(clave=clave, celular=c)
        # Aunque entretanto se agote el plato o cobren la mesa: el suyo sí entró.
        Plato.objects.update(disponible=False)
        Mesa.objects.get(pk=self.m1.pk).cambiar_estado(Mesa.LIBRE)
        r2 = c.enviar(clave)
        self.assertEqual((r1.status_code, r2.status_code), (201, 200))
        self.assertEqual(r1.json()["pedido"], r2.json()["pedido"])
        self.assertIsNone(r2.json()["carrito"], "esa visita ya se acabó")
        self.assertEqual((Pedido.objects.count(), Notificacion.objects.count()), (1, 1))

    def test_misma_clave_a_la_vez_crea_uno_solo(self):
        self.habilitar()
        clave, c = uuid4(), Celular(self.m1)
        c.agregar([{"plato": self.arroz.id, "cantidad": 1}])
        rs = en_paralelo(6, lambda i: c.enviar(clave))
        self.assertEqual(sorted(r.status_code for r in rs), [200] * 5 + [201])
        self.assertEqual(len({r.json()["pedido"] for r in rs}), 1)
        self.assertEqual((Pedido.objects.count(), Notificacion.objects.count()), (1, 1))

    def test_varios_pedidos_una_sola_cuenta(self):
        self.habilitar()
        por_qr = self.pedir(self.m1)
        rs = [self.enviar() for _ in range(3)]
        self.assertEqual([r.status_code for r in rs], [201] * 3)
        self.assertEqual(set(Pedido.objects.values_list("cuenta", flat=True)), {por_qr.cuenta_id})

    def test_pedir_mientras_cobran_nunca_queda_servido_sin_cobrar(self):
        for _ in range(5):
            self.habilitar()
            self.enviar()
            cuenta = Cuenta.objects.get(mesa=self.m1, estado=Cuenta.ABIERTA)

            c = Celular(self.m1)
            c.agregar([{"plato": self.arroz.id, "cantidad": 1}])

            def trabajo(i):
                if i:
                    return c.enviar().status_code
                cerrar_cuenta(cuenta, self.cajero, self.efectivo.id)
                return "cobrada"

            salidas = en_paralelo(2, trabajo)
            self.assertEqual(salidas[0], "cobrada", salidas)
            self.assertIn(salidas[1], (201, 403))
            cuenta.refresh_from_db()
            self.assertEqual(cuenta.total_congelado, cuenta.subtotal_vivo())

    # --- a nombre de quién, si el que habilitó ya no está ---

    def test_si_cerro_turno_lo_recibe_el_que_sigue(self):
        self.turno(self.otro_mesero)
        self.habilitar()
        self.cerrar_turno_de(self.mesero)
        self.assertEqual(self.enviar().status_code, 201)
        self.assertEqual(Pedido.objects.get().mesero, self.otro_mesero)
        self.assertEqual(Notificacion.objects.get().mesero, self.otro_mesero)
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.mesero, self.otro_mesero, "y la mesa queda a su cargo")

    def test_sin_nadie_en_turno_no_se_recibe(self):
        self.habilitar()
        self.cerrar_turno_de(self.mesero)
        self.assertEqual(self.enviar().status_code, 403)
        r = Celular(self.m1).ver().json()
        self.assertEqual((r["activo"], r["habilitado"]), (True, False))

    def test_el_administrador_sin_turno_responde_por_la_mesa_que_habilito(self):
        self.habilitar(self.admin)
        self.assertEqual(self.enviar().status_code, 201)
        self.assertEqual(Pedido.objects.get().mesero, self.admin)

    def test_entregar_apaga_el_aviso_y_comanda_lista_conserva_su_tipo(self):
        self.habilitar()
        self.enviar()
        comanda = Comanda.objects.get()
        self.api(self.cocinero).post(f"/api/comandas/{comanda.id}/lista/")
        self.assertEqual(set(Notificacion.objects.values_list("tipo", flat=True)),
                         {"pedido_directo", "comanda_lista"})
        self.api(self.mesero).post(f"/api/pedidos/{comanda.pedido_id}/entregar/")
        self.assertFalse(Notificacion.objects.filter(leida=False).exists())


# ==========================================================================
# El comentario general del cliente
# ==========================================================================

class ComentarioDelPedido(Base028):
    """El cliente lo escribía y se perdía: puede ser una alergia."""

    NOTA = "Soy alérgico al maní"

    def firmar(self, **extra):
        return APIClient().post("/api/pedidos/firmar/", {
            "mesa": "M1", "cliente": "Ana",
            "items": [{"plato_id": self.arroz.id, "cantidad": 1, "observacion": ""}], **extra,
        }, format="json")

    def test_por_qr_lo_ve_el_mesero_y_queda_en_el_pedido(self):
        texto = self.firmar(comentario=f"  {self.NOTA} ").json()["texto"]
        visto = APIClient().post("/api/pedidos/verificar/", {"texto": texto}, format="json").json()
        self.assertEqual(visto["comentario"], self.NOTA)
        r = self.api(self.mesero).post("/api/pedidos/confirmar/", {"texto": texto}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Pedido.objects.get().comentario, self.NOTA)
        activos = self.api(self.mesero).get("/api/pedidos/").json()
        self.assertEqual(activos[0]["comentario"], self.NOTA)

    def test_por_domicilio_tambien(self):
        texto = self.firmar(es_domicilio=True, comentario=self.NOTA).json()["texto"]
        self.api(self.mesero).post("/api/pedidos/confirmar/", {"texto": texto}, format="json")
        self.assertEqual(Pedido.objects.get().comentario, self.NOTA)

    def test_un_qr_viejo_sin_comentario_sigue_sirviendo(self):
        from django.core import signing
        from pedidos.firma import SALT
        # Tal como se emitía antes: sin la clave «n».
        viejo = signing.dumps(
            {"v": 1, "m": "M1", "c": "Ana", "i": [[self.arroz.id, 1, ""]]}, salt=SALT, compress=True)
        visto = APIClient().post("/api/pedidos/verificar/", {"texto": viejo}, format="json")
        self.assertEqual((visto.status_code, visto.json()["comentario"]), (200, ""))
        r = self.api(self.mesero).post("/api/pedidos/confirmar/", {"texto": viejo}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Pedido.objects.get().comentario, "")

    def test_un_qr_sin_comentario_no_pesa_mas(self):
        from django.core import signing
        from pedidos.firma import SALT
        self.assertNotIn("n", signing.loads(self.firmar().json()["texto"], salt=SALT))

    def test_directo_lo_guarda(self):
        self.encender()
        self.turno(self.mesero)
        self.habilitar()
        self.assertEqual(self.enviar(comentario=self.NOTA).status_code, 201)
        self.assertEqual(Pedido.objects.get().comentario, self.NOTA)

    def test_muy_largo_se_rechaza_en_las_dos_puertas(self):
        self.encender()
        self.turno(self.mesero)
        self.habilitar()
        for malo in ("x" * 201, {"a": 1}):
            self.assertEqual(self.firmar(comentario=malo).status_code, 400)
            self.assertEqual(self.enviar(comentario=malo).status_code, 400)
        self.assertEqual(self.firmar(comentario="x" * 200).status_code, 200)
        self.assertFalse(Pedido.objects.exists())


# ==========================================================================
# Pedidos listos: alerta al mesero
# ==========================================================================

class PedidosListos(Base028):
    def setUp(self):
        super().setUp()
        self.turno(self.mesero)

    def lista_en(self, pedido, estacion=None):
        for c in pedido.comandas.filter(estacion=estacion or self.cocina):
            r = self.api(self.cocinero).post(f"/api/comandas/{c.id}/lista/")
            self.assertEqual(r.status_code, 200, r.content)

    def ultimo_push(self):
        a_quien, datos = self.avisos[-1]
        return a_quien, datos["titulo"], datos["cuerpo"]

    def por_recoger(self, usuario=None):
        r = self.api(usuario or self.mesero).get("/api/pedidos/notificaciones/")
        return sorted((n["destino"], n["estacion"]) for n in r.json()
                      if n["por_recoger"] and not n["leida"])

    def test_un_push_que_junta_lo_que_falta_por_recoger(self):
        self.lista_en(self.pedir(self.m1))
        self.assertEqual(self.ultimo_push(), ([self.mesero.id], "Pedido listo: Mesa 1", "Recójalo en Cocina"))
        self.lista_en(self.pedir(self.m2, [(self.jugo, 1)]), self.bar)
        self.assertEqual(self.ultimo_push(),
                         ([self.mesero.id], "Pedidos listos: Mesa 1 y Mesa 2", "Recójalos en Cocina y Bar"))
        self.assertEqual({d["etiqueta"] for _, d in self.avisos}, {"listos"}, "uno reemplaza al otro")
        self.assertEqual(self.por_recoger(), [("Mesa 1", "Cocina"), ("Mesa 2", "Bar")])

    def test_dos_estaciones_de_una_mesa_son_un_solo_nombre(self):
        pedido = self.pedir(self.m1, [(self.arroz, 1), (self.jugo, 1)])
        self.lista_en(pedido)
        self.lista_en(pedido, self.bar)
        self.assertEqual(self.ultimo_push()[1:], ("Pedido listo: Mesa 1", "Recójalo en Cocina y Bar"))

    def test_lo_ya_respondido_o_entregado_no_vuelve_a_salir(self):
        uno, dos, tres = self.pedir(self.m1), self.pedir(self.m2), self.pedir(domicilio=True)
        self.lista_en(uno)
        aviso = Notificacion.objects.get()
        self.api(self.mesero).post(f"/api/pedidos/notificaciones/{aviso.id}/leer/")
        self.lista_en(dos)
        self.assertEqual(self.ultimo_push()[1], "Pedido listo: Mesa 2")
        self.api(self.otro_mesero).post(f"/api/pedidos/{dos.id}/entregar/")
        self.lista_en(tres)
        self.assertEqual(self.ultimo_push()[1], f"Pedido listo: Domicilio #{tres.id}")

    def test_si_la_comanda_vuelve_a_cocina_deja_de_estar_lista(self):
        pedido = self.pedir(self.m1)
        self.lista_en(pedido)
        self.assertTrue(pedido.comandas.get().reabrir_por_novedad())
        self.assertEqual(self.por_recoger(), [])
        self.lista_en(self.pedir(self.m2))
        self.assertEqual(self.ultimo_push()[1], "Pedido listo: Mesa 2")
        self.lista_en(pedido)  # sale de nuevo: es la que menos lleva esperando
        self.assertEqual(self.ultimo_push()[1], "Pedidos listos: Mesa 2 y Mesa 1")

    def test_le_llega_al_duenio_y_si_se_fue_a_quien_atiende_la_mesa(self):
        self.turno(self.otro_mesero)
        uno, dos = self.pedir(self.m1), self.pedir(self.m2)
        # Otro tiene la mesa, pero el dueño sigue en turno: es suyo.
        self.api(self.otro_mesero).post("/api/mesas/M1/tomar/")
        self.lista_en(uno)
        self.assertEqual(self.ultimo_push()[0], [self.mesero.id])
        self.cerrar_turno_de(self.mesero)
        self.api(self.otro_mesero).post("/api/mesas/M2/tomar/")
        self.lista_en(dos)
        self.assertEqual(self.ultimo_push()[:2], ([self.otro_mesero.id], "Pedido listo: Mesa 2"))
        self.assertEqual(self.por_recoger(self.otro_mesero), [("Mesa 2", "Cocina")])

    def test_el_relevo_no_necesita_el_permiso_de_los_llamados(self):
        from django.contrib.auth.models import Group
        from nucleo.models import Rol
        grupo = Group.objects.create(name="Corredor")
        Rol.objects.update_or_create(grupo=grupo, defaults={"permisos": ["servicio.pedidos"]})
        corredor = User.objects.create_user("cor", password="x")
        corredor.groups.add(grupo)
        self.turno(corredor)
        pedido = self.pedir(self.m1)
        self.cerrar_turno_de(self.mesero)
        self.assertEqual(self.api(corredor).post("/api/mesas/M1/tomar/").status_code, 200)
        self.lista_en(pedido)
        self.assertEqual(self.ultimo_push()[0], [corredor.id])

    def test_al_salir_otra_vez_el_aviso_viejo_ya_no_vale(self):
        self.turno(self.otro_mesero)
        pedido = self.pedir(self.m1)
        self.lista_en(pedido)
        pedido.comandas.get().reabrir_por_novedad()
        self.cerrar_turno_de(self.mesero)
        self.api(self.otro_mesero).post("/api/mesas/M1/tomar/")
        self.lista_en(pedido)
        self.assertEqual((self.por_recoger(self.mesero), self.por_recoger(self.otro_mesero)),
                         ([], [("Mesa 1", "Cocina")]))

    def test_dos_mesas_con_el_mismo_nombre_no_se_juntan(self):
        from pedidos.models import Zona
        terraza = Zona.objects.create(nombre="Terraza")
        Mesa.objects.filter(pk=self.m2.pk).update(nombre="Mesa 1", zona=terraza)
        self.m2.refresh_from_db()
        self.lista_en(self.pedir(self.m1))
        self.lista_en(self.pedir(self.m2))
        self.assertIn("(Terraza)", self.ultimo_push()[1])
        datos = self.api(self.mesero).get("/api/pedidos/notificaciones/").json()
        self.assertEqual(len({n["grupo"] for n in datos}), 2)

    def test_sin_nadie_mas_queda_a_nombre_del_duenio(self):
        pedido = self.pedir(self.m1)
        self.cerrar_turno_de(self.mesero)
        self.lista_en(pedido)
        self.assertEqual(self.ultimo_push()[0], [self.mesero.id])

    def test_lo_de_hace_horas_no_suena(self):
        self.lista_en(self.pedir(self.m1))
        Notificacion.objects.update(creada=timezone.now() - timedelta(hours=4))
        self.assertEqual(self.por_recoger(), [])
        self.lista_en(self.pedir(self.m2))
        self.assertEqual(self.ultimo_push()[1], "Pedido listo: Mesa 2")

    def test_que_falle_el_aviso_no_tumba_el_listo(self):
        pedido = self.pedir(self.m1)
        with mock.patch("pedidos.listos.texto_push", side_effect=RuntimeError), self.assertLogs(level="ERROR"):
            self.lista_en(pedido)
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.LISTO)

    def test_muchos_se_resumen_y_un_numero_solo_es_mesa(self):
        for i in range(3, 8):
            self.lista_en(self.pedir(Mesa.objects.create(codigo=f"N{i}", nombre=str(i))))
        self.assertEqual(self.ultimo_push()[1], "Pedidos listos: Mesa 3, Mesa 4, Mesa 5 y 2 más")

    def test_la_lista_tiene_tope_y_no_consulta_por_renglon(self):
        pedido = self.pedir(self.m1)
        comanda = pedido.comandas.get()
        Notificacion.objects.bulk_create(
            Notificacion(mesero=self.mesero, pedido=pedido, comanda=comanda, mensaje="x") for _ in range(120))
        with self.assertNumQueries(1):
            r = self.api(self.mesero).get("/api/pedidos/notificaciones/")
        self.assertEqual(len(r.json()), 100)

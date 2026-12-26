"""
Criterios de SPEC-027 (secciones 1, 4 y 5): zonas del salón, llamado al
mesero y avisos Web Push. Reutiliza la base de `pedidos.tests` para pedir por
el camino real (firmar el QR y confirmarlo).

SPEC-028 cambió a quién le suena un llamado: «sin destinatario» dejó de ser
«cualquiera del personal» y pasó a ser «caja». Las pruebas que afirmaban lo
viejo se actualizaron aquí; las de lo nuevo están en `tests_spec028`.
"""

from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from pedidos.llamados import destinatarios_push
from pedidos.models import Llamado, Mesa, SuscripcionPush, Zona
from pedidos.push import enviar_a_usuarios
from pedidos.tests import Base
from ventas.models import Turno
from ventas.operaciones import cerrar_cuenta

LLAVES = {
    "VAPID_PUBLIC_KEY": "BMGHA6JX9cpC71kRZgqOIg-nO4QXRnSNTyGbfkoa44h9rySylCJPW6iPZmoqwc-e1viJlYd93lGSfzzTCcD_sIg",
    "VAPID_PRIVATE_KEY": "DA4D7Gjw6fClY1759O8aKJ0gEE3ORz_vH606hsuEiQ8",
    "VAPID_SUBJECT": "mailto:prueba@terra.local",
}
SIN_LLAVES = {"VAPID_PUBLIC_KEY": "", "VAPID_PRIVATE_KEY": ""}


class Zonas(Base):
    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import User
        self.admin = User.objects.create_superuser("adm", password="x")

    def test_mesa_sin_zona_cae_en_la_zona_por_defecto(self):
        self.assertEqual(self.m1.zona.nombre, Zona.NOMBRE_POR_DEFECTO)

    def test_crud_y_borrar_solo_vacia(self):
        api = self.api(self.admin)
        r = api.post("/api/zonas/", {"nombre": "Terraza"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        terraza = r.json()["id"]
        # Con mesas: no se borra, se explica.
        api.patch(f"/api/mesas-admin/{self.m1.id}/", {"zona": terraza}, format="json")
        self.assertEqual(api.delete(f"/api/zonas/{terraza}/").status_code, 409)
        # Vacía: sí.
        api.patch(f"/api/mesas-admin/{self.m1.id}/", {"zona": self.m2.zona_id}, format="json")
        self.assertEqual(api.delete(f"/api/zonas/{terraza}/").status_code, 204)

    def test_mover_mesa_la_deja_al_final_de_la_zona_nueva(self):
        api = self.api(self.admin)
        piso = Zona.objects.create(nombre="Segundo piso", orden=5)
        Mesa.objects.create(codigo="M3", nombre="Mesa 3", zona=piso, orden=0)
        r = api.patch(f"/api/mesas-admin/{self.m1.id}/", {"zona": piso.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["zona_nombre"], "Segundo piso")
        self.assertEqual(r.json()["orden"], 1)

    def test_reordenar_zonas_y_mesas(self):
        api = self.api(self.admin)
        a = Zona.objects.create(nombre="A", orden=1)
        b = Zona.objects.create(nombre="B", orden=2)
        r = api.post("/api/zonas/reordenar/", {"ids": [b.id, a.id, self.m1.zona_id]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([z["nombre"] for z in r.json()][:2], ["B", "A"])
        r = api.post("/api/mesas-admin/reordenar/", {"zona": a.id, "ids": [self.m2.id, self.m1.id]},
                     format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([m["nombre"] for m in r.json()], ["Mesa 2", "Mesa 1"])

    def test_mesero_no_administra_zonas(self):
        self.assertEqual(self.api(self.mesero).get("/api/zonas/").status_code, 403)

    def test_salon_trae_zonas_en_orden_y_conserva_la_lista_plana(self):
        terraza = Zona.objects.create(nombre="Terraza", orden=-1)
        Zona.objects.create(nombre="Cerrada", orden=0, activa=False)
        self.m2.zona, self.m2.orden = terraza, 0
        self.m2.save()
        Llamado.objects.create(mesa=self.m2, motivo=Llamado.CUENTA)
        datos = self.api(self.mesero).get("/api/mesas/salon/").json()
        # Lo de siempre sigue ahí.
        self.assertEqual({m["codigo"] for m in datos["mesas"]}, {"M1", "M2"})
        self.assertIn("domicilios", datos)
        # Lo nuevo: zonas activas en orden, con su llamado por mesa.
        self.assertEqual([z["nombre"] for z in datos["zonas"]], ["Terraza", Zona.NOMBRE_POR_DEFECTO])
        m2 = datos["zonas"][0]["mesas"][0]
        self.assertEqual(m2["llamado"]["motivo"], "cuenta")
        self.assertIsNone(datos["zonas"][1]["mesas"][0]["llamado"])


@override_settings(**SIN_LLAVES)
class LlamadoAlMesero(Base):
    def llamar(self, mesa, motivo="atencion"):
        from rest_framework.test import APIClient
        return APIClient().post(f"/api/mesas/{mesa.codigo}/llamar/", {"motivo": motivo}, format="json")

    def test_sin_pedido_y_sin_nadie_en_turno_va_a_caja(self):
        r = self.llamar(self.m1)
        self.assertEqual(r.status_code, 201, r.content)
        ll = Llamado.objects.get()
        self.assertIsNone(ll.destinatario)
        self.assertIsNotNone(ll.a_caja_en)
        self.assertIsNone(ll.pedido)

    def test_con_pedido_y_turno_abierto_va_al_mesero_del_pedido(self):
        pedido = self.pedir(self.m1)
        Turno.objects.create(responsable=self.mesero)
        self.assertEqual(self.llamar(self.m1).status_code, 201)
        ll = Llamado.objects.get()
        self.assertEqual(ll.destinatario, self.mesero)
        self.assertEqual(ll.pedido, pedido)
        # Le aparece a él, no al otro mesero.
        self.assertEqual(len(self.api(self.mesero).get("/api/llamados/").json()), 1)
        self.assertEqual(self.api(self.otro_mesero).get("/api/llamados/").json(), [])

    def test_mesero_sin_turno_pasa_al_que_si_esta(self):
        self.pedir(self.m1)
        Turno.objects.create(responsable=self.mesero, estado=Turno.CERRADO)
        Turno.objects.create(responsable=self.otro_mesero)
        self.llamar(self.m1)
        self.assertEqual(Llamado.objects.get().destinatario, self.otro_mesero)
        self.assertEqual(len(self.api(self.otro_mesero).get("/api/llamados/").json()), 1)
        self.assertEqual(self.api(self.mesero).get("/api/llamados/").json(), [])

    def test_cuenta_cobrada_ya_no_es_pedido_abierto(self):
        pedido = self.pedir(self.m1)
        Turno.objects.create(responsable=self.mesero)
        Turno.objects.create(responsable=self.otro_mesero)
        cerrar_cuenta(pedido.cuenta, self.cajero, medio_pago_id=self.efectivo.id)
        self.llamar(self.m1)
        ll = Llamado.objects.get()
        self.assertIsNone(ll.pedido)
        # Ya no es «su» mesa: le toca al que menos pedidos lleva hoy.
        self.assertEqual(ll.destinatario, self.otro_mesero)

    def test_idempotente_mientras_esta_pendiente(self):
        r1 = self.llamar(self.m1)
        r2 = self.llamar(self.m1, "cuenta")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r1.json()["id"], r2.json()["id"])
        self.assertEqual(Llamado.objects.count(), 1)

    def test_429_antes_de_20_segundos_y_luego_si(self):
        r = self.llamar(self.m1)
        self.api(self.mesero).post(f"/api/llamados/{r.json()['id']}/atender/")
        r = self.llamar(self.m1)
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        Llamado.objects.update(creado=timezone.now() - timedelta(seconds=21))
        self.assertEqual(self.llamar(self.m1).status_code, 201)

    def test_mesa_inactiva_o_codigo_invalido_404(self):
        self.m1.activa = False
        self.m1.save()
        self.assertEqual(self.llamar(self.m1).status_code, 404)
        from rest_framework.test import APIClient
        self.assertEqual(APIClient().post("/api/mesas/nope/llamar/").status_code, 404)
        self.assertEqual(APIClient().get("/api/mesas/nope/llamado/").status_code, 404)

    def test_atender_y_estado_publico(self):
        from rest_framework.test import APIClient
        self.assertIsNone(APIClient().get(f"/api/mesas/{self.m1.codigo}/llamado/").json()["llamado"])
        r = self.llamar(self.m1)
        r = self.api(self.mesero).post(f"/api/llamados/{r.json()['id']}/atender/")
        self.assertEqual(r.status_code, 200)
        estado = APIClient().get(f"/api/mesas/{self.m1.codigo}/llamado/").json()["llamado"]
        self.assertEqual(estado["estado"], "atendido")
        # El segundo que toca «Ya voy» se entera de que alguien ya fue.
        self.assertEqual(
            self.api(self.otro_mesero).post(f"/api/llamados/{estado['id']}/atender/").status_code, 409,
        )

    def test_cocina_no_ve_llamados(self):
        self.assertEqual(self.api(self.cocinero).get("/api/llamados/").status_code, 403)

    def test_push_al_destinatario_o_a_caja(self):
        sin_nadie = Llamado.objects.create(mesa=self.m1)
        self.assertEqual(destinatarios_push(sin_nadie), [self.cajero.id])
        para_uno = Llamado.objects.create(mesa=self.m2, destinatario=self.mesero)
        self.assertEqual(destinatarios_push(para_uno), [self.mesero.id])


class Push(Base):
    def suscribir(self, usuario=None):
        return SuscripcionPush.objects.create(
            usuario=usuario or self.mesero, endpoint="https://push.test/abc", p256dh="p", auth="a",
        )

    @override_settings(**SIN_LLAVES)
    def test_sin_llaves_no_hace_nada_ni_falla(self):
        self.suscribir()
        with mock.patch("pywebpush.webpush") as webpush:
            self.assertEqual(enviar_a_usuarios([self.mesero.id], {"titulo": "x"})["enviadas"], 0)
            r = self.api(self.mesero).get("/api/push/clave-publica/").json()
            self.assertFalse(r["activo"])
            # Un llamado se crea igual, sin avisos.
            from rest_framework.test import APIClient
            self.assertEqual(APIClient().post(f"/api/mesas/{self.m1.codigo}/llamar/").status_code, 201)
            self.assertEqual(self.api(self.mesero).post("/api/push/probar/").status_code, 503)
        webpush.assert_not_called()

    @override_settings(**LLAVES)
    def test_410_borra_la_suscripcion(self):
        from pywebpush import WebPushException
        self.suscribir()
        respuesta = mock.Mock(status_code=410, text="gone")
        with mock.patch("pywebpush.webpush", side_effect=WebPushException("gone", response=respuesta)):
            r = self.api(self.mesero).post("/api/push/probar/")
        self.assertEqual(r.json(), {"enviadas": 0, "borradas": 1, "fallidas": 0})
        self.assertFalse(SuscripcionPush.objects.exists())

    @override_settings(**LLAVES)
    def test_otro_error_no_borra_y_envio_correcto_cuenta(self):
        from pywebpush import WebPushException
        self.suscribir()
        respuesta = mock.Mock(status_code=500, text="error")
        with mock.patch("pywebpush.webpush", side_effect=WebPushException("x", response=respuesta)):
            self.assertEqual(enviar_a_usuarios([self.mesero.id], {})["fallidas"], 1)
        self.assertTrue(SuscripcionPush.objects.exists())
        with mock.patch("pywebpush.webpush") as webpush:
            self.assertEqual(enviar_a_usuarios([self.mesero.id], {})["enviadas"], 1)
        self.assertEqual(webpush.call_args.kwargs["vapid_claims"], {"sub": "mailto:prueba@terra.local"})

    @override_settings(**LLAVES)
    def test_llamado_dispara_el_envio_en_segundo_plano(self):
        self.suscribir(self.otro_mesero)
        Turno.objects.create(responsable=self.otro_mesero)
        with mock.patch("pedidos.push.threading.Thread") as hilo:
            from rest_framework.test import APIClient
            APIClient().post(f"/api/mesas/{self.m1.codigo}/llamar/", {"motivo": "cuenta"}, format="json")
        usuarios, datos = hilo.call_args.kwargs["args"]
        self.assertEqual(usuarios, [self.otro_mesero.id])
        self.assertEqual(datos["titulo"], "Te solicitan en la Mesa 1")
        self.assertTrue(datos["cuerpo"].startswith("Pide la cuenta"))
        hilo.return_value.start.assert_called_once()

    def test_suscribir_y_desuscribir(self):
        api = self.api(self.mesero)
        cuerpo = {"endpoint": "https://push.test/xyz", "keys": {"p256dh": "p", "auth": "a"}}
        self.assertEqual(api.post("/api/push/suscribir/", cuerpo, format="json").status_code, 201)
        self.assertEqual(api.post("/api/push/suscribir/", cuerpo, format="json").status_code, 200)
        self.assertEqual(SuscripcionPush.objects.count(), 1)
        self.assertEqual(api.post("/api/push/suscribir/", {"endpoint": "x"}, format="json").status_code, 400)
        # Otro no puede borrar la mía.
        self.api(self.otro_mesero).post("/api/push/desuscribir/", {"endpoint": cuerpo["endpoint"]})
        self.assertEqual(SuscripcionPush.objects.count(), 1)
        api.post("/api/push/desuscribir/", {"endpoint": cuerpo["endpoint"]})
        self.assertEqual(SuscripcionPush.objects.count(), 0)

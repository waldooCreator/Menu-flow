"""Criterios de SPEC-029: el pase que da el QR y el carrito de la mesa."""

from datetime import timedelta
from uuid import uuid4

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from configuracion.models import Parametro
from menu.models import Plato
from pedidos.models import Mesa, PaseMesa, Pedido, RenglonCarrito, Visita
from pedidos.tests_spec028 import Base028, Celular
from ventas.models import Cuenta
from ventas.operaciones import cerrar_cuenta
from ventas.tests import en_paralelo


class Base029(Base028):
    def setUp(self):
        super().setUp()
        self.encender()
        self.turno(self.mesero)

    def ajustar(self, clave, valor):
        Parametro.objects.update_or_create(clave=clave, defaults={
            "etiqueta": "x", "grupo": "operacion", "tipo": "texto", "valor": valor})
        cache.clear()

    def uno(self, plato=None, cantidad=1, **extra):
        return [{"plato": (plato or self.arroz).id, "cantidad": cantidad, **extra}]

    def salon(self, codigo="M1"):
        mesas = self.api(self.mesero).get("/api/mesas/salon/").json()["mesas"]
        return next(m for m in mesas if m["codigo"] == codigo)

    def rechazado(self, r, status, codigo):
        self.assertEqual((r.status_code, r.json().get("codigo")), (status, codigo), r.content)


class PaseDeLaVisita(Base029):
    def test_escanear_entrega_el_pase_y_la_pagina_sola_no_sirve(self):
        c = Celular(self.m1)
        r = c.escanear()
        self.assertEqual((r.status_code, r["Location"], r["Cache-Control"]), (302, "/mesa", "no-store"))
        galleta = r.cookies["pase_mesa"]
        self.assertTrue(galleta["httponly"])
        self.assertEqual(galleta["samesite"], "Lax")
        self.assertEqual(c.api.get("/api/visita/").json(),
                         {"codigo": "M1", "nombre": "Mesa 1", "zona": self.m1.zona.nombre})
        # Otro celular al que le pasaron la dirección, o el mismo sin escanear.
        self.rechazado(APIClient().get("/api/visita/"), 403, "visita_terminada")

    def test_un_qr_que_no_es_o_el_enlace_de_un_plato(self):
        self.assertEqual(APIClient().get("/m/nope")["Location"], "/mesa?aviso=desconocida")
        # No conserva el pase de otra mesa: quedaría pidiendo para allá.
        c = Celular(self.m1)
        c.api.get("/m/nope")
        self.rechazado(c.api.get("/api/visita/"), 403, "visita_terminada")
        r = APIClient().get("/m/M1/?plato=5&vista=3d&aviso=x")
        self.assertEqual(r["Location"], "/mesa?plato=5&vista=3d")
        Mesa.objects.filter(pk=self.m1.pk).update(activa=False)
        self.assertEqual(APIClient().get("/m/M1")["Location"], "/mesa?aviso=desconocida")

    def test_mirar_el_enlace_sin_abrirlo_no_empieza_una_visita(self):
        self.assertEqual(APIClient().head("/m/M1").status_code, 200)
        self.assertFalse(Visita.objects.exists())

    def test_sin_pase_o_con_el_de_otra_mesa_no_se_llama_ni_se_pide(self):
        self.habilitar()
        self.habilitar(mesa=self.m2)
        ajeno = Celular(self.m2)
        ajeno.mesa = self.m1
        nadie = Celular(self.m1)
        nadie.api = APIClient()
        for c in (ajeno, nadie):
            for que in ("llamar", "carrito", "carrito/quitar", "carrito/devolver"):
                self.rechazado(c.post(que), 403, "visita_terminada")
            self.rechazado(c.enviar(), 403, "visita_terminada")
            self.rechazado(c.ver(), 403, "visita_terminada")

    def test_al_cobrar_o_liberar_muere_y_no_sirve_para_los_que_siguen(self):
        def cobrar(liberar):
            cuenta = Cuenta.objects.get(mesa=self.m1, estado=Cuenta.ABIERTA)
            cerrar_cuenta(cuenta, self.cajero, self.efectivo.id, liberar_mesa=liberar)

        for terminar in (
            lambda: cobrar(True), lambda: cobrar(False),
            lambda: self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": "libre"}),
        ):
            self.habilitar()
            c = Celular(self.m1)
            self.assertEqual(self.enviar(celular=c).status_code, 201)
            c.agregar(self.uno())
            terminar()
            # Llegan otros, y el mesero les habilita la misma mesa.
            self.habilitar()
            self.rechazado(c.api.get("/api/visita/"), 403, "visita_terminada")
            self.rechazado(c.ver(), 403, "visita_terminada")
            self.rechazado(c.enviar(), 403, "visita_terminada")
            self.rechazado(c.post("llamar"), 403, "visita_terminada")
            # Los nuevos no ven lo que dejaron los de antes.
            self.assertEqual(Celular(self.m1).ver().json()["carrito"]["renglones"], [])

    def test_escanear_otra_vez_en_la_misma_visita_no_empieza_de_cero(self):
        self.habilitar()
        c = Celular(self.m1)
        c.agregar(self.uno())
        c.escanear()
        self.assertEqual(PaseMesa.objects.count(), 1)
        self.assertEqual(len(c.ver().json()["carrito"]["renglones"]), 1)

    def test_se_van_sin_pedir_y_la_mesa_sigue_libre(self):
        self.habilitar()
        a = Celular(self.m1)
        a.agregar(self.uno())
        self.habilitar(habilitado=False)
        self.assertEqual((self.salon()["estado"], self.salon()["visita_abierta"]), ("libre", True))
        self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": "libre"})
        self.assertIs(self.salon()["visita_abierta"], False)
        self.habilitar()
        self.rechazado(a.ver(), 403, "visita_terminada")
        self.assertEqual(Celular(self.m1).ver().json()["carrito"]["renglones"], [])

    def test_el_tiempo_cuenta_desde_quien_llega_y_desde_que_lo_atienden(self):
        def por_vencer():
            Visita.objects.update(vence=timezone.now() + timedelta(minutes=5))

        def queda():
            return Visita.objects.get().vence - timezone.now()
        Celular(self.m1)
        por_vencer()
        Celular(self.m1)
        self.assertGreater(queda(), timedelta(hours=3))
        por_vencer()
        self.pedir(self.m1)
        self.assertGreater(queda(), timedelta(hours=3))
        # Habilitada, escanear no alarga: una olvidada no se cerraría nunca.
        self.habilitar()
        por_vencer()
        Celular(self.m1)
        self.assertLess(queda(), timedelta(hours=1))

    def test_regenerar_el_codigo_saca_a_los_que_entraron_con_el_viejo(self):
        self.habilitar()
        c = Celular(self.m1)
        r = self.api(self.admin).post(f"/api/mesas-admin/{self.m1.id}/regenerar-codigo/")
        self.assertEqual(r.status_code, 200, r.content)
        self.rechazado(c.api.get("/api/visita/"), 403, "visita_terminada")
        self.m1.refresh_from_db()
        self.assertFalse(self.m1.pedido_habilitado)

    def test_revertir_devuelve_la_visita_con_su_carrito(self):
        def estado(valor, **extra):
            return self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": valor, **extra}, format="json")
        self.habilitar()
        c = Celular(self.m1)
        self.enviar(celular=c)
        c.agregar(self.uno(self.jugo))
        estado("libre")
        self.rechazado(c.ver(), 403, "visita_terminada")
        estado("ocupada", revertir=True)
        self.assertEqual(len(c.ver().json()["carrito"]["renglones"]), 1)
        self.assertEqual(self.salon()["mesero"]["id"], self.mesero.id)
        # Sin pedirlo expresamente no; tarde tampoco; y si se cobró, nunca.
        estado("libre")
        estado("ocupada")
        self.rechazado(c.ver(), 403, "visita_terminada")
        Visita.objects.update(cerrada_en=timezone.now() - timedelta(minutes=11))
        estado("ocupada", revertir=True)
        self.rechazado(c.ver(), 403, "visita_terminada")
        c.escanear()
        cerrar_cuenta(Cuenta.objects.get(estado=Cuenta.ABIERTA), self.cajero, self.efectivo.id)
        estado("ocupada", revertir=True)
        self.rechazado(c.ver(), 403, "visita_terminada")

    def test_deshacer_un_apartar_no_saca_a_nadie(self):
        def estado(valor, **extra):
            return self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": valor, **extra}, format="json")
        self.habilitar()
        c = Celular(self.m1)
        c.agregar(self.uno())
        estado("apartada")
        self.assertEqual(estado("libre", revertir=True).json()["estado"], "libre")
        self.assertEqual(len(c.ver().json()["carrito"]["renglones"]), 1)
        self.assertTrue(self.salon()["pedido_habilitado"])

    def test_liberada_y_despues_cobrada_no_se_reabre(self):
        self.habilitar()
        c = Celular(self.m1)
        self.enviar(celular=c)
        self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": "libre"})
        cerrar_cuenta(Cuenta.objects.get(estado=Cuenta.ABIERTA), self.cajero, self.efectivo.id)
        r = self.api(self.mesero).post("/api/mesas/M1/estado/", {"estado": "ocupada", "revertir": True}, format="json")
        self.assertIs(r.json()["visita_revertida"], False)
        self.rechazado(c.ver(), 403, "visita_terminada")

    def test_vence_con_el_tiempo_y_la_mesa_deja_de_estar_habilitada(self):
        self.ajustar("pase-duracion-horas", "2")
        self.habilitar()
        visita = Visita.objects.get()
        self.assertAlmostEqual(visita.vence, timezone.now() + timedelta(hours=2), delta=timedelta(minutes=1))
        c = Celular(self.m1)
        Visita.objects.update(vence=timezone.now() - timedelta(seconds=1))
        self.rechazado(c.ver(), 403, "visita_terminada")
        self.assertIs(self.salon()["pedido_habilitado"], False)
        # Escanear abre otra visita, sin el permiso de la que se venció.
        nuevo = Celular(self.m1)
        self.assertIs(nuevo.ver().json()["habilitado"], False)
        self.habilitar()
        self.assertIsNone(nuevo.agregar(self.uno()))
        self.assertEqual(Visita.objects.filter(cerrada_en__isnull=True).count(), 1)

    def test_volver_a_habilitar_alarga_la_visita(self):
        self.habilitar()
        c = Celular(self.m1)
        Visita.objects.update(vence=timezone.now() + timedelta(minutes=1))
        self.habilitar()
        self.assertGreater(Visita.objects.get().vence, timezone.now() + timedelta(hours=3))
        self.assertIs(c.ver().json()["habilitado"], True)

    def test_una_duracion_mal_escrita_no_deja_a_nadie_afuera(self):
        for valor in ("", "cero", "0", "-3", "nan", "inf", "1e9"):
            with self.subTest(valor=valor):
                Visita.objects.all().delete()
                self.ajustar("pase-duracion-horas", valor)
                self.habilitar()
                self.assertGreater(Visita.objects.get().vence, timezone.now() + timedelta(hours=3))

    def test_escanear_a_la_vez_abre_una_sola_visita(self):
        en_paralelo(6, lambda i: Celular(self.m1))
        self.assertEqual((Visita.objects.count(), PaseMesa.objects.count()), (1, 6))

    def test_con_el_pedido_directo_apagado_el_pase_igual_deja_llamar(self):
        self.encender("no")
        c = Celular(self.m1)
        self.assertEqual(c.ver().json(), {
            "activo": False, "habilitado": False, "carrito": None})
        self.assertEqual(c.post("llamar").status_code, 201)

    def test_la_base_no_guarda_el_token_y_lo_viejo_se_borra(self):
        c = Celular(self.m1)
        token = c.api.cookies["pase_mesa"].value
        self.assertNotEqual(PaseMesa.objects.get().huella, token)
        Visita.objects.update(cerrada_en=timezone.now() - timedelta(hours=25))
        Celular(self.m1)
        self.assertEqual((Visita.objects.count(), PaseMesa.objects.count()), (1, 1))


class CarritoDeLaMesa(Base029):
    def setUp(self):
        super().setUp()
        self.habilitar()
        self.ana, self.luis = Celular(self.m1), Celular(self.m1)

    def ver(self, c):
        return c.ver().json()["carrito"]

    def test_todos_ven_lo_de_todos_y_sale_un_solo_pedido(self):
        self.ana.agregar([{"plato": self.arroz.id, "cantidad": 1, "observaciones": ["Sin cebolla"],
                           "nota": "poca sal"}], comentario="Alérgica al maní")
        self.luis.agregar(self.uno(cantidad=2) + self.uno(self.jugo))
        visto = self.ver(self.ana)
        self.assertEqual([(r["comensal"] == visto["yo"], r["plato"], r["cantidad"]) for r in visto["renglones"]],
                         [(True, self.arroz.id, 1), (False, self.arroz.id, 2), (False, self.jugo.id, 1)])
        self.assertEqual([p["numero"] for p in visto["comensales"]], [1, 2])
        self.ana.version = visto["version"]
        r = self.ana.enviar()
        self.assertEqual(r.status_code, 201, r.content)
        pedido = Pedido.objects.get()
        self.assertEqual(
            sorted((d.plato_id, d.cantidad, d.observacion) for d in pedido.detalles.all()),
            sorted([(self.arroz.id, 1, "Sin cebolla, poca sal"), (self.arroz.id, 2, ""), (self.jugo.id, 1, "")]))
        self.assertEqual(pedido.comentario, "Alérgica al maní")
        # A Luis le dice que ya se envió lo de todos, y empieza otra ronda.
        despues = self.ver(self.luis)
        self.assertEqual((despues["renglones"], despues["comentarios"]), ([], []))
        self.assertEqual((despues["ultimo_envio"]["pedido"], despues["ultimo_envio"]["comensal"]),
                         (pedido.id, visto["yo"]))
        self.assertEqual(despues["ultimo_envio"]["total"], r.json()["total"])
        self.rechazado(self.luis.enviar(), 409, "vacio")

    def test_el_numero_es_el_orden_en_que_agregan(self):
        def numeros():
            return [p["numero"] for p in self.ver(self.ana)["comensales"]]
        self.luis.agregar(self.uno())
        self.assertEqual(numeros(), [1, None], "Ana solo está mirando")
        self.ana.agregar(self.uno())
        self.assertEqual(self.ver(self.luis)["renglones"][1]["comensal"], self.ver(self.ana)["yo"])
        self.assertEqual(numeros(), [1, 2])
        self.luis.version = self.ana.version
        self.luis.enviar()
        self.luis.agregar(self.uno())
        self.assertEqual(self.ver(self.luis)["comensales"][0]["numero"], 1, "el mismo en toda la visita")

    def test_agregar_por_primera_vez_a_la_vez_no_repite_numero(self):
        cs = [Celular(self.m1) for _ in range(5)]
        rs = en_paralelo(5, lambda i: cs[i].carrito(renglones=self.uno()))
        self.assertEqual({r.status_code for r in rs}, {200})
        self.assertEqual(sorted(PaseMesa.objects.exclude(numero=None).values_list("numero", flat=True)),
                         [1, 2, 3, 4, 5])

    def test_lo_igual_sale_junto(self):
        for c in (self.ana, self.luis):
            c.agregar(self.uno(self.jugo, 2))
        self.assertEqual(self.luis.enviar().status_code, 201)
        self.assertEqual([d.cantidad for d in Pedido.objects.get().detalles.all()], [4])

    def test_si_cambio_mientras_confirmaba_no_se_envia(self):
        self.ana.agregar(self.uno())
        self.luis.agregar(self.uno(self.jugo))
        r = self.ana.enviar()
        self.rechazado(r, 409, "cambio")
        self.assertEqual(len(r.json()["carrito"]["renglones"]), 2)
        self.ana.version = r.json()["carrito"]["version"]
        self.assertEqual(self.ana.enviar().status_code, 201)

    def test_dos_envian_a_la_vez_y_sale_uno(self):
        for _ in range(4):
            Pedido.objects.all().delete()
            self.ana.agregar(self.uno())
            self.luis.agregar(self.uno(self.jugo))
            self.ana.version = self.luis.version
            rs = en_paralelo(2, lambda i: (self.ana, self.luis)[i].enviar())
            self.assertEqual(sorted(r.status_code for r in rs), [201, 409])
            self.assertEqual(Pedido.objects.count(), 1)

    def test_agregar_mientras_envian_no_pierde_ni_repite(self):
        for i in range(5):
            Pedido.objects.all().delete()
            RenglonCarrito.objects.all().delete()
            self.ana.agregar(self.uno())
            rs = en_paralelo(2, lambda n: self.ana.enviar() if n else self.luis.carrito(
                renglones=self.uno(self.jugo)))
            self.assertEqual(rs[0].status_code, 200)
            self.assertIn(rs[1].status_code, (201, 409))
            # El jugo sigue en el carrito: nunca se fue sin que Ana lo viera.
            self.assertEqual(RenglonCarrito.objects.filter(plato=self.jugo).count(), 1)
            self.luis.carrito(renglones=self.uno(self.jugo, 0))

    def test_repetir_el_mismo_cambio_no_suma_ni_sube_la_version(self):
        self.ana.agregar(self.uno(cantidad=3))
        antes = self.ana.version
        self.ana.agregar(self.uno(cantidad=3))
        self.assertEqual((self.ana.version, RenglonCarrito.objects.get().cantidad), (antes, 3))
        self.ana.agregar(self.uno(cantidad=0))
        self.assertFalse(RenglonCarrito.objects.exists())

    def test_sin_cambios_no_se_manda_el_carrito(self):
        self.ana.agregar(self.uno())
        self.assertIsNone(self.luis.ver(self.ana.version).json()["carrito"])
        self.assertIsNotNone(self.luis.ver(self.ana.version - 1).json()["carrito"])

    def test_quitar_lo_de_otro_avisa_y_se_puede_devolver(self):
        self.ana.agregar(self.uno(nota="sin sal"))
        renglon = self.ver(self.luis)["renglones"][0]["id"]
        r = self.luis.carrito("carrito/quitar", renglon=renglon).json()
        self.assertEqual(r["renglones"], [])
        aviso = self.ver(self.ana)["quitados"][0]
        self.assertEqual((aviso["nombre"], aviso["por"]), (self.arroz.nombre, r["yo"]))
        self.rechazado(self.ana.enviar(), 409, "vacio")
        # Repetir no hace nada; devolver lo deja como estaba.
        self.assertEqual(self.luis.carrito("carrito/quitar", renglon=renglon).json()["version"], r["version"])
        r = self.ana.carrito("carrito/devolver", renglon=renglon).json()
        self.assertEqual((r["renglones"][0]["nota"], r["quitados"]), ("sin sal", []))
        # Y si su dueño lo vuelve a pedir desde la carta, también.
        self.luis.carrito("carrito/quitar", renglon=renglon)
        self.ana.agregar(self.uno(cantidad=2))
        self.assertEqual([x["cantidad"] for x in self.ver(self.luis)["renglones"]], [2])
        # Lo propio se borra sin dejar aviso.
        self.assertEqual(self.ana.carrito("carrito/quitar", renglon=renglon).json()["quitados"], [])

    def test_no_se_toca_el_carrito_de_otra_mesa(self):
        self.habilitar(mesa=self.m2)
        otra = Celular(self.m2)
        otra.agregar(self.uno())
        ajeno = RenglonCarrito.objects.get().id
        self.assertEqual(self.ana.carrito("carrito/quitar", renglon=ajeno).status_code, 200)
        self.assertIsNone(RenglonCarrito.objects.get().quitado_en)

    def test_cada_celular_sabe_que_iba_de_lo_suyo(self):
        self.ana.agregar(self.uno(cantidad=2))
        self.luis.agregar(self.uno(self.jugo))
        self.assertEqual(self.luis.enviar().json()["carrito"]["ultimo_envio"]["mio"],
                         [{"plato": self.jugo.id, "cantidad": 1}])
        self.assertEqual(self.ver(self.ana)["ultimo_envio"]["mio"], [{"plato": self.arroz.id, "cantidad": 2}])
        self.assertEqual(self.ver(Celular(self.m1))["ultimo_envio"]["mio"], [])
        self.luis.agregar(self.uno())
        self.luis.enviar()
        self.assertEqual(self.ver(self.ana)["ultimo_envio"]["mio"], [], "en este no iba nada de Ana")

    def test_lo_que_quitaron_se_sigue_sabiendo_despues_de_enviar(self):
        self.ana.agregar(self.uno() + self.uno(self.jugo))
        renglon = next(r for r in self.ver(self.luis)["renglones"] if r["plato"] == self.arroz.id)["id"]
        self.luis.carrito("carrito/quitar", renglon=renglon)
        self.assertEqual(self.luis.enviar().status_code, 201)
        visto = self.ver(self.ana)
        self.assertEqual([q["nombre"] for q in visto["quitados"]], [self.arroz.nombre])
        self.assertEqual(visto["ultimo_envio"]["mio"], [{"plato": self.jugo.id, "cantidad": 1}])
        self.assertEqual(len(self.ana.carrito("carrito/devolver", renglon=renglon).json()["renglones"]), 1)

    def test_el_comentario_de_quien_quedo_sin_platos_no_va(self):
        self.ana.agregar(self.uno(), comentario="Alérgica al maní")
        self.ana.agregar(self.uno(cantidad=0))
        self.luis.agregar(self.uno(), comentario="Con afán")
        self.assertEqual(self.luis.enviar().status_code, 201)
        self.assertEqual(Pedido.objects.get().comentario, "Con afán")
        self.assertEqual(PaseMesa.objects.filter(comentario="Alérgica al maní").count(), 1)

    def test_borrar_un_plato_de_la_carta_cambia_la_version(self):
        nuevo = Plato.objects.create(nombre="Nuevo", categoria=self.arroz.categoria, precio=1)
        self.ana.agregar(self.uno(nuevo) + self.uno())
        nuevo.delete()
        self.rechazado(self.ana.enviar(), 409, "cambio")
        self.assertEqual(len(self.luis.ver(self.ana.version).json()["carrito"]["renglones"]), 1)

    def test_topes_de_la_mesa(self):
        platos = Plato.objects.bulk_create([
            Plato(nombre=f"P{i}", categoria=self.arroz.categoria, precio=1) for i in range(61)])
        self.assertIsNone(self.ana.agregar([{"plato": p.id, "cantidad": 1} for p in platos[:60]]))
        self.assertEqual(self.luis.agregar(self.uno()).status_code, 400)
        self.assertEqual(RenglonCarrito.objects.count(), 60)
        self.assertEqual(self.ana.carrito(comentario="x" * 201).status_code, 400)
        for _ in range(9):
            Celular(self.m1).carrito(comentario="x" * 200)
        self.assertEqual(self.ana.carrito(comentario="x" * 200).status_code, 400, "no caben en el pedido")
        self.ana.version = self.ver(self.ana)["version"]
        self.assertEqual(self.ana.enviar(uuid4()).status_code, 201)

    def test_deshabilitar_cierra_el_carrito_pero_no_lo_bota(self):
        self.ana.agregar(self.uno())
        self.habilitar(habilitado=False)
        self.rechazado(self.ana.carrito(renglones=self.uno()), 403, "no_habilitada")
        self.rechazado(self.ana.enviar(), 403, "no_habilitada")
        self.habilitar()
        self.assertEqual(len(self.ver(self.ana)["renglones"]), 1)
        self.assertEqual(self.ana.enviar().status_code, 201)

    def test_consultas_no_crecen_con_la_mesa(self):
        def contar():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection, ) as c:
                self.ana.ver()
            return len(c)
        self.ana.agregar(self.uno(), comentario="a")
        antes = contar()
        for _ in range(4):
            Celular(self.m1).agregar(self.uno() + self.uno(self.jugo), comentario="b")
        self.assertEqual(contar(), antes)

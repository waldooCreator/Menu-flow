"""
SPEC-028, sección A: impresoras.

`TransactionTestCase` porque todo lo automático ocurre después del commit, y
con `TestCase` ese momento no llega nunca. La última clase corre el programa
del local de verdad, contra una impresora falsa: vincular → comanda → bytes.
"""

import base64
import hashlib
import io
import json
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import timedelta
from importlib import util
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import LiveServerTestCase, SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from estaciones.models import Comanda, Estacion
from impresion import cola
from impresion.documento import Documento, a_escpos, a_texto, limpiar, lineas_de
from impresion.models import (
    MAX_INTENTOS_CODIGO, CodigoVinculacion, DestinoCaja, Impresora, Puente, TrabajoImpresion as T,
)
from menu.models import Categoria, Plato
from nucleo.pruebas import con_rol
from pedidos.firma import firmar_pedido
from pedidos.models import Llamado, Mesa, Pedido
from pedidos.novedades import agregar_item, cambiar_destino, quitar_item
from ventas.models import Caja, Cuenta
from ventas.operaciones import abrir_turno, anular_cuenta, calcular_totales, cerrar_cuenta, cerrar_turno
from ventas.tests import en_paralelo
from ventas.tiquetes import datos_tiquete

PROGRAMA = Path(settings.BASE_DIR).parent / "puente-impresion" / "puente_impresion.py"


def cargar_programa(archivo="puente_impresion.py"):
    especificacion = util.spec_from_file_location(archivo[:-3], PROGRAMA.with_name(archivo))
    modulo = util.module_from_spec(especificacion)
    # Sin dejar un __pycache__ en la carpeta que se le entrega al restaurante.
    with mock.patch.object(sys, "dont_write_bytecode", True):
        especificacion.loader.exec_module(modulo)
    return modulo


class Preparado:
    """Un restaurante pequeño: cocina, bar, caja, dos mesas."""

    def preparar(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = con_rol(User.objects.create_user("jefa", password="x"), "admin")
        self.mesero = con_rol(User.objects.create_user("ana", password="x", first_name="Ana"), "mesero")
        self.cajero = con_rol(User.objects.create_user("caj", password="x"), "cajero")
        self.cocinero = con_rol(User.objects.create_user("coc", password="x"), "cocina")
        self.cocina = Estacion.objects.create(nombre="Cocina", por_defecto=True)
        self.bar = Estacion.objects.create(nombre="Bar")
        platos = Categoria.objects.create(nombre="Platos", estacion=self.cocina)
        bebidas = Categoria.objects.create(nombre="Bebidas", estacion=self.bar)
        self.arroz = Plato.objects.create(categoria=platos, nombre="Ñame con ají", precio=10000)
        self.pollo = Plato.objects.create(categoria=platos, nombre="Pollo", precio=20000)
        self.jugo = Plato.objects.create(categoria=bebidas, nombre="Jugo", precio=5000)
        self.m1 = Mesa.objects.create(codigo="M1", nombre="Mesa 1")
        self.m2 = Mesa.objects.create(codigo="M2", nombre="Mesa 2")
        self.efectivo = Caja.objects.create(nombre="Efectivo", tipo=Caja.EFECTIVO)
        self._n = 0

    def api(self, usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    def conectar_puente(self, nombre="PC Caja"):
        puente = Puente(nombre=nombre, visto_en=timezone.now())
        token = puente.renovar_token()
        puente.save()
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Puente {token}")
        cliente.puente = puente
        return cliente

    def con_impresoras(self):
        self.pc = self.conectar_puente()
        self.imp_cocina = Impresora.objects.create(
            nombre="Cocina", direccion="192.168.1.50", puente=self.pc.puente)
        self.imp_caja = Impresora.objects.create(
            nombre="Caja", conexion=Impresora.SISTEMA, cola="POS-58", ancho=58, puente=self.pc.puente)
        Estacion.objects.filter(pk=self.cocina.pk).update(impresora=self.imp_cocina)
        self.cocina.refresh_from_db()
        DestinoCaja.actual()
        DestinoCaja.objects.update(impresora=self.imp_caja)

    def solo_papel(self):
        Estacion.objects.filter(pk=self.cocina.pk).update(usa_pantalla=False)

    def pedir(self, mesa=None, items=None, domicilio=False, **cuerpo):
        self._n += 1
        texto = firmar_pedido(
            # Dos QR idénticos en el mismo segundo son el mismo QR: el nombre cambia.
            mesa.codigo if mesa else "", f"Luis {self._n}",
            [{"plato_id": p.id, "cantidad": n, "observacion": o}
             for p, n, o in (items or [(self.arroz, 2, f"sin sal {self._n}")])],
            es_domicilio=domicilio,
        )
        r = self.api(self.mesero).post(
            "/api/pedidos/confirmar/", {"texto": texto, **cuerpo}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return Pedido.objects.get(pk=r.json()["pedido_id"])

    def tomar(self, pc=None):
        r = (pc or self.pc).post("/api/puente/tomar/")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def responder(self, trabajo, ok=True, error="", pc=None):
        numero = trabajo["id"] if isinstance(trabajo, dict) else trabajo.id
        return (pc or self.pc).post(
            f"/api/puente/trabajos/{numero}/resultado/", {"ok": ok, "error": error}, format="json")

    def imprimir_todo(self):
        salieron = []
        while tanda := self.tomar():
            for t in tanda:
                self.assertEqual(self.responder(t).status_code, 200)
            salieron += tanda
        return salieron

    def en_tablero(self):
        r = self.api(self.cocinero).get("/api/comandas/", {"activas": 1})
        return [c["pedido"] for c in r.json()["results"]]


def leer(trabajo):
    """El texto de un papel de tiquetes, sin las órdenes para la impresora."""
    datos = base64.b64decode(trabajo["datos"])
    limpio, i = bytearray(), 0
    while i < len(datos):
        if datos[i] == 0x1B:
            i += 2 if datos[i + 1:i + 2] == b"@" else 3
        elif datos[i] == 0x1D:
            i += 4 if datos[i + 1:i + 2] == b"V" else 3
        elif datos[i] == 0x1C:
            i += 2
        else:
            limpio.append(datos[i])
            i += 1
    return limpio.decode("cp850")


def texto_de(bloques):
    return a_texto(bloques, 48).decode()


class Base(Preparado, TransactionTestCase):
    def setUp(self):
        self.preparar()


# ==========================================================================
# Cómo se escribe un papel
# ==========================================================================

class DocumentoTests(SimpleTestCase):
    def test_el_espanol_sale_con_la_tabla_de_letras_que_se_escoge(self):
        frase = "áéíóú ÁÉÍÓÚ üÜ ñÑ ¿? ¡! 2×"
        datos = a_escpos(Documento().texto(frase).bloques, 48)
        self.assertTrue(datos.startswith(b"\x1b@\x1c.\x1bt\x02"), "PC850, y sin modo chino")
        self.assertIn(frase.encode("cp850"), datos)
        self.assertTrue(datos.endswith(b"\x1dVB\x00"), "termina cortando")

    def test_ningun_renglon_se_pasa_del_papel(self):
        doc = Documento()
        doc.texto("Una frase larga que no cabe en un solo renglón de ninguna de las dos " * 2)
        doc.texto("Supercalifragilisticoespialidosamentelargo" * 2, tam="grande", negrita=True)
        doc.fila("12 x Bandeja paisa con todos sus acompañamientos", "$ 1.250.000")
        doc.fila("TOTAL", "$ 1.250.000", tam="grande")
        doc.texto("sin cebolla y con el arroz aparte por favor", prefijo=" >> ", tam="alto")
        for columnas in (32, 48):
            for linea in a_texto(doc.bloques, columnas).decode().splitlines():
                self.assertLessEqual(len(linea), columnas, linea)
            for linea, _, _, tam in lineas_de(doc.bloques, columnas):
                self.assertLessEqual(len(linea) * (2 if tam == "grande" else 1), columnas, linea)
        self.assertIn("TOTAL" + " " * 16 + "$ 1.250.000", a_texto(doc.bloques, 32).decode())

    def test_el_valor_queda_pegado_a_la_derecha(self):
        self.assertEqual(
            a_texto(Documento().fila("Jugo", "$ 5.000").bloques, 32).decode(), "Jugo" + " " * 21 + "$ 5.000\n")

    def test_negrita_doble_tamano_y_centrado(self):
        datos = a_escpos(Documento().texto("Mesa 1", centro=True, negrita=True, tam="grande").bloques, 32)
        self.assertIn(b"\x1ba\x01\x1bE\x01\x1d!\x11Mesa 1\n", datos)

    def test_el_cliente_no_puede_mandarle_ordenes_a_la_impresora(self):
        # ESC p abre el cajón de la plata.
        self.assertEqual(limpiar("sin sal\x1bp\x00\x19\xfa\x1d"), "sin salp·".replace("·", "ú"))
        datos = a_escpos(Documento().texto("nota\x1bp0\x10\x04").bloques, 48)
        self.assertNotIn(b"\x1bp", datos)
        self.assertNotIn(b"\x10", datos)

    def test_lo_que_la_impresora_no_tiene_se_cambia_o_se_omite(self):
        self.assertEqual(limpiar("Mesa 1 → Mesa 2 — “ya” 🔥…"), 'Mesa 1 > Mesa 2 - "ya" ...')
        self.assertEqual(limpiar("Paweł Nguyễn"), "Pawe Nguyen")

    def test_copias(self):
        bloques = Documento().texto("Hola").bloques
        self.assertEqual(a_escpos(bloques, 48, copias=3).count(b"Hola"), 3)
        self.assertEqual(a_texto(bloques, 80, copias=2), b"Hola\n\fHola\n")


# ==========================================================================
# Los papeles que salen solos
# ==========================================================================

class PapelesDeCocina(Base):
    def setUp(self):
        super().setUp()
        self.con_impresoras()

    def test_la_comanda_lleva_solo_lo_de_su_estacion_y_sin_precios(self):
        self.pedir(self.m1, [(self.arroz, 2, "sin maní"), (self.jugo, 1, "")])
        trabajos = self.tomar()
        self.assertEqual(len(trabajos), 1, "el bar no tiene impresora")
        papel = leer(trabajos[0])
        for esperado in ("COCINA", "Mesa 1", "Mesero: Ana", "Cliente: Luis", "2 x Ñame con ají", ">> SIN MANÍ"):
            self.assertIn(esperado, papel)
        self.assertNotIn("Jugo", papel)
        self.assertNotIn("$", papel)
        self.assertNotIn("10.000", papel)
        self.assertNotIn("COPIA", papel)
        self.assertEqual(trabajos[0]["impresora"]["direccion"], "192.168.1.50")

    def test_una_comanda_sale_una_sola_vez(self):
        from estaciones.ruteo import rutear_pedido
        from impresion.lanzar import auto_comanda

        pedido = self.pedir(self.m1)
        rutear_pedido(pedido)
        auto_comanda(pedido.comandas.get().id)
        self.assertEqual(T.objects.filter(papel=T.COMANDA).count(), 1)
        en_paralelo(4, lambda i: auto_comanda(pedido.comandas.get().id))
        self.assertEqual(T.objects.filter(papel=T.COMANDA).count(), 1)

    def test_agregar_quitar_y_mover_avisan_en_papel(self):
        pedido = self.pedir(self.m1, [(self.arroz, 2, "")])
        self.imprimir_todo()
        agregar_item(pedido, self.mesero, self.pollo.id, 1, "bien asado")
        agregado = leer(self.imprimir_todo()[0])
        self.assertIn("AGREGAR", agregado)
        self.assertIn("1× Pollo", agregado)
        self.assertIn(">> BIEN ASADO", agregado)
        self.assertNotIn("Ñame", agregado, "solo el cambio, no todo otra vez")

        quitar_item(pedido, self.mesero, pedido.detalles.get(plato=self.arroz).id)
        quitado = self.imprimir_todo()
        self.assertIn("ANULADO", leer(quitado[0]))
        self.assertIn("2× Ñame con ají", leer(quitado[0]))
        self.assertEqual(T.objects.get(pk=quitado[0]["id"]).papel, T.ANULADO)

        cambiar_destino(pedido, self.mesero, mesa_codigo="M2")
        movido = leer(self.imprimir_todo()[0])
        self.assertIn("Mesa 1 > Mesa 2", movido)

    def test_un_plato_que_estrena_estacion_no_sale_dos_veces(self):
        pedido = self.pedir(self.m1, [(self.jugo, 1, "")])
        self.assertEqual(self.tomar(), [])
        agregar_item(pedido, self.mesero, self.arroz.id)
        trabajos = self.imprimir_todo()
        self.assertEqual([T.objects.get(pk=t["id"]).papel for t in trabajos], [T.COMANDA])

    def test_un_cambio_del_bar_no_le_sale_a_la_cocina(self):
        pedido = self.pedir(self.m1, [(self.arroz, 1, ""), (self.jugo, 1, "")])
        self.imprimir_todo()
        agregar_item(pedido, self.mesero, self.jugo.id)
        self.assertEqual(self.tomar(), [])

    def test_anular_la_cuenta_avisa_a_la_cocina_que_ya_tiene_el_papel(self):
        impreso = self.pedir(self.m1)
        self.imprimir_todo()
        anular_cuenta(impreso.cuenta, self.admin, "se fueron")
        papel = leer(self.imprimir_todo()[0])
        self.assertIn("ANULADO", papel)
        self.assertIn("NO PREPARAR", papel)

        # Si no alcanzó a salir, no sale ni la comanda ni el anulado.
        anular_cuenta(self.pedir(self.m2).cuenta, self.admin, "se fueron")
        self.assertEqual(self.tomar(), [])

    def test_sin_impresora_todo_sigue_igual(self):
        Impresora.objects.all().delete()
        pedido = self.pedir(self.m1)
        self.assertFalse(T.objects.exists())
        self.assertEqual(self.en_tablero(), [pedido.id])

    def test_un_error_imprimiendo_no_tumba_el_pedido_ni_el_cobro_ni_el_cierre(self):
        turno = abrir_turno(self.cajero)
        with mock.patch("impresion.lanzar.encolar", side_effect=RuntimeError("se dañó")), \
                self.assertLogs("impresion.cola", "ERROR"):
            pedido = self.pedir(self.m1)
            cerrar_cuenta(pedido.cuenta, self.cajero, self.efectivo.id)
            cerrar_turno(turno, efectivo_contado=calcular_totales(Cuenta.objects.get())["total"])
        pedido.cuenta.refresh_from_db()
        turno.refresh_from_db()
        self.assertEqual((pedido.comandas.count(), pedido.cuenta.estado, turno.estado), (1, "cerrada", "cerrado"))
        self.assertFalse(T.objects.exists())


class PapelesDeCaja(Base):
    def setUp(self):
        super().setUp()
        self.con_impresoras()
        Estacion.objects.update(impresora=None)  # aquí solo interesa la caja

    def ultimo(self, papel):
        return T.objects.filter(papel=papel).latest("id")

    def test_el_recibo_dice_lo_mismo_que_el_tiquete(self):
        pedido = self.pedir(self.m1, [(self.arroz, 2, ""), (self.jugo, 1, "")])
        cerrar_cuenta(pedido.cuenta, self.cajero, self.efectivo.id, recibido_efectivo=50000)
        cuenta = Cuenta.objects.get()
        datos = datos_tiquete(cuenta)
        trabajos = self.imprimir_todo()
        self.assertEqual(len(trabajos), 1)
        papel = leer(trabajos[0])
        self.assertIn(datos["numero"], papel)
        for valor in (datos["subtotal"], datos["total"], datos["vuelto_efectivo"]):
            self.assertIn(f"$ {valor:,}".replace(",", "."), papel)
        self.assertTrue(all(len(x) <= 32 for x in papel.splitlines()), "papel de 58 mm")

        # Guardar otra vez la cuenta no la vuelve a imprimir.
        cuenta.save()
        self.assertEqual(self.tomar(), [])

    def test_los_interruptores_apagan_lo_automatico(self):
        DestinoCaja.objects.update(recibo=False)
        pedido = self.pedir(self.m1)
        cerrar_cuenta(pedido.cuenta, self.cajero, self.efectivo.id)
        self.assertFalse(T.objects.exists())

    def test_pedir_la_cuenta_la_imprime_en_caja_una_sola_vez(self):
        pedido = self.pedir(self.m1)
        for _ in range(2):
            Llamado.objects.create(mesa=self.m1, motivo=Llamado.CUENTA)
        Llamado.objects.create(mesa=self.m1, motivo=Llamado.ATENCION)
        trabajo = T.objects.get()
        self.assertEqual((trabajo.papel, trabajo.objeto_id), (T.CUENTA, pedido.cuenta_id))
        self.assertIn("todavía no es el recibo", texto_de(trabajo.contenido))

    def test_el_domicilio_lleva_a_quien_a_donde_y_cuanto(self):
        pedido = self.pedir(
            domicilio=True, telefono="320 276 6485", direccion="Calle 5 # 20-31", costo_envio=4000)
        papel = texto_de(self.ultimo(T.DOMICILIO).contenido)
        for esperado in ("DOMICILIO", "Luis", "3202766485", "Calle 5 # 20-31", "$ 4.000"):
            self.assertIn(esperado, papel)
        self.assertNotIn("PAGO", papel)
        # Si se paga antes de que salga el papel, que no le cobren otra vez.
        cerrar_cuenta(pedido.cuenta, self.cajero, self.efectivo.id)
        self.assertIn("YA ESTÁ PAGO (Efectivo)", texto_de(self.ultimo(T.DOMICILIO).contenido))

    def test_lo_impreso_no_deja_datos_del_cliente_en_la_cola(self):
        self.pedir(domicilio=True, telefono="3202766485", direccion="Calle 5")
        self.imprimir_todo()
        self.assertEqual(self.ultimo(T.DOMICILIO).contenido, [])

    def test_el_cierre_dice_la_diferencia_de_verdad(self):
        turno = abrir_turno(self.cajero, {self.efectivo.id: 100000})
        cerrar_turno(turno, efectivo_contado=95000, base_dejada=20000, motivo_diferencia="faltó vuelto")
        papel = texto_de(self.ultimo(T.CIERRE_TURNO).contenido)
        self.assertRegex(papel, r"FALTÓ +\$ 5\.000")
        self.assertRegex(papel, r"Se retiró +\$ 75\.000")
        self.assertRegex(papel, r"Efectivo contado +\$ 95\.000")

    def test_el_cierre_que_cuadra_y_sin_tocar_el_cajon(self):
        turno = abrir_turno(self.cajero, {self.efectivo.id: 100000})
        cerrar_turno(turno, efectivo_contado=100000, base_dejada=0)
        self.assertIn("El efectivo cuadró", texto_de(self.ultimo(T.CIERRE_TURNO).contenido))
        turno = abrir_turno(self.cajero, {self.efectivo.id: 50000})
        cerrar_turno(turno, efectivo_contado=60000)
        self.assertRegex(texto_de(self.ultimo(T.CIERRE_TURNO).contenido), r"SOBRÓ +\$ 10\.000")


class ImprimirAMano(Base):
    def setUp(self):
        super().setUp()
        self.con_impresoras()
        DestinoCaja.objects.update(cuenta=False, recibo=False, domicilio=False, cierre_turno=False)

    def imprimir(self, usuario, papel, numero, **mas):
        return self.api(usuario).post(
            "/api/impresion/imprimir/", {"papel": papel, "id": numero, **mas}, format="json")

    def test_la_segunda_vez_sale_marcada_copia(self):
        pedido = self.pedir(self.m1)
        comanda = pedido.comandas.get()
        # Todavía en la fila: tocar el botón no saca un segundo papel.
        r = self.imprimir(self.mesero, "comanda", comanda.id)
        self.assertEqual((r.status_code, r.json()["copia"]), (201, False))
        self.assertEqual(T.objects.count(), 1)
        self.imprimir_todo()
        r = self.imprimir(self.cocinero, "comanda", comanda.id)
        self.assertTrue(r.json()["copia"])
        self.assertIn("COPIA", leer(self.imprimir_todo()[0]))

    def test_cada_papel_con_su_id(self):
        pedido = self.pedir(self.m1)
        self.assertEqual(self.imprimir(self.mesero, "cuenta", pedido.cuenta_id).status_code, 201)
        self.assertEqual(self.imprimir(self.cajero, "recibo", pedido.cuenta_id).status_code, 400)
        cerrar_cuenta(pedido.cuenta, self.cajero, self.efectivo.id)
        self.assertEqual(self.imprimir(self.cajero, "recibo", pedido.cuenta_id).status_code, 201)
        self.assertEqual(self.imprimir(self.cajero, "cuenta", pedido.cuenta_id).status_code, 400)
        self.assertEqual(self.imprimir(self.cajero, "domicilio", pedido.id).status_code, 400)
        a_casa = self.pedir(domicilio=True)
        self.assertEqual(self.imprimir(self.mesero, "domicilio", a_casa.id).status_code, 201)
        turno = abrir_turno(self.cajero)
        self.assertEqual(self.imprimir(self.cajero, "cierre_turno", turno.id).status_code, 400)
        cerrar_turno(turno, efectivo_contado=0)
        self.assertEqual(self.imprimir(self.cajero, "cierre_turno", turno.id).status_code, 201)
        self.assertEqual(self.imprimir(self.cajero, "recibo", 999999).status_code, 404)
        self.assertEqual(self.imprimir(self.cajero, "recibo", "x").status_code, 404)
        self.assertEqual(self.imprimir(self.cajero, "novela", 1).status_code, 400)

    def test_cada_papel_con_su_permiso(self):
        pedido = self.pedir(self.m1)
        self.assertEqual(self.imprimir(self.cocinero, "cuenta", pedido.cuenta_id).status_code, 403)
        self.assertEqual(self.imprimir(self.cocinero, "recibo", pedido.cuenta_id).status_code, 403)
        self.assertEqual(self.imprimir(self.cocinero, "cierre_turno", 1).status_code, 403)
        self.assertEqual(APIClient().post("/api/impresion/imprimir/", {}).status_code, 401)

    def test_la_cuenta_acepta_la_propina_de_la_pantalla(self):
        pedido = self.pedir(self.m1, [(self.pollo, 1, "")])
        with mock.patch("ventas.operaciones._porcentaje", lambda c: 10 if c == "propina-porcentaje" else 0):
            casos = [({}, 2000, 22000), ({"propina": 0}, None, 20000), ({"propina": 3500}, 3500, 23500)]
            for extra, propina, total in casos:
                with self.subTest(extra):
                    self.assertEqual(self.imprimir(self.cajero, "cuenta", pedido.cuenta_id, **extra).status_code, 201)
                    papel = texto_de(T.objects.get(papel=T.CUENTA).contenido)
                    self.assertRegex(papel, rf"TOTAL +\$ {total:,}".replace(",", r"\."))
                    if propina is None:
                        self.assertNotIn("Propina", papel)
                    else:
                        self.assertRegex(papel, rf"Propina voluntaria +\$ {propina:,}".replace(",", r"\."))
            for mala in (-1, "abc", 1.5, True, [1]):
                r = self.imprimir(self.cajero, "cuenta", pedido.cuenta_id, propina=mala)
                self.assertEqual(r.status_code, 400, mala)

    def test_sin_impresora_o_apagada_responde_409_con_su_codigo(self):
        pedido = self.pedir(self.m1)
        Impresora.objects.update(activa=False)
        for papel, numero in (("cuenta", pedido.cuenta_id), ("comanda", pedido.comandas.get().id)):
            r = self.imprimir(self.mesero, papel, numero)
            self.assertEqual((r.status_code, r.json()["codigo"]), (409, "sin_impresora"))
            self.assertIn("apagada", r.json()["detalle"])
        Impresora.objects.all().delete()
        for papel, numero in (("cuenta", pedido.cuenta_id), ("comanda", pedido.comandas.get().id)):
            r = self.imprimir(self.mesero, papel, numero)
            self.assertEqual((r.status_code, r.json()["codigo"]), (409, "sin_impresora"))
            self.assertIn("no tiene impresora", r.json()["detalle"])


# ==========================================================================
# La cola
# ==========================================================================

class ColaTests(Base):
    def setUp(self):
        super().setUp()
        self.con_impresoras()

    def envejecer(self, **cuanto):
        T.objects.update(en_cola_desde=timezone.now() - timedelta(**cuanto))

    def test_falla_tres_veces_y_queda_fallido(self):
        self.pedir(self.m1)
        for intento in range(1, 4):
            T.objects.update(no_antes_de=None)
            trabajo = self.tomar()[0]
            self.responder(trabajo, ok=False, error="No responde en 192.168.1.50")
            fila = T.objects.get()
            self.assertEqual(fila.intentos, intento)
            self.assertEqual(fila.estado, T.FALLIDO if intento == 3 else T.PENDIENTE)
            self.assertEqual(self.tomar(), [], "espera antes de volver a intentar")
        lista = self.api(self.admin).get("/api/impresion/trabajos/?estado=fallido").json()
        self.assertEqual([t["id"] for t in lista], [fila.id])
        self.assertIn("No responde", lista[0]["error"])
        estado = self.api(self.admin).get(f"/api/impresoras/{self.imp_cocina.id}/").json()
        self.assertEqual(estado["estado"], "sin_conexion")

    def test_reintentar_en_otra_impresora_se_ajusta_a_su_papel(self):
        self.pedir(self.m1)
        T.objects.update(estado=T.FALLIDO, intentos=3)
        fila = T.objects.get()
        r = self.api(self.admin).post(
            f"/api/impresion/trabajos/{fila.id}/reintentar/", {"impresora": self.imp_caja.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        trabajo = self.tomar()[0]
        self.assertEqual((trabajo["impresora"]["cola"], trabajo["tanda"]), ("POS-58", 1))
        self.assertTrue(all(len(x) <= 32 for x in leer(trabajo).splitlines()))
        self.assertEqual(self.api(self.admin).post(
            f"/api/impresion/trabajos/{fila.id}/reintentar/").status_code, 409)

    def test_descartar(self):
        self.pedir(self.m1)
        fila = T.objects.get()
        ruta = f"/api/impresion/trabajos/{fila.id}/descartar/"
        self.assertEqual(self.api(self.admin).post(ruta).json()["estado"], "descartado")
        self.assertEqual(self.tomar(), [])
        self.assertEqual(self.api(self.admin).post(ruta).status_code, 409)

    def test_si_el_puente_se_cae_a_mitad_el_papel_vuelve_a_la_cola(self):
        self.pedir(self.m1)
        primero = self.tomar()[0]
        self.assertEqual(self.tomar(), [], "lo tiene el puente")
        T.objects.update(tomado_en=timezone.now() - cola.SIN_RESPUESTA - timedelta(seconds=1))
        otra_vez = self.tomar()[0]
        self.assertEqual((otra_vez["id"], otra_vez["tanda"]), (primero["id"], primero["tanda"]))
        self.assertEqual(T.objects.get().intentos, 2)
        T.objects.update(intentos=3, tomado_en=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.tomar(), [])
        self.assertEqual(T.objects.get().estado, T.FALLIDO)
        # El «sí salió» que llega tarde manda sobre lo que se supuso.
        self.responder(primero)
        self.assertEqual(T.objects.get().estado, T.IMPRESO)

    def test_lo_viejo_no_sale_solo_al_volver_la_conexion(self):
        self.pedir(self.m1)
        self.envejecer(minutes=14)
        self.assertEqual(len(self.tomar()), 1)
        T.objects.update(estado=T.PENDIENTE)
        self.envejecer(minutes=16)
        self.assertEqual(self.tomar(), [])
        self.assertEqual(T.objects.get().estado, T.FALLIDO)
        # A mano sí, y cuenta desde ahora.
        self.api(self.admin).post(f"/api/impresion/trabajos/{T.objects.get().id}/reintentar/")
        self.assertEqual(len(self.tomar()), 1)

    def test_los_papeles_de_una_impresora_van_en_orden(self):
        pedido = self.pedir(self.m1)
        agregar_item(pedido, self.mesero, self.pollo.id)
        tanda = self.tomar()
        self.assertEqual([T.objects.get(pk=t["id"]).papel for t in tanda], [T.COMANDA, T.CAMBIO])
        # La comanda falla: el cambio no se le adelanta.
        self.responder(tanda[0], ok=False, error="sin papel")
        T.objects.filter(pk=tanda[1]["id"]).update(estado=T.PENDIENTE)
        self.assertEqual(self.tomar(), [])

    def test_dos_programas_a_la_vez_no_reparten_el_mismo_papel_dos_veces(self):
        for mesa in (self.m1, self.m2):
            self.pedir(mesa)
        entregas = en_paralelo(4, lambda i: cola.tomar(self.pc.puente))
        numeros = [t["id"] for entrega in entregas for t in entrega]
        self.assertEqual(sorted(numeros), sorted(set(numeros)))
        self.assertEqual(len(numeros), 2)

    def test_un_puente_solo_ve_lo_de_sus_impresoras(self):
        otro = self.conectar_puente("PC Bodega")
        self.pedir(self.m1)
        self.assertEqual(self.tomar(otro), [])
        trabajo = self.tomar()[0]
        self.assertEqual(self.responder(trabajo, pc=otro).status_code, 404)
        self.assertEqual(T.objects.get().estado, T.TOMADO)


# ==========================================================================
# Estaciones solo con papel
# ==========================================================================

class SoloPapel(Base):
    def setUp(self):
        super().setUp()
        self.con_impresoras()
        self.solo_papel()

    def entregar(self, pedido):
        return self.api(self.mesero).post(f"/api/pedidos/{pedido.id}/entregar/").status_code

    def test_en_papel_no_sale_en_pantalla_y_se_puede_entregar(self):
        pedido = self.pedir(self.m1)
        self.assertEqual(self.en_tablero(), [], "va saliendo")
        self.imprimir_todo()
        self.assertEqual(self.en_tablero(), [])
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.EN_PREPARACION)
        self.assertEqual(self.entregar(pedido), 200)

    def test_la_estacion_con_papel_no_frena_que_el_pedido_quede_listo(self):
        for papel_primero in (True, False):
            with self.subTest(papel_primero=papel_primero):
                pedido = self.pedir(self.m1, [(self.arroz, 1, ""), (self.jugo, 1, "")])
                bar = pedido.comandas.get(estacion=self.bar)
                if papel_primero:
                    self.imprimir_todo()
                self.api(self.cocinero).post(f"/api/comandas/{bar.id}/lista/")
                pedido.refresh_from_db()
                if not papel_primero:
                    self.assertEqual(pedido.estado, Pedido.EN_PREPARACION, "la cocina aún no lo tiene")
                    self.imprimir_todo()
                    pedido.refresh_from_db()
                self.assertEqual(pedido.estado, Pedido.LISTO)

    def test_vuelve_a_la_pantalla_apenas_falla(self):
        pedido = self.pedir(self.m1)
        self.responder(self.tomar()[0], ok=False, error="sin papel")
        self.assertEqual(self.en_tablero(), [pedido.id])

    def test_vuelve_a_la_pantalla_si_no_hay_puente(self):
        pedido = self.pedir(self.m1)
        Puente.objects.update(visto_en=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.en_tablero(), [pedido.id])
        Impresora.objects.update(puente=None)
        self.assertEqual(self.en_tablero(), [pedido.id])

    def test_vuelve_si_se_demora_o_si_la_impresora_se_apaga(self):
        pedido = self.pedir(self.m1)
        T.objects.update(en_cola_desde=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.en_tablero(), [pedido.id])
        T.objects.update(en_cola_desde=timezone.now())
        self.assertEqual(self.en_tablero(), [])
        Impresora.objects.update(activa=False)
        self.assertEqual(self.en_tablero(), [pedido.id])

    def test_lo_que_ya_empezaron_en_pantalla_no_sale_despues_en_papel(self):
        pedido = self.pedir(self.m1)
        Puente.objects.update(visto_en=timezone.now() - timedelta(minutes=2))
        comanda = pedido.comandas.get()
        r = self.api(self.cocinero).post(f"/api/comandas/{comanda.id}/en-preparacion/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.tomar(), [])
        self.assertEqual(T.objects.get().estado, T.DESCARTADO)
        self.assertEqual(self.en_tablero(), [pedido.id], "sigue en pantalla hasta terminarla")
        self.assertEqual(self.api(self.cocinero).post(f"/api/comandas/{comanda.id}/lista/").status_code, 200)

    def test_un_cambio_que_no_salio_la_trae_de_vuelta_hasta_que_lo_vean(self):
        pedido = self.pedir(self.m1)
        self.imprimir_todo()
        agregar_item(pedido, self.mesero, self.pollo.id)
        self.assertEqual(self.en_tablero(), [])
        T.objects.filter(papel=T.CAMBIO).update(estado=T.FALLIDO)
        self.assertEqual(self.en_tablero(), [pedido.id])
        comanda = pedido.comandas.get()
        self.assertEqual(self.api(self.cocinero).post(f"/api/comandas/{comanda.id}/visto/").status_code, 200)
        self.assertEqual(self.en_tablero(), [])

    def test_con_pantalla_y_papel_manda_la_pantalla(self):
        Estacion.objects.update(usa_pantalla=True)
        pedido = self.pedir(self.m1)
        self.imprimir_todo()
        self.assertEqual(self.en_tablero(), [pedido.id])
        self.assertEqual(pedido.comandas.get().estado, Comanda.PENDIENTE)


# ==========================================================================
# Ajustes
# ==========================================================================

class AjustesTests(Base):
    def setUp(self):
        super().setUp()
        self.jefa = self.api(self.admin)

    def test_agregar_una_impresora_de_cada_clase(self):
        pc = self.conectar_puente()
        r = self.jefa.post("/api/impresoras/", {"nombre": "Bar", "direccion": "192.168.1.60"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json(), {
            "id": r.json()["id"], "nombre": "Bar", "conexion": "red", "direccion": "192.168.1.60",
            "puerto": 9100, "cola": "", "ancho": 80, "lenguaje": "escpos", "copias": 1, "activa": True,
            "puente": pc.puente.id, "estado": "sin_probar", "ultimo_error": "",
        })
        r = self.jefa.post("/api/impresoras/", {
            "nombre": "Oficina", "conexion": "sistema", "cola": "HP LaserJet", "ancho": 0,
            "lenguaje": "escpos"}, format="json")
        self.assertEqual(r.json()["lenguaje"], "texto", "una de hoja no entiende ESC/POS")
        for mala in (
            {"nombre": "a"}, {"nombre": "a", "direccion": "http://x/y"}, {"nombre": "a", "conexion": "sistema"},
            {"nombre": "bar", "direccion": "1.1.1.1"}, {"nombre": "a", "direccion": "1.1.1.1", "copias": 9},
            {"nombre": "a", "direccion": "1.1.1.1", "puerto": 70000},
        ):
            self.assertEqual(self.jefa.post("/api/impresoras/", mala, format="json").status_code, 400, mala)

    def test_lugares(self):
        self.con_impresoras()
        r = self.jefa.get("/api/impresion/lugares/").json()
        self.assertEqual(r["caja"], {
            "impresora": self.imp_caja.id,
            "papeles": {"cuenta": True, "recibo": True, "domicilio": True, "cierre_turno": True}})
        self.assertIn({"id": self.bar.id, "nombre": "Bar", "impresora": None, "usa_pantalla": True}, r["estaciones"])

        r = self.jefa.patch("/api/impresion/lugares/caja/", {"papeles": {"recibo": False}}, format="json").json()
        self.assertEqual((r["impresora"], r["papeles"]["recibo"], r["papeles"]["cuenta"]),
                         (self.imp_caja.id, False, True))

        cocina = f"/api/impresion/lugares/estacion/{self.cocina.id}/"
        self.assertFalse(self.jefa.patch(cocina, {"usa_pantalla": False}, format="json").json()["usa_pantalla"])
        r = self.jefa.patch(cocina, {"impresora": None}, format="json").json()
        self.assertEqual((r["impresora"], r["usa_pantalla"]), (None, True), "sin papel vuelve a la pantalla")
        self.assertEqual(self.jefa.patch(cocina, {"usa_pantalla": False}, format="json").status_code, 400)
        self.assertEqual(self.jefa.patch(cocina, {"impresora": 999}, format="json").status_code, 400)

    def test_borrar_la_impresora_devuelve_la_pantalla_y_no_pierde_el_papel(self):
        self.con_impresoras()
        self.solo_papel()
        pedido = self.pedir(self.m1)
        self.assertEqual(self.jefa.delete(f"/api/impresoras/{self.imp_cocina.id}/").status_code, 204)
        self.cocina.refresh_from_db()
        self.assertTrue(self.cocina.usa_pantalla)
        self.assertEqual(self.en_tablero(), [pedido.id])
        fila = T.objects.get()
        self.assertEqual((fila.estado, fila.impresora), (T.FALLIDO, None))
        r = self.jefa.post(f"/api/impresion/trabajos/{fila.id}/reintentar/")
        self.assertEqual(r.status_code, 409)

    def test_las_estaciones_dicen_su_impresora_pero_no_la_cambian_alli(self):
        self.con_impresoras()
        ruta = f"/api/estaciones/{self.cocina.id}/"
        r = self.jefa.get(ruta).json()
        self.assertEqual((r["impresora"], r["usa_pantalla"]), (self.imp_cocina.id, True))
        r = self.jefa.patch(ruta, {"nombre": "Fogón", "usa_pantalla": False, "impresora": None}, format="json").json()
        self.assertEqual((r["nombre"], r["impresora"], r["usa_pantalla"]), ("Fogón", self.imp_cocina.id, True))

    def test_probar(self):
        self.con_impresoras()
        ruta = f"/api/impresoras/{self.imp_cocina.id}/probar/"
        self.assertEqual(self.jefa.post(ruta).status_code, 201)
        trabajo = self.tomar()[0]
        self.assertIn("á é í ó ú ü ñ Ñ", leer(trabajo))
        self.responder(trabajo)
        self.assertEqual(self.jefa.get("/api/impresoras/").json()[1]["estado"], "lista")

        self.jefa.post(ruta)
        self.responder(self.tomar()[0], ok=False, error="La impresora está sin papel.")
        r = self.jefa.get(f"/api/impresoras/{self.imp_cocina.id}/").json()
        self.assertEqual((r["estado"], r["ultimo_error"]), ("error", "La impresora está sin papel."))
        self.assertEqual(self.jefa.get("/api/impresion/trabajos/?estado=fallido").json(), [])

        Puente.objects.update(visto_en=timezone.now() - timedelta(minutes=5))
        r = self.jefa.post(ruta)
        self.assertEqual(r.status_code, 409)
        self.assertIn("sin conexión", r.json()["detalle"])
        self.assertEqual(self.tomar(), [], "no queda una prueba esperando")

    def test_solo_quien_administra_impresoras(self):
        for usuario in (self.mesero, self.cajero, self.cocinero):
            for ruta in ("impresoras", "impresion/lugares", "impresion/puentes", "impresion/trabajos",
                         "impresion/programa"):
                self.assertEqual(self.api(usuario).get(f"/api/{ruta}/").status_code, 403, ruta)

    def test_descargar_el_programa(self):
        r = self.jefa.get("/api/impresion/programa/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/zip"))
        self.assertIn("menuflow-impresion.zip", r["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            self.assertEqual({n.removeprefix("menuflow-impresion/") for n in z.namelist()}, {
                "puente_impresion.py", "LEAME.md", "instalar-windows.bat", "instalar-linux.sh", "servidor.txt"})
            self.assertEqual(z.read("menuflow-impresion/puente_impresion.py"), PROGRAMA.read_bytes())
            self.assertEqual(z.read("menuflow-impresion/servidor.txt"), b"http://testserver/\n")
            bat = z.read("menuflow-impresion/instalar-windows.bat")
            self.assertEqual(bat.count(b"\n"), bat.count(b"\r\n"))
            self.assertTrue(z.getinfo("menuflow-impresion/instalar-linux.sh").external_attr >> 16 & 0o100)
        with override_settings(PUENTE_IMPRESION_DIR="/no/existe"):
            r = self.jefa.get("/api/impresion/programa/")
            self.assertEqual(r.status_code, 404)
            self.assertIn("no está en este servidor", r.json()["detalle"])

    def test_el_de_windows_lleva_el_numero_y_la_direccion_en_el_nombre(self):
        ruta = "/api/impresion/programa/?sistema=windows&codigo=012345"
        with tempfile.TemporaryDirectory() as carpeta, override_settings(PUENTE_IMPRESION_DIR=carpeta):
            for archivo in PROGRAMA.parent.glob("*.*"):
                (Path(carpeta) / archivo.name).write_bytes(archivo.read_bytes())
            (Path(carpeta) / "MenuFlow-Impresion.exe").unlink(missing_ok=True)
            self.assertEqual(self.jefa.get(ruta)["Content-Type"], "application/zip", "sin el .exe, el de siempre")
            (Path(carpeta) / "MenuFlow-Impresion.exe").write_bytes(b"MZ")
            r = self.jefa.get(ruta, HTTP_HOST="testserver:8001")
            self.assertEqual(b"".join(r.streaming_content), b"MZ")
            self.assertIn('filename="MenuFlow-Impresion_012345_testserver~8001.exe"', r["Content-Disposition"])
            r = self.jefa.get("/api/impresion/programa/?sistema=windows&codigo=../x")
            self.assertIn('filename="MenuFlow-Impresion__testserver.exe"', r["Content-Disposition"])
            b"".join(r.streaming_content)
            # Lo que se escribe aquí es lo que el programa sabe leer.
            with mock.patch.dict(sys.modules, puente_impresion=cargar_programa()):
                leer = cargar_programa("puente_windows.py").leer_nombre
            for nombre, esperado in (
                ("MenuFlow-Impresion_012345_testserver~8001.exe", ("testserver:8001", "012345")),
                ("MenuFlow-Impresion_012345_mi-sitio.com (2).exe", ("mi-sitio.com", "012345")),
                ("MenuFlow-Impresion__mi-sitio.com.exe", ("mi-sitio.com", "")),
                ("MenuFlow-Impresion_012345_mi-sitio.com - copia.exe", ("mi-sitio.com", "012345")),
                ("programa.exe", ("", "")),
            ):
                self.assertEqual(leer(f"/Descargas/{nombre}"), esperado, nombre)
            self.assertEqual(self.api(self.mesero).get(ruta).status_code, 403)


# ==========================================================================
# Conectar el computador
# ==========================================================================

class VinculacionTests(Base):
    def codigo(self):
        r = self.api(self.admin).post("/api/impresion/puentes/codigo/")
        self.assertRegex(r.json()["codigo"], r"^\d{6}$")
        return r.json()["codigo"]

    def vincular(self, codigo, nombre="PC Caja"):
        return APIClient().post(
            "/api/puente/vincular/", {"codigo": codigo, "nombre": nombre, "sistema": "Windows 11"}, format="json")

    def otro(self, codigo):
        return f"{(int(codigo) + 1) % 10**6:06d}"

    def test_conectar_otra_vez_el_mismo_computador_no_lo_duplica(self):
        token = self.vincular(self.codigo()).json()["token"]
        antes = Puente.objects.get()
        self.assertIsNotNone(antes.vinculado_en)
        # Sigue abierto (está «conectado»), y hasta le cambiaron el nombre.
        r = APIClient().post("/api/puente/vincular/", {
            "codigo": self.codigo(), "nombre": "OTRO",
            "anterior": hashlib.sha256(token.encode()).hexdigest()}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        ahora = Puente.objects.get()
        self.assertEqual((ahora.pk, ahora.nombre), (antes.pk, "PC Caja"))
        self.assertGreater(ahora.vinculado_en, antes.vinculado_en)
        self.assertNotEqual(r.json()["token"], token)
        for malo in (token, "ñ" * 64, 5, {"a": 1}):
            self.assertEqual(APIClient().post("/api/puente/vincular/", {
                "codigo": self.codigo(), "nombre": f"PC {str(malo)[:9]}", "anterior": malo}, format="json").status_code, 201)
        self.assertEqual(Puente.objects.count(), 5)

    def test_el_numero_sirve_una_vez_y_el_token_no_se_guarda(self):
        codigo = self.codigo()
        r = self.vincular(f"{codigo[:3]} {codigo[3:]}")
        self.assertEqual(r.status_code, 201, r.content)
        token = r.json()["token"]
        puente = Puente.objects.get()
        self.assertNotIn(token, json.dumps(list(Puente.objects.values()), default=str))
        self.assertNotIn(codigo, str(CodigoVinculacion.objects.values()))
        self.assertTrue(puente.conectado)
        self.assertEqual(self.vincular(codigo).status_code, 400)

        pc = APIClient()
        pc.credentials(HTTP_AUTHORIZATION=f"Puente {token}")
        self.assertEqual(pc.post("/api/puente/tomar/").json(), [])
        # Ese token no abre nada más.
        self.assertEqual(pc.get("/api/pedidos/").status_code, 401)
        self.assertEqual(pc.get("/api/impresoras/").status_code, 401)

        self.assertEqual(self.api(self.admin).delete(f"/api/impresion/puentes/{puente.id}/").status_code, 204)
        self.assertEqual(pc.post("/api/puente/tomar/").status_code, 401)

    def test_sin_token_o_con_sesion_no_se_entra_como_puente(self):
        for ruta in ("latido", "tomar", "trabajos/1/resultado"):
            self.assertEqual(APIClient().post(f"/api/puente/{ruta}/").status_code, 401, ruta)
            self.assertEqual(self.api(self.admin).post(f"/api/puente/{ruta}/").status_code, 403, ruta)

    def test_vence_a_los_diez_minutos_y_uno_nuevo_mata_al_anterior(self):
        codigo = self.codigo()
        CodigoVinculacion.objects.update(vence_en=timezone.now())
        self.assertEqual(self.vincular(codigo).status_code, 400)
        viejo, nuevo = self.codigo(), self.codigo()
        if viejo != nuevo:
            self.assertEqual(self.vincular(viejo).status_code, 400)
        self.assertEqual(self.vincular(nuevo).status_code, 201)

    def test_se_bloquea_a_los_pocos_intentos(self):
        codigo = self.codigo()
        for _ in range(MAX_INTENTOS_CODIGO):
            self.assertEqual(self.vincular(self.otro(codigo)).status_code, 400)
        self.assertEqual(self.vincular(codigo).status_code, 400, "ni con el correcto")

    def test_dos_computadores_con_el_mismo_numero_entra_uno(self):
        codigo = self.codigo()
        salidas = en_paralelo(3, lambda i: self.vincular(codigo, f"PC {i}").status_code)
        self.assertEqual(sorted(salidas), [201, 400, 400])

    def test_reinstalar_conserva_las_impresoras(self):
        self.con_impresoras()
        antes = self.pc.puente
        Puente.objects.update(visto_en=timezone.now() - timedelta(hours=1))
        self.assertEqual(self.vincular(self.codigo()).status_code, 201)
        self.assertEqual(Puente.objects.get().id, antes.id)
        self.assertEqual(self.pc.post("/api/puente/tomar/").status_code, 401, "la clave vieja ya no sirve")

    def test_cambiar_de_computador_hereda_las_impresoras(self):
        self.con_impresoras()
        self.api(self.admin).delete(f"/api/impresion/puentes/{self.pc.puente.id}/")
        self.assertEqual(Impresora.objects.filter(puente=None).count(), 2)
        self.vincular(self.codigo(), "PC Nuevo")
        self.assertEqual(Impresora.objects.filter(puente__nombre="PC Nuevo").count(), 2)

    def test_el_latido_cuenta_lo_que_ve(self):
        pc = self.conectar_puente()
        Puente.objects.update(visto_en=None)
        r = pc.post("/api/puente/latido/", {"impresoras_vistas": [
            {"cola": "POS-80", "nombre": "POS-80", "conexion": "sistema"},
            {"direccion": "192.168.1.50", "puerto": 9100, "nombre": "x" * 500, "conexion": "red"},
            {"conexion": "red"}, "basura",
        ]}, format="json")
        self.assertEqual(r.status_code, 200)
        fila = self.api(self.admin).get("/api/impresion/puentes/").json()[0]
        self.assertTrue(fila["conectado"])
        self.assertEqual(fila["impresoras_vistas"], [
            {"cola": "POS-80", "nombre": "POS-80", "conexion": "sistema"},
            {"direccion": "192.168.1.50", "puerto": 9100, "nombre": "x" * 120, "conexion": "red"}])
        self.assertEqual(set(fila), {
            "id", "nombre", "sistema", "visto_en", "vinculado_en", "conectado", "impresoras_vistas"})


# ==========================================================================
# El programa del local
# ==========================================================================

class ImpresoraFalsa:
    """Escucha como una impresora de red y guarda lo que le mandan."""

    # Lo que contesta una impresora con papel y la tapa cerrada (DLE EOT 2 y 4).
    BIEN = b"\x12\x12"
    SIN_PAPEL = b"\x32\x72"

    def __init__(self, estado=BIEN):
        self.estado = estado
        self.papeles = []
        self.hay_papel = threading.Event()
        self.oido = socket.create_server(("127.0.0.1", 0))
        self.puerto = self.oido.getsockname()[1]
        threading.Thread(target=self._atender, daemon=True).start()

    def _atender(self):
        while True:
            try:
                conexion, _ = self.oido.accept()
            except OSError:
                return
            with conexion:
                recibido, contesto = b"", False
                while parte := conexion.recv(4096):
                    recibido += parte
                    if self.estado and not contesto and recibido.startswith(b"\x10\x04\x02\x10\x04\x04"):
                        conexion.sendall(self.estado)
                        contesto = True
            papel = recibido.removeprefix(b"\x10\x04\x02\x10\x04\x04")
            if papel:
                self.papeles.append(papel)
                self.hay_papel.set()

    def cerrar(self):
        self.oido.close()


class ProgramaTests(SimpleTestCase):
    """El programa por dentro, sin servidor ni impresoras de verdad."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.programa = cargar_programa()

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = Path(carpeta.name) / "puente"

    def falsa(self, **como):
        impresora = ImpresoraFalsa(**como)
        self.addCleanup(impresora.cerrar)
        return impresora, {
            "conexion": "red", "direccion": "127.0.0.1", "puerto": impresora.puerto,
            "lenguaje": "escpos", "ancho": 80, "nombre": "Falsa"}

    def test_solo_usa_la_biblioteca_estandar(self):
        import ast

        arbol = ast.parse(PROGRAMA.read_text("utf-8"))
        usados = {
            (n.names[0].name if isinstance(n, ast.Import) else n.module).split(".")[0]
            for n in ast.walk(arbol) if isinstance(n, (ast.Import, ast.ImportFrom))}
        # `certifi` solo si está: lo trae el de Windows. Sin él funciona igual.
        self.assertLessEqual(usados - {"certifi"}, set(sys.stdlib_module_names))
        with mock.patch.dict(sys.modules, certifi=None):
            self.assertEqual(self.programa.certificados().verify_mode, ssl.CERT_REQUIRED)

    def test_direcciones(self):
        d = self.programa.direcciones_posibles
        self.assertEqual(d("mirestaurante.com/ajustes/"), ["https://mirestaurante.com"])
        self.assertEqual(d("http://mirestaurante.com"), ["https://mirestaurante.com"], "la clave no viaja sin cifrar")
        self.assertEqual(d("https://menu.co:8443/x"), ["https://menu.co:8443"])
        self.assertEqual(d("192.168.1.5:8000"), ["http://192.168.1.5:8000", "https://192.168.1.5:8000"])
        self.assertEqual(d("http://localhost:8000"), ["http://localhost:8000"])
        for mala in ("", "ftp://x.com", "http://", "x.com:abc"):
            self.assertEqual(d(mala), [], mala)

    def test_la_clave_queda_solo_para_el_usuario(self):
        config = self.programa.Configuracion(self.carpeta)
        config.guardar(servidor="https://x.com", token="secreto")
        self.assertEqual((self.carpeta / "config.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.carpeta.stat().st_mode & 0o777, 0o700)
        config.anotar_impreso("7-0")
        self.assertTrue(self.programa.Configuracion(self.carpeta).ya_impreso("7-0"))

    def test_un_solo_programa_por_computador(self):
        self.carpeta.mkdir()
        primero = self.programa.tomar_candado(self.carpeta)
        self.addCleanup(primero.close)
        self.assertIsNone(self.programa.tomar_candado(self.carpeta))

    def test_imprime_en_red_tal_cual(self):
        for estado in (ImpresoraFalsa.BIEN, b"", b"\x00\x00"):  # la que no contesta también imprime
            impresora, destino = self.falsa(estado=estado)
            self.programa.imprimir(destino, b"\x1b@Hola\x1dVB\x00")
            self.assertTrue(impresora.hay_papel.wait(3))
            self.assertEqual(impresora.papeles, [b"\x1b@Hola\x1dVB\x00"])

    def test_sin_papel_o_apagada_se_dice(self):
        impresora, destino = self.falsa(estado=ImpresoraFalsa.SIN_PAPEL)
        with self.assertRaisesRegex(self.programa.ErrorImpresion, "sin papel"):
            self.programa.imprimir(destino, b"Hola")
        self.assertEqual(impresora.papeles, [])
        impresora.cerrar()
        with socket.create_server(("127.0.0.1", 0)) as libre:
            puerto = libre.getsockname()[1]
        with self.assertRaisesRegex(self.programa.ErrorImpresion, "^No responde"):
            self.programa.imprimir({**destino, "puerto": puerto}, b"Hola")

    def test_no_le_manda_datos_a_una_direccion_de_internet(self):
        with self.assertRaisesRegex(self.programa.ErrorImpresion, "red del local"):
            self.programa.imprimir(
                {"conexion": "red", "direccion": "8.8.8.8", "puerto": 9100, "lenguaje": "escpos"}, b"x")

    def test_texto_por_red(self):
        for ancho, final in ((0, b"\f"), (80, b"\r\n" * 5)):
            impresora, destino = self.falsa()
            self.programa.imprimir({**destino, "lenguaje": "texto", "ancho": ancho}, "Ñame\nají\n".encode())
            self.assertTrue(impresora.hay_papel.wait(3))
            self.assertTrue(impresora.papeles[0].startswith("Ñame\r\nají".encode("cp850")))
            self.assertTrue(impresora.papeles[0].endswith(final))

    def con_cups(self, fila_vacia_a_la=1, disabled=False):
        """Un CUPS de mentira: ninguna orden llega al sistema."""
        ordenes = []

        def correr(orden, datos=None, limite=20):
            ordenes.append((orden, datos))
            salida = b""
            if orden[:2] == ["lpstat", "-e"]:
                salida = b"POS-80\nPDF\n"
            elif orden[:2] == ["lpstat", "-p"]:
                salida = b"printer POS-80 disabled since" if disabled else b"printer POS-80 is idle"
            elif orden[0] == "lp":
                salida = b"request id is POS-80-12 (0 file(s))\n"
            elif orden[:2] == ["lpstat", "-o"]:
                vistas = sum(1 for o, _ in ordenes if o[:2] == ["lpstat", "-o"])
                salida = b"" if vistas >= fila_vacia_a_la else b"POS-80-12  ana  1024  hoy\n"
            return subprocess.CompletedProcess(orden, 0, salida, b"")

        return ordenes, mock.patch.multiple(self.programa, _correr=correr, WINDOWS=False)

    def test_por_cups(self):
        destino = {"conexion": "sistema", "cola": "POS-80", "lenguaje": "escpos"}
        ordenes, parche = self.con_cups()
        with parche:
            self.assertEqual([v["cola"] for v in self.programa.buscar_en_sistema()], ["POS-80"])
            self.programa.imprimir(destino, b"\x1b@Hola", "Comanda")
            self.assertIn((["lp", "-d", "POS-80", "-t", "Comanda", "-o", "raw"], b"\x1b@Hola"), ordenes)
            with self.assertRaisesRegex(self.programa.ErrorImpresion, "No existe"):
                self.programa.imprimir({**destino, "cola": "-oops"}, b"x")

    def test_por_cups_lo_que_no_sale_se_cancela(self):
        ordenes, parche = self.con_cups(fila_vacia_a_la=99)
        with parche, self.assertRaisesRegex(self.programa.ErrorImpresion, "No responde"):
            self.programa.imprimir_en_cups("POS-80", b"x", False, "t", espera=1)
        self.assertEqual(ordenes[-1][0], ["cancel", "POS-80-12"])
        _, parche = self.con_cups(disabled=True)
        with parche, self.assertRaisesRegex(self.programa.ErrorImpresion, "en pausa"):
            self.programa.imprimir_en_cups("POS-80", b"x", False, "t")

    def test_la_busqueda_en_red_no_sale_de_los_vecinos(self):
        import ipaddress

        tocadas = []

        def contesta(direccion):
            tocadas.append(direccion)
            return direccion if direccion == "192.168.7.50" else None

        with mock.patch.multiple(
            self.programa, _contesta=contesta,
            _mis_direcciones=lambda: [ipaddress.ip_address("192.168.7.10")],
        ):
            self.assertEqual([v["direccion"] for v in self.programa.buscar_en_red()], ["192.168.7.50"])
        self.assertEqual(len(tocadas), 253)
        self.assertTrue(all(d.startswith("192.168.7.") for d in tocadas))

    def test_la_red_principal_va_primero(self):
        """Un computador con máquinas virtuales tiene varias redes: la que importa es la de salida."""
        enchufe = mock.MagicMock()
        enchufe.return_value.__enter__.return_value.getsockname.return_value = ("192.168.1.12", 5)
        otras = ("pc", [], ["127.0.0.1", "172.17.0.1", "172.18.0.1", "192.168.1.12"])
        with mock.patch.object(self.programa.socket, "socket", enchufe), \
                mock.patch.object(self.programa.socket, "gethostbyname_ex", return_value=otras):
            self.assertEqual([str(d) for d in self.programa._mis_direcciones()],
                             ["192.168.1.12", "172.17.0.1", "172.18.0.1"])

    def test_lo_ya_impreso_no_se_repite_aunque_lo_vuelvan_a_entregar(self):
        impresora, destino = self.falsa()
        config = self.programa.Configuracion(self.carpeta)
        config.guardar(servidor="http://localhost:1", token="x")
        puente = self.programa.Puente(config, buscar=False)
        avisos = []
        puente._avisar = lambda numero, resultado: avisos.append((numero, resultado["ok"]))
        trabajo = {"id": 7, "tanda": 0, "titulo": "Comanda", "impresora": destino,
                   "datos": base64.b64encode(b"Hola").decode()}
        with self.assertLogs("puente"):
            puente._imprimir_varios([trabajo, trabajo])
            self.assertTrue(impresora.hay_papel.wait(3))
            self.assertEqual((len(impresora.papeles), avisos), (1, [(7, True), (7, True)]))
            impresora.hay_papel.clear()
            puente._imprimir_varios([{**trabajo, "tanda": 1}])  # «Reintentar» sí la repite
            self.assertTrue(impresora.hay_papel.wait(3))
        self.assertEqual(len(impresora.papeles), 2)


class DePuntaAPunta(Preparado, LiveServerTestCase):
    """El programa de verdad, en su propio proceso, contra el servidor y una impresora falsa."""

    def setUp(self):
        self.preparar()
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = carpeta.name
        self.impresora = ImpresoraFalsa()
        self.addCleanup(self.impresora.cerrar)

    def abrir_programa(self, *mas):
        proceso = subprocess.Popen(
            # `--sin-buscar`: la prueba no toca ni las impresoras ni la red de este computador.
            [sys.executable, "-B", str(PROGRAMA), "--carpeta", self.carpeta, "--sin-buscar", *mas],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        def cerrar():
            if proceso.poll() is None:
                proceso.kill()
            proceso.communicate()

        self.addCleanup(cerrar)
        return proceso

    def esperar(self, condicion, mensaje, segundos=15):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            if condicion():
                return
            time.sleep(0.1)
        self.fail(mensaje)

    def test_vincular_comanda_y_papel(self):
        codigo = self.api(self.admin).post("/api/impresion/puentes/codigo/").json()["codigo"]
        programa = self.abrir_programa("--servidor", self.live_server_url, "--codigo", codigo, "--nombre", "PC Caja")
        self.esperar(Puente.objects.exists, "no se vinculó")

        # Sin decir el computador: solo hay uno.
        r = self.api(self.admin).post("/api/impresoras/", {
            "nombre": "Cocina", "direccion": "127.0.0.1", "puerto": self.impresora.puerto}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.api(self.admin).patch(
            f"/api/impresion/lugares/estacion/{self.cocina.id}/",
            {"impresora": r.json()["id"], "usa_pantalla": False}, format="json")

        pedido = self.pedir(self.m1, [(self.arroz, 2, "sin maní"), (self.jugo, 1, "")])
        self.assertTrue(self.impresora.hay_papel.wait(15), "no llegó nada a la impresora")
        papel = self.impresora.papeles[0]
        self.assertTrue(papel.startswith(b"\x1b@"))
        self.assertTrue(papel.endswith(b"\x1dVB\x00"))
        self.assertIn("2 x Ñame con ají".encode("cp850"), papel)
        self.assertIn(">> SIN MANÍ".encode("cp850"), papel)
        self.assertNotIn(b"Jugo", papel)

        self.esperar(lambda: T.objects.get().estado == T.IMPRESO, "el programa no avisó que salió")
        self.esperar(
            lambda: pedido.comandas.get(estacion=self.cocina).estado == Comanda.EN_PREPARACION,
            "la comanda en papel no quedó en preparación")
        self.assertEqual(self.api(self.admin).get("/api/impresoras/").json()[0]["estado"], "lista")

        # Se cierra bien y vuelve a abrir sin pedir número.
        programa.send_signal(signal.SIGTERM)
        self.assertEqual(programa.wait(10), 0)
        self.impresora.hay_papel.clear()
        otra_vez = self.abrir_programa()
        self.pedir(self.m2)
        self.assertTrue(self.impresora.hay_papel.wait(15))
        self.assertEqual(len(self.impresora.papeles), 2, "y no repite el anterior")

        # Lo quitan desde Ajustes: se entera, olvida la clave y no insiste.
        Puente.objects.all().delete()
        self.assertEqual(otra_vez.wait(20), 2)
        self.assertNotIn("token", json.loads((Path(self.carpeta) / "config.json").read_text()))

    def test_con_un_numero_malo_no_se_queda_abierto(self):
        programa = self.abrir_programa("--servidor", self.live_server_url, "--codigo", "000000")
        self.assertEqual(programa.wait(15), 2)
        self.assertIn("no sirve o ya venció", programa.stdout.read())

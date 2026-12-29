#!/usr/bin/env python3
"""
Impresoras falsas para probar SPEC-028 sin tener ninguna.

Cada una escucha como una impresora de tiquetes de red (ESC/POS, puerto 9100) y
lo que recibe se ve dibujado en http://127.0.0.1:8790. Se les puede quitar el
papel, abrir la tapa o apagarlas, para ver qué hace MenúFlow cuando fallan.

Solo atienden a este mismo computador (direcciones 127.0.0.x): no se le abre
nada a la red. El programa que imprime tiene que correr aquí también.

    python3 impresoras_falsas.py
"""

import json
import socket
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PUERTO, PUERTO_PAGINA = 9100, 8790
IMPRESORAS = [("Cocina", "127.0.0.11"), ("Bar", "127.0.0.12"), ("Caja", "127.0.0.13")]
ESTADOS = ("lista", "sin_papel", "tapa_abierta", "apagada")
MAX_PAPELES = 40


def leer_escpos(datos):
    """
    De los bytes a `[[{t, n, c, g}, …], …]`: renglones hechos de pedazos con
    negrita, centrado y tamaño. Solo las órdenes que manda `impresion/documento.py`.
    """
    renglones, pedazos, letras = [], [], bytearray()
    negrita, centro, tamano, i = False, False, 0, 0

    def cerrar_pedazo():
        if letras:
            pedazos.append({"t": letras.decode("cp850", "replace"), "n": negrita, "c": centro, "g": tamano})
            letras.clear()

    while i < len(datos):
        dos, valor = datos[i:i + 2], datos[i + 2] if i + 2 < len(datos) else 0
        if dos in (b"\x1b@", b"\x1c."):  # empezar de cero; letras latinas y no chinas
            i += 2
        elif dos in (b"\x1bt", b"\x1ba", b"\x1bE", b"\x1d!", b"\x1bd"):
            cerrar_pedazo()
            if dos == b"\x1ba":
                centro = valor == 1
            elif dos == b"\x1bE":
                negrita = bool(valor)
            elif dos == b"\x1d!":
                tamano = valor
            i += 3
        elif dos == b"\x1dV":
            i += 4
        elif dos == b"\x10\x04":
            i += 3
        elif datos[i:i + 1] == b"\n":
            cerrar_pedazo()
            renglones.append(pedazos[:])
            pedazos.clear()
            i += 1
        else:
            if datos[i] >= 0x20:
                letras.append(datos[i])
            i += 1
    cerrar_pedazo()
    if pedazos:
        renglones.append(pedazos)
    while renglones and not renglones[-1]:
        renglones.pop()
    return renglones


class Impresora:
    def __init__(self, nombre, direccion):
        self.nombre, self.direccion = nombre, direccion
        self.estado, self.papeles, self.cuenta = "lista", [], 0
        self.candado, self.oido = threading.Lock(), None
        self.encender()

    def encender(self):
        oido = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        oido.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        oido.bind((self.direccion, PUERTO))
        oido.listen()
        self.oido = oido
        threading.Thread(target=self.atender, args=(oido,), daemon=True).start()

    def apagar(self):
        # `shutdown` primero: es lo que despierta al hilo que espera en `accept`.
        oido, self.oido = self.oido, None
        if oido:
            try:
                oido.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            oido.close()

    def poner(self, estado):
        with self.candado:
            if estado == "apagada":
                self.apagar()
            elif self.oido is None:
                self.encender()
            self.estado = estado

    def atender(self, oido):
        while True:
            try:
                conexion, _ = oido.accept()
            except OSError:
                return
            threading.Thread(target=self.recibir, args=(conexion,), daemon=True).start()

    def recibir(self, conexion):
        datos = b""
        with conexion:
            conexion.settimeout(20)
            try:
                while parte := conexion.recv(4096):
                    # «¿Tiene papel? ¿Está cerrada?» (DLE EOT 2 y 4).
                    for pregunta, malo, bit in ((b"\x10\x04\x02", "tapa_abierta", 0x04), (b"\x10\x04\x04", "sin_papel", 0x60)):
                        if pregunta in parte:
                            conexion.sendall(bytes([0x12 | (bit if self.estado == malo else 0)]))
                    datos += parte
            except OSError:
                pass
        renglones = leer_escpos(datos)
        if not renglones:
            return  # solo preguntaron cómo está, o si había alguien
        with self.candado:
            self.cuenta += 1
            self.papeles = [
                {"id": self.cuenta, "hora": datetime.now().strftime("%H:%M:%S"), "renglones": renglones},
                *self.papeles,
            ][:MAX_PAPELES]
        print(f"{self.nombre}: salió el papel {self.cuenta}", flush=True)

    def json(self):
        with self.candado:
            return {"nombre": self.nombre, "direccion": self.direccion, "estado": self.estado, "papeles": self.papeles}


class Pagina(BaseHTTPRequestHandler):
    impresoras = {}

    def responder(self, cuerpo, tipo="application/json", codigo=200):
        self.send_response(codigo)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo.encode())

    def do_GET(self):
        if self.path == "/":
            return self.responder((Path(__file__).parent / "pagina.html").read_text("utf-8"), "text/html")
        if self.path == "/estado":
            return self.responder(json.dumps([i.json() for i in self.impresoras.values()]))
        self.responder("{}", codigo=404)

    def do_POST(self):
        # Una página de otro sitio no puede mandar JSON aquí sin permiso.
        if self.headers.get("Content-Type") != "application/json":
            return self.responder("{}", codigo=415)
        pedido = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        impresora = self.impresoras.get(pedido.get("impresora"))
        if impresora is None or pedido.get("estado") not in (*ESTADOS, "borrar"):
            return self.responder("{}", codigo=400)
        if pedido["estado"] == "borrar":
            impresora.papeles = []
        else:
            impresora.poner(pedido["estado"])
        self.responder("{}")

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    Pagina.impresoras = {n: Impresora(n, d) for n, d in IMPRESORAS}
    for n, d in IMPRESORAS:
        print(f"{n}: {d}")
    print(f"Los papeles salen en http://127.0.0.1:{PUERTO_PAGINA}", flush=True)
    try:
        ThreadingHTTPServer(("127.0.0.1", PUERTO_PAGINA), Pagina).serve_forever()
    except KeyboardInterrupt:
        pass

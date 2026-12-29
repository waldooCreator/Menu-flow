#!/usr/bin/env python3
"""
Programa que imprime en el restaurante (MenúFlow, SPEC-028).

MenúFlow corre en internet y no ve las impresoras del local. Este programa se
deja abierto en un computador del restaurante: pregunta cada dos segundos si
hay papeles por imprimir y los manda a la impresora que toca.

- Un solo archivo y solo la biblioteca estándar de Python (3.8 o más nuevo):
  no hay nada más que instalar. Windows, Linux y macOS.
- La primera vez pide la dirección de MenúFlow y el número de seis cifras que
  sale en Ajustes › Impresoras. Después arranca solo.
- Nunca recibe conexiones: siempre es él quien llama. No hay que abrir puertos.

Uso:  python puente_impresion.py            conectar (la primera vez) e imprimir
      python puente_impresion.py --ver      qué impresoras encuentra
      python puente_impresion.py --olvidar  desconectar este computador
"""

import argparse
import base64
import getpass
import hashlib
import ipaddress
import json
import logging
import logging.handlers
import os
import platform
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

VERSION = "1.0"
WINDOWS = sys.platform == "win32"

CADA_PREGUNTA = 2          # segundos entre «¿hay algo?»
CADA_SALUDO = 15           # «sigo aquí»; el servidor lo da por apagado a los 40
CADA_BUSQUEDA_SISTEMA = 30  # impresoras instaladas en este computador
CADA_BUSQUEDA_RED = 600    # impresoras de la red: es más ruido, va más espaciado
ESPERA_MAXIMA = 30         # entre intentos cuando no hay internet

PUERTO_IMPRESORAS = 9100
SALIDA_SIN_VINCULAR = 2    # le dice al arranque automático que no insista

log = logging.getLogger("puente")


class ErrorImpresion(Exception):
    """No se pudo imprimir. El mensaje se le muestra a la persona en Ajustes."""


class SinServidor(Exception):
    """No hay internet, o MenúFlow no contesta. Se sigue intentando."""


class NoAutorizado(Exception):
    """Quitaron este computador desde Ajustes: hay que volver a conectarlo."""


class Rechazo(Exception):
    """El servidor entendió y dijo que no; el mensaje es suyo."""


# ============================================================================
# Lo que se guarda en este computador
# ============================================================================

def carpeta_por_defecto():
    if WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home()) / "MenuFlow-Impresion"
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "menuflow-impresion"


class Configuracion:
    """
    `config.json`: a dónde llamar y con qué clave. La clave deja leer lo que se
    imprime (con direcciones de clientes), así que el archivo nace sin permiso
    para nadie más: crearlo y cerrarlo después dejaría un instante abierto.
    """

    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        if WINDOWS:
            self._cerrar_en_windows()
        else:
            os.chmod(self.carpeta, 0o700)
        self.datos = self._leer("config.json", {})
        self._impresos = self._leer("impresos.json", [])
        self._candado = threading.Lock()

    def _cerrar_en_windows(self):
        """AppData ya es solo del usuario; esto lo asegura si la carpeta es otra."""
        try:
            subprocess.run(
                ["icacls", str(self.carpeta), "/inheritance:r", "/grant:r",
                 f"{getpass.getuser()}:(OI)(CI)F"],
                capture_output=True, timeout=15, creationflags=0x08000000)
        except (OSError, subprocess.SubprocessError):
            pass

    def _leer(self, nombre, vacio):
        try:
            datos = json.loads((self.carpeta / nombre).read_text("utf-8"))
        except (OSError, ValueError):
            return vacio
        return datos if isinstance(datos, type(vacio)) else vacio

    def _escribir(self, nombre, datos):
        # A un archivo aparte y después se cambia de nombre: si se va la luz a
        # mitad, queda el de antes y no uno partido.
        temporal = self.carpeta / f"{nombre}.nuevo"
        descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo, ensure_ascii=False, indent=1)
        os.replace(temporal, self.carpeta / nombre)

    @property
    def huella(self):
        """
        De la última clave que tuvo, aunque ya no la tenga. No sirve para entrar:
        es para que MenúFlow reconozca a este computador al conectarlo otra vez,
        en vez de ponerlo dos veces y dejar las impresoras en el de antes.
        """
        token = self.datos.get("token")
        return hashlib.sha256(token.encode()).hexdigest() if token else self.datos.get("huella", "")

    def guardar(self, **cambios):
        self.datos.update(cambios)
        self._escribir("config.json", self.datos)

    def olvidar_token(self):
        self.datos["huella"] = self.huella
        propio = self.datos.pop("token", None)
        # Si mientras tanto conectaron este computador otra vez, la clave nueva
        # la escribió otro: esa no se toca.
        if self._leer("config.json", {}).get("token") not in (None, propio):
            return
        self._escribir("config.json", self.datos)

    def ya_impreso(self, clave):
        with self._candado:
            return clave in self._impresos

    def anotar_impreso(self, clave):
        """
        Queda en disco ANTES de avisarle al servidor: si el computador se apaga
        entre las dos cosas, al volver no se repite el papel.
        """
        with self._candado:
            self._impresos = [*self._impresos[-499:], clave]
            try:
                self._escribir("impresos.json", self._impresos)
            except OSError as e:
                log.warning("No se pudo anotar lo impreso: %s", e)


def tomar_candado(carpeta):
    """
    Un solo programa por computador: dos abiertos se repartirían los papeles.
    El candado es del sistema, así que se suelta solo si el programa muere.
    """
    archivo = open(Path(carpeta) / "en-uso", "a+")
    try:
        if WINDOWS:
            import msvcrt

            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(archivo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        archivo.close()
        return None
    return archivo


# ============================================================================
# Hablar con MenúFlow
# ============================================================================

class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    """Seguir una redirección le entregaría la clave a otra dirección."""

    def redirect_request(self, *args, **kwargs):
        return None


def es_local(equipo):
    """¿Esa dirección es de la red del local (o de este mismo computador)?"""
    try:
        return not ipaddress.ip_address(equipo).is_global
    except ValueError:
        return equipo == "localhost" or equipo.endswith(".local") or "." not in equipo


def direcciones_posibles(texto):
    """
    De lo que la persona escribió («mirestaurante.com/ajustes») a las
    direcciones por probar. Sin candado (http) solo dentro del local: por
    internet, la clave viajaría a la vista de cualquiera.
    """
    texto = texto.strip()
    partes = urlsplit(texto if "://" in texto else f"//{texto}")
    if partes.scheme not in ("", "http", "https") or not partes.hostname:
        return []
    try:
        sitio = partes.hostname + (f":{partes.port}" if partes.port else "")
    except ValueError:
        return []
    if not es_local(partes.hostname):
        return [f"https://{sitio}"]
    if partes.scheme:
        return [f"{partes.scheme}://{sitio}"]
    return [f"http://{sitio}", f"https://{sitio}"]


def certificados():
    """
    Las autoridades en las que se confía. Windows trae pocas y baja las demás
    cuando el navegador las pide, no cuando las pide Python: en un computador
    recién instalado MenúFlow abría en Chrome y aquí no. El programa de Windows
    trae la lista completa (`certifi`); se suma a la del sistema, que puede
    tener la del antivirus.
    """
    contexto = ssl.create_default_context()
    try:
        import certifi

        contexto.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return contexto


class Servidor:
    def __init__(self, direccion, token=None):
        self.direccion = direccion.rstrip("/")
        self.token = token
        self._abrir = urllib.request.build_opener(
            _SinRedirecciones, urllib.request.HTTPSHandler(context=certificados())).open

    def enviar(self, ruta, datos=None):
        cabeceras = {
            "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": f"MenuFlow-Impresion/{VERSION}",
        }
        if self.token:
            cabeceras["Authorization"] = f"Puente {self.token}"
        peticion = urllib.request.Request(
            f"{self.direccion}/api/puente/{ruta}", json.dumps(datos or {}).encode(), cabeceras, method="POST")
        try:
            with self._abrir(peticion, timeout=15) as respuesta:
                return json.loads(respuesta.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise NoAutorizado() from None
            if 300 <= e.code < 400:
                raise SinServidor(
                    f"{self.direccion} manda a otra dirección ({e.headers.get('Location')}). Use esa.") from None
            if e.code >= 500 or e.code == 429:
                raise SinServidor(f"MenúFlow respondió {e.code}") from None
            raise Rechazo(self._detalle(e)) from None
        except ValueError:
            raise SinServidor("Esa dirección respondió, pero no es MenúFlow") from None
        except (OSError, urllib.error.URLError) as e:
            motivo = getattr(e, "reason", e)
            if isinstance(motivo, ssl.SSLCertVerificationError):
                raise SinServidor(
                    "este computador no confía en su certificado: revise que la fecha y la hora estén bien") from None
            raise SinServidor(str(motivo)) from None

    @staticmethod
    def _detalle(error):
        try:
            datos = json.loads(error.read())
            return str(datos.get("detalle") or datos.get("detail"))
        except (ValueError, AttributeError, OSError):
            return f"Esa dirección respondió {error.code}. ¿Es la de MenúFlow?"


# ============================================================================
# Encontrar impresoras
# ============================================================================

# «Imprimir a PDF» y parecidas: abrirían una ventana que nadie va a contestar.
NO_SON_IMPRESORAS = re.compile(r"\b(pdf|fax|xps|onenote|anydesk|teamviewer)\b", re.I)


def _correr(orden, datos=None, limite=20):
    """Un comando del sistema, en inglés para poder leer su respuesta."""
    try:
        return subprocess.run(
            orden, input=datos, capture_output=True, timeout=limite, env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise ErrorImpresion("Este computador no tiene CUPS, el sistema que maneja las impresoras.") from None
    except subprocess.TimeoutExpired:
        raise ErrorImpresion("No responde el sistema de impresión de este computador.") from None


def colas_del_sistema():
    if WINDOWS:
        return windows_impresoras()
    try:
        salida = _correr(["lpstat", "-e"], limite=10)
        if salida.returncode != 0:  # versiones viejas de CUPS no tienen -e
            salida = _correr(["lpstat", "-a"], limite=10)
    except ErrorImpresion:
        return []
    return [linea.split()[0] for linea in salida.stdout.decode("utf-8", "replace").splitlines() if linea.strip()]


def buscar_en_sistema():
    return [
        {"cola": nombre, "nombre": nombre, "conexion": "sistema"}
        for nombre in colas_del_sistema() if not NO_SON_IMPRESORAS.search(nombre.replace("_", " "))
    ]


def _mis_direcciones():
    """
    Las direcciones de este computador en redes privadas. Primero la de salida
    a internet: es la red del local. Las demás suelen ser de máquinas virtuales.
    """
    direcciones = []
    try:
        # No envía nada: solo le pregunta al sistema por dónde saldría. Esa
        # dirección está reservada para documentación, no es de nadie.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 1))
            direcciones.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        direcciones += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    propias = [ipaddress.ip_address(d) for d in dict.fromkeys(direcciones)]
    return [d for d in propias if d.is_private and not d.is_loopback and not d.is_link_local]


def _contesta(direccion):
    try:
        with socket.create_connection((direccion, PUERTO_IMPRESORAS), timeout=0.6):
            return direccion
    except OSError:
        return None


def buscar_en_red():
    """
    Quién tiene abierto el puerto de las impresoras. Prudente a propósito: solo
    los 254 vecinos de cada red propia (máximo dos redes), de a 32, sin mandar
    ni un byte. En una red de hotel o de centro comercial no se sale de ahí.
    """
    propias = _mis_direcciones()[:2]
    vecinos = []
    for propia in propias:
        red = ipaddress.ip_network(f"{propia}/24", strict=False)
        vecinos += [str(d) for d in red.hosts() if d != propia]
    with ThreadPoolExecutor(32) as grupo:
        encontradas = [d for d in grupo.map(_contesta, dict.fromkeys(vecinos)) if d]
    return [
        {"direccion": d, "puerto": PUERTO_IMPRESORAS, "nombre": f"Impresora en {d}", "conexion": "red"}
        for d in encontradas
    ]


# ============================================================================
# Imprimir
# ============================================================================

def imprimir(impresora, datos, titulo="MenuFlow", preguntar_estado=True):
    """Imprime o lanza `ErrorImpresion`. Volver sin error es «salió»."""
    texto = impresora.get("lenguaje") == "texto"
    if impresora.get("conexion") == "red":
        return imprimir_en_red(impresora, datos, texto, preguntar_estado)
    cola = impresora.get("cola") or ""
    if cola not in colas_del_sistema():
        raise ErrorImpresion(f"No existe la impresora «{cola}» en este computador.")
    if not WINDOWS:
        return imprimir_en_cups(cola, datos, texto, titulo)
    if texto:
        return windows_texto(cola, datos.decode("utf-8"), int(impresora.get("columnas") or 80), titulo)
    return windows_crudo(cola, datos, titulo)


# --- Por red -----------------------------------------------------------------

def _para_red(datos, hoja):
    """
    Texto para una impresora sin controlador: su tabla de letras y sus saltos
    de línea. En una de hoja, el salto final es lo que la hace soltar la página.
    """
    texto = datos.decode("utf-8")
    texto = texto.rstrip("\n\f") + "\f" if hoja else texto.replace("\f", "\n" * 5) + "\n" * 5
    return texto.replace("\n", "\r\n").encode("cp850", "replace")


def _revisar_papel(conexion):
    """
    Le pregunta a la impresora si tiene papel y la tapa cerrada (DLE EOT). Sin
    esto, una impresora sin papel recibe la comanda, no dice nada y nadie se
    entera. La que no entiende la pregunta no contesta, y se sigue igual.
    """
    conexion.sendall(b"\x10\x04\x02\x10\x04\x04")
    conexion.settimeout(0.7)
    respuestas = b""
    try:
        while len(respuestas) < 2:
            parte = conexion.recv(2 - len(respuestas))
            if not parte:
                break
            respuestas += parte
    except OSError:
        pass
    # Una respuesta de verdad siempre trae estos cuatro bits así.
    if len(respuestas) < 2 or any(b & 0b10010011 != 0b00010010 for b in respuestas):
        return
    general, papel = respuestas
    if general & 0x04:
        raise ErrorImpresion("La tapa de la impresora está abierta.")
    if general & 0x20 or papel & 0x60:
        raise ErrorImpresion("La impresora está sin papel.")


def imprimir_en_red(impresora, datos, texto, preguntar_estado=True):
    direccion, puerto = str(impresora.get("direccion") or ""), int(impresora.get("puerto") or PUERTO_IMPRESORAS)
    try:
        ip = socket.getaddrinfo(direccion, puerto, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except (OSError, UnicodeError):
        raise ErrorImpresion(f"No responde: no se encuentra «{direccion}» en la red.") from None
    # Lo que se imprime lleva datos de clientes: no sale del local.
    if ipaddress.ip_address(ip).is_global:
        raise ErrorImpresion(f"«{direccion}» no es una impresora de la red del local.")
    try:
        conexion = socket.create_connection((ip, puerto), timeout=8)
    except OSError as e:
        raise ErrorImpresion(f"No responde en {direccion}, puerto {puerto} ({e.strerror or e}).") from None
    with conexion:
        try:
            if texto:
                datos = _para_red(datos, hoja=impresora.get("ancho") == 0)
            elif preguntar_estado:
                _revisar_papel(conexion)
            conexion.settimeout(20)
            conexion.sendall(datos)
            conexion.shutdown(socket.SHUT_WR)
        except OSError as e:
            raise ErrorImpresion(f"No responde: se cortó la conexión a mitad ({e.strerror or e}).") from None
        # Se espera a que ella cierre. Cerrar de golpe le puede botar el final
        # del papel a las más sencillas.
        conexion.settimeout(2)
        try:
            while conexion.recv(256):
                pass
        except OSError:
            pass


# --- Linux y macOS (CUPS) ----------------------------------------------------

def imprimir_en_cups(cola, datos, texto, titulo, espera=None):
    """
    `lp` solo la deja en la fila del computador. Se espera a que salga de ahí,
    y si no sale se CANCELA: si no, al prender la impresora una hora después
    saldrían de golpe todas las comandas que ya se atendieron por la pantalla.
    """
    estado = _correr(["lpstat", "-p", cola]).stdout.decode("utf-8", "replace")
    if "disabled" in estado:
        raise ErrorImpresion(f"La impresora «{cola}» está en pausa en este computador.")
    if texto:
        datos = datos.rstrip(b"\n\f") + b"\n"
    orden = ["lp", "-d", cola, "-t", titulo, *([] if texto else ["-o", "raw"])]
    salida = _correr(orden, datos)
    if salida.returncode != 0:
        raise ErrorImpresion(salida.stderr.decode("utf-8", "replace").strip()[:200] or "No se pudo imprimir.")
    encontrado = re.search(r"request id is (\S+)", salida.stdout.decode("utf-8", "replace"))
    if not encontrado:
        return
    trabajo = encontrado.group(1)
    # Una de hoja se demora calentando; una de tiquetes, no.
    limite = time.monotonic() + (espera or (60 if texto else 20))
    while time.monotonic() < limite:
        time.sleep(0.5)
        fila = _correr(["lpstat", "-o", cola]).stdout.decode("utf-8", "replace")
        if trabajo not in [linea.split()[0] for linea in fila.splitlines() if linea.strip()]:
            return
    _correr(["cancel", trabajo])
    raise ErrorImpresion(f"No responde la impresora «{cola}».")


# --- Windows -----------------------------------------------------------------
# Se le habla directo al sistema (winspool y GDI) por ctypes, para no pedir
# que instalen nada.

def _spool():
    import ctypes
    from ctypes import wintypes as w

    lib = ctypes.WinDLL("winspool.drv", use_last_error=True)
    lib.EnumPrintersW.argtypes = [
        w.DWORD, w.LPWSTR, w.DWORD, ctypes.c_void_p, w.DWORD,
        ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    lib.OpenPrinterW.argtypes = [w.LPWSTR, ctypes.POINTER(w.HANDLE), ctypes.c_void_p]
    lib.ClosePrinter.argtypes = [w.HANDLE]
    lib.GetPrinterW.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    lib.StartDocPrinterW.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
    lib.StartDocPrinterW.restype = w.DWORD
    lib.StartPagePrinter.argtypes = [w.HANDLE]
    lib.WritePrinter.argtypes = [w.HANDLE, ctypes.c_char_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    lib.EndPagePrinter.argtypes = [w.HANDLE]
    lib.EndDocPrinter.argtypes = [w.HANDLE]
    lib.GetJobW.argtypes = [
        w.HANDLE, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    lib.SetJobW.argtypes = [w.HANDLE, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD]
    return ctypes, w, lib


def windows_impresoras():
    ctypes, w, lib = _spool()

    class Info4(ctypes.Structure):  # PRINTER_INFO_4W
        _fields_ = [("nombre", w.LPWSTR), ("servidor", w.LPWSTR), ("atributos", w.DWORD)]

    locales_y_compartidas = 0x2 | 0x4
    hace_falta, cuantas = w.DWORD(), w.DWORD()
    lib.EnumPrintersW(
        locales_y_compartidas, None, 4, None, 0, ctypes.byref(hace_falta), ctypes.byref(cuantas))
    if not hace_falta.value:
        return []
    memoria = ctypes.create_string_buffer(hace_falta.value)
    if not lib.EnumPrintersW(
        locales_y_compartidas, None, 4, memoria, hace_falta, ctypes.byref(hace_falta), ctypes.byref(cuantas),
    ):
        return []
    filas = ctypes.cast(memoria, ctypes.POINTER(Info4))
    return [filas[i].nombre for i in range(cuantas.value) if filas[i].nombre]


# Banderas de estado de winspool.h que significan «no va a salir».
_PROBLEMAS_WINDOWS = (
    (0x00000010 | 0x00000040, "La impresora está sin papel."),
    (0x00400000, "La tapa de la impresora está abierta."),
    (0x00000008, "La impresora tiene un papel atascado."),
    (0x00000080 | 0x00001000, "No responde: la impresora está apagada o desconectada."),
    (0x00000001, "La impresora está en pausa en este computador."),
    (0x00000002, "La impresora tiene un error."),
)


class _ImpresoraWindows:
    """Una impresora abierta: saber cómo está y vigilar que el papel salga."""

    def __init__(self, nombre):
        self.ctypes, self.w, self.lib = _spool()
        self.nombre = nombre
        self.manija = self.w.HANDLE()

    def __enter__(self):
        if not self.lib.OpenPrinterW(self.nombre, self.ctypes.byref(self.manija), None):
            raise ErrorImpresion(f"No se pudo abrir la impresora «{self.nombre}»: {self.fallo()}")
        return self

    def __exit__(self, *_):
        self.lib.ClosePrinter(self.manija)

    def fallo(self):
        return self.ctypes.FormatError(self.ctypes.get_last_error()).strip()

    def revisar(self):
        estado, sobra = self.w.DWORD(), self.w.DWORD()  # PRINTER_INFO_6 es solo el estado
        if not self.lib.GetPrinterW(
            self.manija, 6, self.ctypes.byref(estado), self.ctypes.sizeof(estado), self.ctypes.byref(sobra),
        ):
            return
        for bandera, mensaje in _PROBLEMAS_WINDOWS:
            if estado.value & bandera:
                raise ErrorImpresion(mensaje)

    def esperar(self, trabajo, segundos):
        """Igual que en CUPS: si no sale de la fila, se borra y se avisa."""
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            time.sleep(0.5)
            if self._termino(trabajo):
                return
        self.lib.SetJobW(self.manija, trabajo, 0, None, 5)  # JOB_CONTROL_DELETE
        self.revisar()
        raise ErrorImpresion(f"No responde la impresora «{self.nombre}».")

    def _termino(self, trabajo):
        ctypes, w = self.ctypes, self.w

        class Trabajo(ctypes.Structure):  # JOB_INFO_1W
            _fields_ = [
                ("id", w.DWORD), ("impresora", w.LPWSTR), ("equipo", w.LPWSTR), ("usuario", w.LPWSTR),
                ("documento", w.LPWSTR), ("tipo", w.LPWSTR), ("texto", w.LPWSTR), ("estado", w.DWORD),
                ("prioridad", w.DWORD), ("posicion", w.DWORD), ("paginas", w.DWORD), ("impresas", w.DWORD),
                ("enviado", w.WORD * 8),
            ]

        hace_falta = w.DWORD()
        self.lib.GetJobW(self.manija, trabajo, 1, None, 0, ctypes.byref(hace_falta))
        if not hace_falta.value:
            return True  # ya no está en la fila
        memoria = ctypes.create_string_buffer(hace_falta.value)
        if not self.lib.GetJobW(self.manija, trabajo, 1, memoria, hace_falta, ctypes.byref(hace_falta)):
            return True
        # Impreso o completo: algunas dejan el documento en la lista.
        return bool(ctypes.cast(memoria, ctypes.POINTER(Trabajo)).contents.estado & (0x80 | 0x1000))


def windows_crudo(cola, datos, titulo):
    """Los bytes tal cual, sin que el controlador los toque (tipo de dato RAW)."""
    with _ImpresoraWindows(cola) as imp:
        ctypes, w, lib = imp.ctypes, imp.w, imp.lib

        class Documento(ctypes.Structure):  # DOC_INFO_1W
            _fields_ = [("nombre", w.LPWSTR), ("salida", w.LPWSTR), ("tipo", w.LPWSTR)]

        imp.revisar()
        trabajo = lib.StartDocPrinterW(imp.manija, 1, ctypes.byref(Documento(titulo, None, "RAW")))
        if not trabajo:
            raise ErrorImpresion(f"Windows no aceptó el papel: {imp.fallo()}")
        escritos = w.DWORD()
        lib.StartPagePrinter(imp.manija)
        bien = lib.WritePrinter(imp.manija, datos, len(datos), ctypes.byref(escritos))
        fallo = imp.fallo()
        lib.EndPagePrinter(imp.manija)
        lib.EndDocPrinter(imp.manija)
        if not bien or escritos.value != len(datos):
            raise ErrorImpresion(f"El papel quedó a medias: {fallo}")
        imp.esperar(trabajo, 20)


def windows_texto(cola, texto, columnas, titulo):
    """
    Texto dibujado con el controlador de la impresora (GDI). Es el único
    camino que sirve con TODAS las de hoja: muchas, sobre todo las económicas,
    no entienden texto suelto y solo imprimen lo que les dibuje Windows.
    """
    with _ImpresoraWindows(cola) as imp:
        ctypes, w = imp.ctypes, imp.w
        gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        gdi.CreateDCW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p]
        gdi.CreateDCW.restype = w.HDC
        gdi.GetDeviceCaps.argtypes = [w.HDC, ctypes.c_int]
        gdi.CreateFontW.argtypes = [ctypes.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR]
        gdi.CreateFontW.restype = w.HFONT
        gdi.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
        gdi.SelectObject.restype = w.HGDIOBJ
        gdi.DeleteObject.argtypes = [w.HGDIOBJ]
        gdi.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.LPCWSTR, ctypes.c_int]
        gdi.StartDocW.argtypes = [w.HDC, ctypes.c_void_p]
        for nombre in ("StartPage", "EndPage", "EndDoc", "AbortDoc", "DeleteDC"):
            getattr(gdi, nombre).argtypes = [w.HDC]

        class Documento(ctypes.Structure):  # DOCINFOW
            _fields_ = [("tamano", ctypes.c_int), ("nombre", w.LPCWSTR), ("salida", w.LPCWSTR),
                        ("tipo", w.LPCWSTR), ("banderas", w.DWORD)]

        imp.revisar()
        lienzo = gdi.CreateDCW("WINSPOOL", cola, None, None)
        if not lienzo:
            raise ErrorImpresion(f"No se pudo abrir la impresora «{cola}»: {imp.fallo()}")
        fuente = None
        try:
            ancho, alto = gdi.GetDeviceCaps(lienzo, 8), gdi.GetDeviceCaps(lienzo, 10)
            letra = max(1, ancho // (columnas + 2))  # una columna de margen a cada lado
            renglon = letra * 2 + letra // 4
            # Letra de ancho fijo: las filas con el valor a la derecha dependen de eso.
            fuente = gdi.CreateFontW(letra * 2, letra, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 49, "Courier New")
            documento = Documento(ctypes.sizeof(Documento), titulo, None, None, 0)
            trabajo = gdi.StartDocW(lienzo, ctypes.byref(documento))
            if trabajo <= 0:
                raise ErrorImpresion(f"Windows no aceptó el papel: {imp.fallo()}")
            por_hoja = max(1, alto // renglon - 1)
            for hoja in texto.rstrip("\n\f").split("\f"):
                lineas = hoja.strip("\n").split("\n")
                for inicio in range(0, len(lineas), por_hoja):
                    gdi.StartPage(lienzo)
                    gdi.SelectObject(lienzo, fuente)  # cada página empieza con la letra de fábrica
                    for i, linea in enumerate(lineas[inicio:inicio + por_hoja]):
                        gdi.TextOutW(lienzo, letra, i * renglon, linea, len(linea))
                    if gdi.EndPage(lienzo) <= 0:
                        gdi.AbortDoc(lienzo)
                        raise ErrorImpresion(f"El papel quedó a medias: {imp.fallo()}")
            gdi.EndDoc(lienzo)
        finally:
            gdi.DeleteDC(lienzo)
            if fuente:
                gdi.DeleteObject(fuente)
        imp.esperar(trabajo, 60)


# ============================================================================
# El programa andando
# ============================================================================

class Puente:
    def __init__(self, config, buscar=True):
        self.config = config
        self.buscar = buscar
        self.servidor = Servidor(config.datos["servidor"], config.datos["token"])
        self.fin = threading.Event()
        self.conectado = None  # lo muestra el ícono de Windows
        self._en_curso = set()
        self._candado = threading.Lock()

    # --- Saludar -------------------------------------------------------------

    def _saludar_siempre(self):
        """
        En un hilo aparte: buscar en la red se demora unos segundos y no puede
        frenar una comanda. Los problemas de conexión los cuenta el otro hilo.
        """
        sistema, red = [], []
        turno_sistema = turno_red = 0
        while not self.fin.is_set():
            ahora = time.monotonic()
            try:
                if self.buscar and ahora >= turno_sistema:
                    turno_sistema = ahora + CADA_BUSQUEDA_SISTEMA
                    sistema = buscar_en_sistema()
                self._saludar(sistema + red)
                if self.buscar and ahora >= turno_red:
                    turno_red = ahora + CADA_BUSQUEDA_RED
                    red = buscar_en_red()
                    self._saludar(sistema + red)
            except (SinServidor, NoAutorizado, Rechazo):
                pass
            except Exception:
                log.exception("Falló la búsqueda de impresoras")
            self.fin.wait(CADA_SALUDO)

    def _saludar(self, vistas):
        self.servidor.enviar("latido/", {"impresoras_vistas": vistas} if self.buscar else {})

    # --- Imprimir ------------------------------------------------------------

    def _imprimir_varios(self, trabajos):
        """Un hilo por impresora: la que está dañada no hace esperar a las demás."""
        for trabajo in trabajos:
            clave = f"{trabajo['id']}-{trabajo.get('tanda', 0)}"
            with self._candado:
                if clave in self._en_curso:
                    continue  # el servidor creyó que se había perdido; ya va
                self._en_curso.add(clave)
            try:
                self._imprimir_uno(trabajo, clave)
            finally:
                with self._candado:
                    self._en_curso.discard(clave)

    def _imprimir_uno(self, trabajo, clave):
        impresora = trabajo["impresora"]
        resultado = {"ok": True, "error": ""}
        # El título viene del servidor y va a la fila del sistema: sin saltos.
        titulo = " ".join(str(trabajo.get("titulo") or "MenuFlow").split())
        if self.config.ya_impreso(clave):
            log.info("«%s» ya había salido; no se repite", titulo)
        else:
            try:
                imprimir(impresora, base64.b64decode(trabajo["datos"]), f"MenuFlow: {titulo}"[:80],
                         self.config.datos.get("preguntar_estado", True))
                self.config.anotar_impreso(clave)
                log.info("Impreso en «%s»: %s", impresora["nombre"], titulo)
            except ErrorImpresion as e:
                resultado = {"ok": False, "error": str(e)}
                log.warning("No salió en «%s»: %s — %s", impresora["nombre"], titulo, e)
            except Exception as e:
                resultado = {"ok": False, "error": f"Falla del programa que imprime: {e}"}
                log.exception("Falla imprimiendo en «%s»", impresora.get("nombre"))
        self._avisar(trabajo["id"], resultado)

    def _avisar(self, numero, resultado):
        """
        Insiste un rato. Si no hay internet el servidor lo vuelve a entregar
        después, y por lo anotado en disco se contesta sin repetir el papel.
        """
        for espera in (1, 2, 4, 8, 15):
            try:
                self.servidor.enviar(f"trabajos/{numero}/resultado/", resultado)
                return
            except (Rechazo, NoAutorizado):
                return
            except SinServidor:
                if self.fin.wait(espera):
                    return

    # --- El ciclo ------------------------------------------------------------

    def trabajar(self):
        """Hasta que lo cierren, o hasta que quiten este computador de Ajustes."""
        threading.Thread(target=self._saludar_siempre, daemon=True).start()
        espera, rechazos = CADA_PREGUNTA, 0
        while not self.fin.is_set():
            try:
                trabajos = self.servidor.enviar("tomar/")
                if self.conectado is not True:
                    log.info("Conectado a %s. Listo para imprimir.", self.servidor.direccion)
                self.conectado, rechazos, espera = True, 0, CADA_PREGUNTA
                por_impresora = {}
                for trabajo in trabajos or []:
                    por_impresora.setdefault(trabajo["impresora"]["id"], []).append(trabajo)
                for varios in por_impresora.values():
                    threading.Thread(target=self._imprimir_varios, args=(varios,), daemon=True).start()
            except NoAutorizado:
                # Tres seguidos: uno suelto puede ser un tropiezo del servidor,
                # y olvidar la clave obliga a ir hasta el computador.
                rechazos += 1
                if rechazos >= 3:
                    self.config.olvidar_token()
                    log.error("Quitaron este computador de MenúFlow. Abra el programa y conéctelo otra vez.")
                    self.fin.set()
                    return SALIDA_SIN_VINCULAR
            except (SinServidor, Rechazo) as e:
                if self.conectado is not False:
                    log.warning("Sin conexión con MenúFlow (%s). Se sigue intentando.", e)
                self.conectado, espera = False, min(ESPERA_MAXIMA, espera * 2)
            except Exception:
                log.exception("Falla inesperada; se sigue intentando")
                espera = min(ESPERA_MAXIMA, espera * 2)
            self.fin.wait(espera)
        return 0


# ============================================================================
# La primera vez
# ============================================================================

def _direccion_propuesta(config):
    """La de la última vez, o la que trae `servidor.txt` al descargar el programa."""
    if config.datos.get("servidor"):
        return config.datos["servidor"]
    try:
        return (Path(__file__).resolve().parent / "servidor.txt").read_text("utf-8").strip()
    except OSError:
        return ""


def _preguntar(texto, por_defecto=""):
    respuesta = input(f"{texto}{f' [{por_defecto}]' if por_defecto else ''}: ").strip()
    return respuesta or por_defecto


def conectar(config, servidor, codigo, nombre):
    """Cambia el número por la clave. Lanza `Rechazo` o `SinServidor` si no se pudo."""
    posibles = direcciones_posibles(servidor)
    if not posibles:
        raise Rechazo("Esa dirección no parece correcta. Es como mirestaurante.com")
    datos = {
        "codigo": codigo, "nombre": nombre,
        "sistema": f"{'macOS' if sys.platform == 'darwin' else platform.system()} {platform.release()}",
        "anterior": config.huella,
    }
    problema = None
    for direccion in posibles:
        try:
            token = Servidor(direccion).enviar("vincular/", datos)["token"]
        except (SinServidor, NoAutorizado) as e:
            problema = e
            continue
        except (KeyError, TypeError):
            raise Rechazo("Esa dirección respondió, pero no es MenúFlow.") from None
        config.guardar(servidor=direccion, token=token, nombre=nombre)
        return direccion
    raise SinServidor(f"No se pudo llegar a {posibles[0]} ({problema}). Revise la dirección y el internet.")


def primera_vez(config, args):
    """Con preguntas si hay alguien al frente; con `--servidor` y `--codigo`, sin ellas."""
    nombre = args.nombre or config.datos.get("nombre") or socket.gethostname() or "Computador"
    if args.servidor and args.codigo:
        try:
            conectar(config, args.servidor, args.codigo, nombre)
            return True
        except (Rechazo, SinServidor) as e:
            log.error("%s", e)
            return False
    if sys.stdin is None or not sys.stdin.isatty():
        log.error("Este computador no está conectado a MenúFlow. Abra el programa a mano para conectarlo.")
        return False
    print("\nVamos a conectar este computador con MenúFlow.")
    print("En MenúFlow entre a Ajustes, Impresoras, y toque «Conectar un computador».\n")
    servidor = args.servidor or _direccion_propuesta(config)
    while True:
        servidor = _preguntar("Dirección de MenúFlow", servidor)
        codigo = args.codigo or _preguntar("Número de seis cifras")
        args.codigo = None
        try:
            conectar(config, servidor, codigo, nombre)
            print(f"\nListo: «{nombre}» quedó conectado. Ya puede agregar las impresoras en MenúFlow.\n")
            return True
        except (Rechazo, SinServidor) as e:
            print(f"\n{e}\n")


def preparar_registro(carpeta):
    log.setLevel(logging.INFO)
    formato = logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S")
    # Tres archivos de un mega: un año encendido no llena el disco.
    destinos = [logging.handlers.RotatingFileHandler(
        Path(carpeta) / "registro.txt", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:  # con pythonw no hay ventana donde escribir
        destinos.append(logging.StreamHandler())
    for destino in destinos:
        destino.setFormatter(formato)
        log.addHandler(destino)


def main(argumentos=None):
    for salida in (sys.stdout, sys.stderr):
        if hasattr(salida, "reconfigure"):
            salida.reconfigure(errors="replace")  # consolas viejas sin todas las letras
    lector = argparse.ArgumentParser(description="Programa que imprime para MenúFlow en el restaurante.")
    lector.add_argument("--servidor", help="dirección de MenúFlow, por ejemplo mirestaurante.com")
    lector.add_argument("--codigo", help="número de seis cifras de Ajustes, Impresoras")
    lector.add_argument("--nombre", help="cómo se llama este computador en Ajustes")
    lector.add_argument("--carpeta", help="dónde guardar la clave y el registro")
    lector.add_argument("--ver", action="store_true", help="muestra las impresoras que encuentra y termina")
    lector.add_argument("--olvidar", action="store_true", help="desconecta este computador y termina")
    lector.add_argument("--solo-conectar", action="store_true", help="conecta y termina, sin quedarse imprimiendo")
    lector.add_argument("--sin-buscar", action="store_true", help="no busca impresoras; se escriben a mano")
    args = lector.parse_args(argumentos)

    if args.ver:
        for v in buscar_en_sistema() + buscar_en_red():
            print(f"- {v['nombre']}")
        return 0

    config = Configuracion(args.carpeta or carpeta_por_defecto())
    preparar_registro(config.carpeta)
    if args.olvidar:
        config.olvidar_token()
        print("Listo. Quítelo también en MenúFlow: Ajustes, Impresoras.")
        return 0
    if not config.datos.get("token") or not config.datos.get("servidor") or args.codigo:
        if not primera_vez(config, args):
            return SALIDA_SIN_VINCULAR
    if args.solo_conectar:
        return 0

    candado = tomar_candado(config.carpeta)
    if candado is None:
        log.error("El programa ya está abierto en este computador.")
        return 1
    puente = Puente(config, buscar=not args.sin_buscar)
    signal.signal(signal.SIGTERM, lambda *_: puente.fin.set())
    try:
        return puente.trabajar()
    except KeyboardInterrupt:
        puente.fin.set()
        return 0
    finally:
        candado.close()


if __name__ == "__main__":
    codigo_salida = main()
    if codigo_salida and WINDOWS and sys.stdin is not None and sys.stdin.isatty():
        input("\nPresione Enter para cerrar.")  # si no, la ventana se va sin dejar leer
    sys.exit(codigo_salida)

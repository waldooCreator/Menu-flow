"""
SPEC-026 — Modelos 3D de los platos: revisión de los archivos, su procesamiento y su vida en
disco.

Etapa 1 del plan: revisar un GLB o un USDZ **antes** de guardarlo, registrar sus tipos MIME
y borrar los archivos de un modelo cuando se confirma la transacción que lo quitó.

Etapa 2 (ADR-011): encolar un trabajo, reclamarlo, correr el optimizador de Node en un proceso
aparte y aplicar su resultado sin destruir el archivo vigente (D23); recuperar los trabajos
abandonados, borrar los retirados vencidos y los huérfanos, y el latido del procesador. El
bucle vive en `management/commands/procesar_modelos_3d.py`.

Etapa 3: lo que hace la API del panel con el modelo (encolar, publicar, quitar, el USDZ propio),
siempre con la fila bloqueada. Las vistas (`menu/views.py`) solo traducen a HTTP.

La revisión es Python puro (`struct`, `json`, `zipfile` y Pillow, que ya estaba): ninguna
librería nueva lee un archivo que llega de afuera (SPEC-026, regla 5). No reemplaza al
validador de glTF del procesador (etapa 2, ADR-011): lo que hace es cerrarle la puerta a lo que
no debe llegar a Node ni a sharp (archivos externos, KTX2, estructuras enormes, texturas que
reventarían la memoria) con un motivo en palabras para el administrador.
"""

import fcntl
import io
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import warnings
import zipfile
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from uuid import uuid4

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Q
from django.db.models.fields.files import FieldFile
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import AlmacenPendientes, Modelo3D, almacen_privado

logger = logging.getLogger(__name__)

TIPO_GLB = "model/gltf-binary"
TIPO_USDZ = "model/vnd.usdz+zip"

# --- GLB (glTF 2.0, contenedor binario) ------------------------------------
FIRMA_GLB = 0x46546C67  # «glTF» en little-endian
BLOQUE_JSON = 0x4E4F534A  # «JSON»
BLOQUE_BIN = 0x004E4942  # «BIN\0»
JSON_MAXIMO = 32 * 1024 * 1024

# Las que el procesador sabe convertir (etapa 2): ninguna llega al archivo servido (S7).
EXTENSIONES_ADMITIDAS = frozenset({
    "KHR_draco_mesh_compression",
    "EXT_meshopt_compression",
    "KHR_mesh_quantization",
    "KHR_texture_transform",
    "KHR_materials_unlit",
    "KHR_materials_pbrSpecularGlossiness",
    "EXT_texture_webp",
})
EXTENSION_KTX2 = "KHR_texture_basisu"
TIPOS_IMAGEN = frozenset({"image/jpeg", "image/png", "image/webp"})
FORMATOS_PILLOW = ("JPEG", "PNG", "WEBP")

# Topes técnicos. Son constantes y no van en el .env: acotan lo que el procesador puede
# llegar a cargar en memoria, no son una decisión del restaurante.
MAX_NODOS = 10_000
MAX_MALLAS = 1_000
MAX_PRIMITIVAS = 5_000
MAX_MATERIALES = 64
MAX_IMAGENES = 64
MAX_ACCESSORS = 20_000
MAX_ELEMENTOS = 50_000_000
MAX_LADO_IMAGEN = 8192
# `textureCompress` descomprime todas las texturas a la vez (Promise.all): el tope es de la
# suma, no solo de cada una.
MAX_PIXELES = 4 * MAX_LADO_IMAGEN * MAX_LADO_IMAGEN

# --- USDZ propio (el plan B del iPhone) -------------------------------------
USDZ_MAX_ENTRADAS = 512
USDZ_EXTENSIONES = frozenset({
    "usd", "usda", "usdc", "png", "jpg", "jpeg", "exr", "avif", "m4a", "mp3", "wav",
})
USDZ_PRIMERO = frozenset({"usd", "usda", "usdc"})
USDZ_ALINEACION = 64
FIRMA_CABECERA_LOCAL = b"PK\x03\x04"

# Las únicas rutas que este módulo borra: las que genera el sistema (`menu/models.py`).
RUTA_GENERADA_MEDIOS = re.compile(r"platos/modelos/[0-9a-f]{32}\.(?:glb|usdz)")
RUTA_GENERADA_PENDIENTE = re.compile(r"[0-9a-f]{32}\.glb")


class ArchivoInvalido(ValueError):
    """El archivo subido no sirve. El mensaje va tal cual al administrador."""


@dataclass(frozen=True)
class InfoGlb:
    """Lo que se sabe de un GLB que pasó la revisión, sin haberlo procesado."""

    peso: int
    nodos: int
    mallas: int
    primitivas: int
    materiales: int
    imagenes: int
    accessors: int
    elementos: int
    triangulos: int
    pixeles: int
    textura_px: int
    extensiones_usadas: tuple[str, ...]
    extensiones_requeridas: tuple[str, ...]


class _Bloque(NamedTuple):
    tipo: int
    inicio: int
    largo: int


def _miles(numero):
    return f"{numero:,}".replace(",", ".")


def _megas(cantidad_bytes):
    return f"{cantidad_bytes / (1024 * 1024):.1f}".replace(".", ",")


# --- Lectura -----------------------------------------------------------------


@contextmanager
def _abrir_binario(archivo):
    """
    Da un archivo binario con `seek`/`read` y su tamaño real, venga como venga: bytes, una
    ruta, o un archivo de Django (el subido, o un `FieldFile`). Un archivo de Django vuelve al
    principio al terminar, para poder guardarlo después.
    """
    if isinstance(archivo, (bytes, bytearray, memoryview)):
        datos = bytes(archivo)
        yield io.BytesIO(datos), len(datos)
        return
    if isinstance(archivo, (str, os.PathLike)):
        with open(archivo, "rb") as fichero:
            yield fichero, os.fstat(fichero.fileno()).st_size
        return
    archivo.seek(0, os.SEEK_END)
    tamano = archivo.tell()
    archivo.seek(0)
    try:
        yield archivo, tamano
    finally:
        archivo.seek(0)


def _leer(fichero, inicio, cantidad):
    fichero.seek(inicio)
    datos = fichero.read(cantidad)
    if len(datos) != cantidad:
        raise ArchivoInvalido("El archivo está incompleto: se corta antes de terminar.")
    return datos


class _Ventana:
    """
    Un tramo de solo lectura de un archivo. Pillow lee por aquí la cabecera de una textura sin
    copiarla entera a la memoria (un escaneo puede traer texturas de decenas de MB).
    """

    def __init__(self, fichero, inicio, largo):
        self._fichero, self._inicio, self._largo, self._posicion = fichero, inicio, largo, 0

    def tell(self):
        return self._posicion

    def seek(self, desplazamiento, desde=os.SEEK_SET):
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self._posicion, os.SEEK_END: self._largo}[desde]
        self._posicion = min(max(base + desplazamiento, 0), self._largo)
        return self._posicion

    def read(self, cantidad=-1):
        restante = self._largo - self._posicion
        cantidad = restante if cantidad is None or cantidad < 0 else min(cantidad, restante)
        self._fichero.seek(self._inicio + self._posicion)
        datos = self._fichero.read(cantidad)
        self._posicion += len(datos)
        return datos


# --- GLB ---------------------------------------------------------------------


def _bloques_glb(fichero, tamano):
    """Cabecera y bloques del contenedor (S2). Devuelve los bloques en orden."""
    if tamano < 12:
        raise ArchivoInvalido(
            "El archivo no es un GLB: no empieza con la firma «glTF». "
            "Exporta el modelo desde la app en formato GLB."
        )
    firma, version, longitud = struct.unpack("<III", _leer(fichero, 0, 12))
    if firma != FIRMA_GLB:
        raise ArchivoInvalido(
            "El archivo no es un GLB: no empieza con la firma «glTF». "
            "Exporta el modelo desde la app en formato GLB."
        )
    if version != 2:
        raise ArchivoInvalido(f"El archivo es un GLB de la versión {version}; solo se admite la 2.0.")
    if longitud != tamano:
        raise ArchivoInvalido(
            f"El archivo está incompleto o dañado: su cabecera dice que mide {_miles(longitud)} "
            f"bytes y mide {_miles(tamano)}."
        )

    bloques, posicion = [], 12
    while posicion < longitud:
        if longitud - posicion < 8:
            raise ArchivoInvalido("El archivo está dañado: un bloque de datos queda cortado al final.")
        largo, tipo = struct.unpack("<II", _leer(fichero, posicion, 8))
        if largo % 4:
            raise ArchivoInvalido("El archivo está dañado: un bloque de datos no está alineado a 4 bytes.")
        if posicion + 8 + largo > longitud:
            raise ArchivoInvalido("El archivo está dañado: un bloque de datos se sale del archivo.")
        bloques.append(_Bloque(tipo, posicion + 8, largo))
        posicion += 8 + largo

    if not bloques:
        raise ArchivoInvalido("El archivo está vacío: no trae el JSON del modelo.")
    if bloques[0].tipo != BLOQUE_JSON:
        raise ArchivoInvalido("El archivo está dañado: su primer bloque debe ser el JSON del modelo.")
    if any(b.tipo == BLOQUE_JSON for b in bloques[1:]):
        raise ArchivoInvalido("El archivo está dañado: trae más de un bloque JSON.")
    if any(b.tipo == BLOQUE_BIN for i, b in enumerate(bloques) if i != 1):
        raise ArchivoInvalido(
            "El archivo está dañado: el bloque binario debe ir justo después del JSON, y una sola vez."
        )
    # Los bloques de otro tipo se ignoran: la especificación de glTF obliga a ignorarlos.
    return bloques


def _json_glb(fichero, bloque):
    if bloque.largo > JSON_MAXIMO:
        raise ArchivoInvalido(
            f"El JSON del modelo pesa {_megas(bloque.largo)} MB; el máximo es {JSON_MAXIMO // (1024 * 1024)} MB."
        )
    crudo = _leer(fichero, bloque.inicio, bloque.largo).rstrip(b"\x00")
    try:
        gltf = json.loads(crudo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ArchivoInvalido("El JSON del modelo está dañado y no se puede leer.") from None
    if not isinstance(gltf, dict):
        raise ArchivoInvalido("El JSON del modelo está dañado y no se puede leer.")
    activo = gltf.get("asset")
    version = activo.get("version") if isinstance(activo, dict) else None
    if version != "2.0":
        declarada = f"declara la versión «{version}»" if version is not None else "no declara su versión"
        raise ArchivoInvalido(f"El modelo no es glTF 2.0: {declarada}.")
    return gltf


def _lista(gltf, clave):
    valor = gltf.get(clave, [])
    if not isinstance(valor, list) or not all(isinstance(v, dict) for v in valor):
        raise ArchivoInvalido(f"El JSON del modelo está dañado: «{clave}» no es una lista válida.")
    return valor


def _cadenas(gltf, clave):
    valor = gltf.get(clave, [])
    if not isinstance(valor, list) or not all(isinstance(v, str) for v in valor):
        raise ArchivoInvalido(f"El JSON del modelo está dañado: «{clave}» no es una lista válida.")
    return tuple(valor)


def _entero(objeto, clave, contexto, por_defecto=None, minimo=0):
    valor = objeto.get(clave, por_defecto)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise ArchivoInvalido(f"El JSON del modelo está dañado: {contexto} no tiene un «{clave}» válido.")
    return valor


def _indice(objeto, clave, total, contexto):
    valor = _entero(objeto, clave, contexto)
    if valor >= total:
        raise ArchivoInvalido(f"El archivo está dañado: {contexto} apunta a un elemento que no existe.")
    return valor


def _sin_uri_externa(buffers, imagenes):
    """S3: un GLB trae todo adentro. Cualquier `uri` es un archivo aparte (o datos en texto)."""
    for tipo, elementos in (("el buffer", buffers), ("la textura", imagenes)):
        for elemento in elementos:
            if "uri" not in elemento:
                continue
            uri = str(elemento["uri"])
            cual = "datos incrustados como texto" if uri.startswith("data:") else f"«{uri[:80]}»"
            raise ArchivoInvalido(
                f"El modelo pide archivos externos ({tipo} {cual}): exporta un GLB con todo "
                "incluido, sin archivos aparte."
            )


def _extensiones(gltf, imagenes):
    """S4: KTX2 con su propio mensaje; cualquier otra obligatoria fuera de la lista, rechazada."""
    usadas = _cadenas(gltf, "extensionsUsed")
    requeridas = _cadenas(gltf, "extensionsRequired")
    if (EXTENSION_KTX2 in usadas or EXTENSION_KTX2 in requeridas
            or any(i.get("mimeType") == "image/ktx2" for i in imagenes)):
        raise ArchivoInvalido(
            "El modelo usa texturas KTX2 (KHR_texture_basisu): vuelve a exportarlo con texturas "
            "JPG o PNG."
        )
    no_admitidas = [e for e in requeridas if e not in EXTENSIONES_ADMITIDAS]
    if no_admitidas:
        nombres = ", ".join(f"«{e}»" for e in no_admitidas)
        una = len(no_admitidas) == 1
        raise ArchivoInvalido(
            f"El modelo exige {'la extensión' if una else 'las extensiones'} {nombres}, que el "
            f"sistema no sabe procesar. Vuelve a exportarlo sin {'ella' if una else 'ellas'}."
        )
    return usadas, requeridas


def _topes(**cantidades):
    nombres = {
        "nodos": ("demasiados nodos", MAX_NODOS),
        "mallas": ("demasiadas mallas", MAX_MALLAS),
        "primitivas": ("demasiadas partes de malla (primitivas)", MAX_PRIMITIVAS),
        "materiales": ("demasiados materiales", MAX_MATERIALES),
        "imagenes": ("demasiadas texturas", MAX_IMAGENES),
        "accessors": ("demasiados bloques de datos (accessors)", MAX_ACCESSORS),
    }
    for clave, cantidad in cantidades.items():
        nombre, maximo = nombres[clave]
        if cantidad > maximo:
            raise ArchivoInvalido(
                f"El modelo tiene {nombre}: {_miles(cantidad)} (el máximo es {_miles(maximo)})."
            )


def _extension_de(objeto, nombre):
    extensiones = objeto.get("extensions")
    return extensiones.get(nombre) if isinstance(extensiones, dict) else None


def _es_respaldo_meshopt(buffer):
    """El buffer de respaldo de EXT_meshopt_compression no trae datos, y así debe ser."""
    extension = _extension_de(buffer, "EXT_meshopt_compression")
    return isinstance(extension, dict) and extension.get("fallback") is True


def _revisar_buffers(buffers, vistas, binario):
    """Cada `bufferView` cabe en su buffer, y el buffer 0 es el bloque binario."""
    largos = []
    for i, buffer in enumerate(buffers):
        largo = _entero(buffer, "byteLength", f"el buffer {i}", minimo=1)
        if i == 0:
            if binario is None:
                raise ArchivoInvalido(
                    "El archivo está dañado: declara datos binarios pero no trae el bloque binario."
                )
            if largo > binario.largo:
                raise ArchivoInvalido(
                    "El archivo está dañado: declara más datos de los que trae el bloque binario."
                )
        elif not _es_respaldo_meshopt(buffer):
            raise ArchivoInvalido(
                "El archivo está dañado: un GLB lleva sus datos en un solo bloque binario."
            )
        largos.append(largo)

    for i, vista in enumerate(vistas):
        contexto = f"el bloque de datos {i} (bufferView)"
        buffer = _indice(vista, "buffer", len(buffers), contexto)
        desde = _entero(vista, "byteOffset", contexto, por_defecto=0)
        largo = _entero(vista, "byteLength", contexto, minimo=1)
        if desde + largo > largos[buffer]:
            raise ArchivoInvalido(f"El archivo está dañado: {contexto} se sale del binario.")


def _accessors_draco(mallas):
    """Los accessors de una primitiva con Draco no tienen `bufferView`: sus datos van comprimidos."""
    cubiertos = set()
    for malla in mallas:
        for primitiva in malla.get("primitives", []):
            if _extension_de(primitiva, "KHR_draco_mesh_compression") is None:
                continue
            atributos = primitiva.get("attributes")
            if isinstance(atributos, dict):
                cubiertos.update(v for v in atributos.values() if isinstance(v, int))
            if isinstance(primitiva.get("indices"), int):
                cubiertos.add(primitiva["indices"])
    return cubiertos


def _revisar_accessors(accessors, vistas, mallas):
    """Ningún accessor sin datos (salvo `sparse` o Draco), y un tope a la suma de `count`."""
    draco = _accessors_draco(mallas)
    conteos = []
    for i, accessor in enumerate(accessors):
        contexto = f"el accessor {i}"
        conteos.append(_entero(accessor, "count", contexto, minimo=1))
        if "bufferView" in accessor:
            _indice(accessor, "bufferView", len(vistas), contexto)
        elif "sparse" not in accessor and i not in draco:
            raise ArchivoInvalido(
                f"El archivo está dañado: {contexto} no tiene datos (le falta su bufferView)."
            )
    elementos = sum(conteos)
    if elementos > MAX_ELEMENTOS:
        raise ArchivoInvalido(
            f"El modelo es demasiado grande para procesarlo: {_miles(elementos)} elementos de datos "
            f"(el máximo es {_miles(MAX_ELEMENTOS)})."
        )
    return conteos, elementos


def _triangulos(mallas, conteos):
    """Al menos una malla con vértices, y cuántos triángulos trae (para los avisos del panel)."""
    triangulos, con_vertices = 0, False
    for m, malla in enumerate(mallas):
        primitivas = malla.get("primitives", [])
        for p, primitiva in enumerate(primitivas):
            contexto = f"la parte {p} de la malla {m}"
            atributos = primitiva.get("attributes")
            if not isinstance(atributos, dict):
                raise ArchivoInvalido(f"El JSON del modelo está dañado: {contexto} no tiene atributos.")
            if "POSITION" not in atributos:
                continue
            con_vertices = True
            vertices = conteos[_indice(atributos, "POSITION", len(conteos), contexto)]
            if "indices" in primitiva:
                vertices = conteos[_indice(primitiva, "indices", len(conteos), contexto)]
            modo = _entero(primitiva, "mode", contexto, por_defecto=4)
            if modo == 4:
                triangulos += vertices // 3
            elif modo in (5, 6):
                triangulos += max(vertices - 2, 0)
    if not con_vertices:
        raise ArchivoInvalido("El modelo no tiene ninguna malla con vértices: no hay nada que mostrar.")
    return triangulos


def _revisar_imagenes(fichero, imagenes, vistas, binario):
    """
    Cada textura se abre con Pillow, que solo lee su cabecera: 8192 px de lado o menos, y
    entre todas, `MAX_PIXELES` o menos. Devuelve (píxeles sumados, lado mayor).
    """
    pixeles, lado_mayor = 0, 0
    for i, imagen in enumerate(imagenes):
        numero = i + 1
        if "bufferView" not in imagen or "mimeType" not in imagen:
            raise ArchivoInvalido(f"El archivo está dañado: la textura {numero} no trae sus datos.")
        tipo = imagen["mimeType"]
        if not isinstance(tipo, str) or tipo not in TIPOS_IMAGEN:
            raise ArchivoInvalido(f"La textura {numero} es de un tipo no admitido ({tipo}): usa JPG o PNG.")
        vista = vistas[_indice(imagen, "bufferView", len(vistas), f"la textura {numero}")]
        if vista["buffer"] != 0:
            raise ArchivoInvalido(f"El archivo está dañado: la textura {numero} no trae sus datos.")
        ventana = _Ventana(fichero, binario.inicio + vista.get("byteOffset", 0), vista["byteLength"])
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", Image.DecompressionBombWarning)
                with Image.open(ventana, formats=FORMATOS_PILLOW) as abierta:
                    ancho, alto = abierta.size
        except Image.DecompressionBombError:
            raise ArchivoInvalido(
                f"La textura {numero} es demasiado grande; el máximo es {MAX_LADO_IMAGEN} px por lado."
            ) from None
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, struct.error, EOFError):
            raise ArchivoInvalido(f"La textura {numero} está dañada o no es una imagen.") from None
        if max(ancho, alto) > MAX_LADO_IMAGEN:
            raise ArchivoInvalido(
                f"La textura {numero} mide {_miles(ancho)} × {_miles(alto)} px; el máximo es "
                f"{MAX_LADO_IMAGEN} px por lado."
            )
        pixeles += ancho * alto
        lado_mayor = max(lado_mayor, ancho, alto)
    if pixeles > MAX_PIXELES:
        raise ArchivoInvalido(
            f"Las texturas suman {pixeles // 1_000_000} millones de píxeles; el máximo es "
            f"{MAX_PIXELES // 1_000_000} millones. Exporta el modelo con texturas más pequeñas."
        )
    return pixeles, lado_mayor


def validar_glb(archivo) -> InfoGlb:
    """
    SPEC-026 (S2–S4): revisa que `archivo` sea un GLB 2.0 completo, que no pida archivos
    externos, que sus extensiones obligatorias sean de las que el procesador convierte y que no
    se pase de los topes técnicos. Lanza `ArchivoInvalido` con el motivo en palabras.

    `archivo` puede ser bytes, una ruta o un archivo de Django (el subido o un `FieldFile`).
    No guarda nada.
    """
    with _abrir_binario(archivo) as (fichero, tamano):
        bloques = _bloques_glb(fichero, tamano)
        gltf = _json_glb(fichero, bloques[0])
        binario = bloques[1] if len(bloques) > 1 and bloques[1].tipo == BLOQUE_BIN else None
        try:
            datos = _revisar_gltf(fichero, gltf, binario)
        except (TypeError, AttributeError, KeyError, IndexError):
            # Red de seguridad: un JSON con formas que ninguna revisión de arriba esperaba es un
            # archivo dañado, nunca un error 500.
            logger.exception("SPEC-026: GLB con una estructura inesperada")
            raise ArchivoInvalido("El JSON del modelo está dañado y no se puede leer.") from None
    return InfoGlb(peso=tamano, **datos)


def _revisar_gltf(fichero, gltf, binario):
    buffers = _lista(gltf, "buffers")
    vistas = _lista(gltf, "bufferViews")
    accessors = _lista(gltf, "accessors")
    mallas = _lista(gltf, "meshes")
    imagenes = _lista(gltf, "images")
    nodos = _lista(gltf, "nodes")
    materiales = _lista(gltf, "materials")

    _sin_uri_externa(buffers, imagenes)
    usadas, requeridas = _extensiones(gltf, imagenes)

    for m, malla in enumerate(mallas):
        partes = malla.get("primitives", [])
        if not isinstance(partes, list) or not all(isinstance(p, dict) for p in partes):
            raise ArchivoInvalido(f"El JSON del modelo está dañado: la malla {m} no es válida.")
    primitivas = sum(len(m.get("primitives", [])) for m in mallas)
    _topes(
        nodos=len(nodos), mallas=len(mallas), primitivas=primitivas,
        materiales=len(materiales), imagenes=len(imagenes), accessors=len(accessors),
    )

    _revisar_buffers(buffers, vistas, binario)
    conteos, elementos = _revisar_accessors(accessors, vistas, mallas)
    triangulos = _triangulos(mallas, conteos)
    pixeles, textura_px = _revisar_imagenes(fichero, imagenes, vistas, binario)

    return dict(
        nodos=len(nodos),
        mallas=len(mallas),
        primitivas=primitivas,
        materiales=len(materiales),
        imagenes=len(imagenes),
        accessors=len(accessors),
        elementos=elementos,
        triangulos=triangulos,
        pixeles=pixeles,
        textura_px=textura_px,
        extensiones_usadas=usadas,
        extensiones_requeridas=requeridas,
    )


# --- USDZ --------------------------------------------------------------------


def _ruta_insegura(nombre):
    return (
        "\\" in nombre or "\x00" in nombre or nombre.startswith("/")
        or re.match(r"[A-Za-z]:", nombre) is not None
        or ".." in PurePosixPath(nombre).parts
    )


def _extension(nombre):
    return PurePosixPath(nombre).suffix.lower().removeprefix(".")


def validar_usdz(archivo):
    """
    SPEC-026 (S11): revisa que un USDZ propio esté bien formado según el formato de Apple: un
    zip sin compresión ni cifrado, con rutas relativas limpias, solo tipos de archivo de USD, el
    primero un .usd/.usda/.usdc, y los datos de cada entrada alineados a 64 bytes. No lo abre
    como escena ni lo mide (pregunta 13). Lanza `ArchivoInvalido` con el motivo.
    """
    with _abrir_binario(archivo) as (fichero, tamano):
        try:
            with zipfile.ZipFile(fichero) as paquete:
                entradas = paquete.infolist()
        except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError, EOFError):
            raise ArchivoInvalido("El archivo no es un USDZ: no se pudo abrir como paquete.") from None

        if not entradas:
            raise ArchivoInvalido("El USDZ está vacío.")
        if len(entradas) > USDZ_MAX_ENTRADAS:
            raise ArchivoInvalido(
                f"El USDZ tiene {_miles(len(entradas))} archivos adentro; el máximo es {USDZ_MAX_ENTRADAS}."
            )

        archivos = []
        for entrada in entradas:
            nombre = entrada.orig_filename
            if _ruta_insegura(nombre):
                raise ArchivoInvalido(f"El USDZ tiene una ruta no permitida adentro: «{nombre[:80]}».")
            if entrada.flag_bits & 0x1:
                raise ArchivoInvalido("El USDZ está cifrado; debe ir sin contraseña.")
            if entrada.is_dir():
                continue
            if entrada.compress_type != zipfile.ZIP_STORED:
                raise ArchivoInvalido(
                    "El USDZ está comprimido; el iPhone solo abre los que van sin comprimir. "
                    "Expórtalo de nuevo desde la app o con usdzip."
                )
            if _extension(nombre) not in USDZ_EXTENSIONES:
                raise ArchivoInvalido(f"El USDZ trae un archivo de un tipo no admitido: «{nombre[:80]}».")
            cabecera = _leer(fichero, entrada.header_offset, 30) if entrada.header_offset + 30 <= tamano else b""
            if cabecera[:4] != FIRMA_CABECERA_LOCAL:
                raise ArchivoInvalido("El USDZ está dañado: no se pudo leer uno de sus archivos.")
            largo_nombre, largo_extra = struct.unpack("<HH", cabecera[26:30])
            inicio_datos = entrada.header_offset + 30 + largo_nombre + largo_extra
            if inicio_datos + entrada.compress_size > tamano:
                raise ArchivoInvalido("El USDZ está dañado: uno de sus archivos se sale del paquete.")
            if inicio_datos % USDZ_ALINEACION:
                raise ArchivoInvalido(
                    "El USDZ está mal empaquetado: sus archivos deben ir alineados a 64 bytes. "
                    "Expórtalo de nuevo desde la app o con usdzip."
                )
            archivos.append(entrada)

        if not archivos:
            raise ArchivoInvalido("El USDZ está vacío.")
        primero = min(archivos, key=lambda e: e.header_offset)
        if _extension(primero.orig_filename) not in USDZ_PRIMERO:
            raise ArchivoInvalido(
                "El USDZ está mal empaquetado: su primer archivo debe ser la escena (.usd, .usda o "
                f".usdc), y es «{primero.orig_filename[:80]}»."
            )


# --- Tipos MIME --------------------------------------------------------------


def registrar_tipos_mime():
    """
    SPEC-026 (S19): Django sirve /media con `mimetypes`, que depende de la tabla del sistema
    operativo. Sin estos dos, un servidor sin ellos entregaría el modelo como
    `application/octet-stream` y el visor del iPhone no lo abriría.
    """
    mimetypes.add_type(TIPO_GLB, ".glb")
    mimetypes.add_type(TIPO_USDZ, ".usdz")


# --- Borrado de archivos -----------------------------------------------------


def _objetivo(ruta):
    """(almacén, nombre) de algo que se puede borrar, o None si no es una ruta del sistema."""
    if isinstance(ruta, FieldFile):
        almacen, nombre = ruta.storage, ruta.name
    else:
        almacen, nombre = default_storage, ruta
    if not nombre:
        return None
    nombre = str(nombre)
    patron = RUTA_GENERADA_PENDIENTE if isinstance(almacen, AlmacenPendientes) else RUTA_GENERADA_MEDIOS
    if not patron.fullmatch(nombre):
        logger.warning("SPEC-026: no se borra «%s»: no es una ruta que haya generado el sistema", nombre)
        return None
    return almacen, nombre


def _borrar(objetivos):
    for almacen, nombre in objetivos:
        try:
            almacen.delete(nombre)
        except OSError:
            logger.exception("SPEC-026: no se pudo borrar «%s»; lo recogerá el barrido de huérfanos", nombre)


def borrar_al_confirmar(*rutas):
    """
    SPEC-026 (S18): borra archivos del disco cuando se confirma la transacción en curso; si se
    deshace, los archivos quedan, porque la fila que los nombra también. Fuera de una
    transacción, borra en el acto.

    Cada ruta es un archivo de un campo (`FieldFile`, con su almacén: el pendiente vive fuera
    de MEDIA_ROOT) o una ruta de texto relativa a MEDIA_ROOT (los retirados). Solo se borran
    las rutas que genera el sistema: una ruta ajena se registra y se deja.
    """
    # El nombre y el almacén se toman ahora: al confirmar, el campo puede tener otro archivo.
    objetivos = [objetivo for ruta in rutas if (objetivo := _objetivo(ruta))]
    if objetivos:
        transaction.on_commit(partial(_borrar, objetivos), robust=True)


def borrar_archivos_del_modelo(sender, instance, **kwargs):
    """`post_delete` de `Modelo3D` (conectada en `menu/apps.py`): quitar el modelo o borrar el plato."""
    retirados = [r.get("ruta") for r in instance.retirados or [] if isinstance(r, dict)]
    borrar_al_confirmar(instance.archivo, instance.usdz, instance.pendiente, *retirados)


# --- Procesamiento (etapa 2, ADR-011) ----------------------------------------

MB = 1024 * 1024
CARPETA_MODELOS = "platos/modelos"
# El PATH del subproceso: nada del entorno del servidor llega al optimizador (regla 5).
PATH_PROCESADOR = "/usr/local/bin:/usr/bin:/bin"
# Un trabajo que lleva «procesando» más que el tiempo máximo y este margen quedó abandonado.
MARGEN_ABANDONO_S = 60
INTENTOS_MAXIMOS = 2
UMBRAL_LATIDO_S = 30
BARRIDO_EDAD_S = 60 * 60
STDERR_MAXIMO = 2000
ERROR_MAXIMO = 1000
AVISOS_MAXIMOS = 20
AVISO_MAXIMO = 300
# Lo único que puede traer el archivo servido (S7). Python lo vuelve a mirar en la salida.
EXTENSIONES_DE_SALIDA = frozenset({"KHR_texture_transform"})
MEDIDA_MAXIMA = Decimal("99999.9")  # lo que cabe en un DecimalField(6, 1)
UN_DECIMAL = Decimal("0.1")

PENDIENTE_PERDIDO = "El archivo subido se perdió; súbelo de nuevo."
# Lo que responde la API con un 409 (etapa 3).
SIN_VIGENTE = "Este plato todavía no tiene un modelo listo: sube un archivo .glb y espera a que termine."
TRABAJO_EN_CURSO = "Espera a que termine el proceso del modelo."
# La medida real que puede escribir el administrador, en cm (spec §7; el panel avisa de lo raro).
MEDIDA_MINIMA_CM = Decimal("1")
MEDIDA_MAXIMA_CM = Decimal("200")
INTERRUMPIDO = {
    Modelo3D.OPTIMIZAR: "El proceso se interrumpió dos veces; sube el archivo de nuevo.",
    Modelo3D.ESCALAR: "El proceso se interrumpió dos veces; vuelve a aplicar la medida.",
}
ERROR_INTERNO = (
    "No se pudo procesar el modelo por un error del servidor. Vuelve a intentarlo; si sigue "
    "fallando, avisa a quien administra el servidor."
)


class ErrorProcesamiento(Exception):
    """El trabajo falló. El mensaje va tal cual al administrador (`Modelo3D.error`)."""


class ConflictoModelo(ValueError):
    """
    SPEC-026: lo pedido no se puede hacer con el modelo como está (sin archivo vigente, o con un
    trabajo en curso). La API responde 409 con el mensaje tal cual.
    """


class TrabajoInterrumpido(Exception):
    """
    El optimizador murió porque se detuvo el procesador (SIGTERM, Ctrl-C). No es culpa del
    archivo: la fila se deja «procesando» y `devolver_abandonados` la retoma (S15).
    """


@dataclass(frozen=True)
class Resultado:
    """Lo que dejó un trabajo que salió bien, ya revisado en Python."""

    medidas: dict
    avisos: list
    info: InfoGlb


# --- Detención del procesador ------------------------------------------------

_detencion = threading.Event()


def pedir_detencion():
    """El bucle termina el trabajo en curso y sale (SIGTERM o Ctrl-C)."""
    _detencion.set()


def detencion_pedida():
    return _detencion.is_set()


def reanudar():
    _detencion.clear()


def esperar(segundos):
    """Duerme hasta `segundos`, o menos si se pide la detención. True si se pidió."""
    return _detencion.wait(segundos)


# --- Node ------------------------------------------------------------------------


def binario_node():
    """
    La ruta absoluta de Node (`MODELO_3D_NODE`), buscada con el PATH de este proceso, o None
    si no está. El subproceso corre con un PATH reducido: en este PC, ahí `node` sería otro
    (/usr/bin/node v22, no el v24 de ~/.local/bin con el que se hizo `npm ci`).
    """
    ruta = shutil.which(str(settings.MODELO_3D_NODE))
    return os.path.abspath(ruta) if ruta else None


def _duracion(segundos):
    if segundos >= 60 and segundos % 60 == 0:
        minutos = segundos // 60
        return f"{minutos} minuto{'s' if minutos != 1 else ''}"
    return f"{segundos} segundo{'s' if segundos != 1 else ''}"


def _ultima_linea_json(texto):
    lineas = [linea for linea in (texto or "").splitlines() if linea.strip()]
    if not lineas:
        return None
    try:
        respuesta = json.loads(lineas[-1])
    except ValueError:
        return None
    return respuesta if isinstance(respuesta, dict) else None


def ejecutar_procesador(argumentos, *, carpeta=None) -> dict:
    """
    SPEC-026 (regla 5): corre `procesar-modelo.mjs` en un proceso aparte, con lista de
    argumentos y nunca con shell, con un entorno mínimo y con tiempo máximo. El tope del heap va
    en NODE_OPTIONS; el de la memoria real lo pone el servicio en producción (MemoryMax).
    Devuelve la respuesta del contrato o lanza `ErrorProcesamiento` con el motivo en palabras.

    `carpeta` es el directorio de trabajo (y HOME) del subproceso; sin ella, uno temporal.
    """
    node = binario_node()
    if node is None:
        raise ErrorProcesamiento("No se encontró Node en el servidor: avisa a quien administra el servidor.")
    with ExitStack() as pila:
        if carpeta is None:
            carpeta = pila.enter_context(
                tempfile.TemporaryDirectory(prefix="spec026-", dir=settings.FILE_UPLOAD_TEMP_DIR))
        carpeta = os.fspath(carpeta)
        try:
            proceso = subprocess.run(
                [node, os.fspath(settings.MODELO_3D_SCRIPT), *map(str, argumentos)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=settings.MODELO_3D_TIEMPO_MAXIMO_S, check=False, cwd=carpeta,
                env={
                    "PATH": PATH_PROCESADOR,
                    "HOME": carpeta,
                    "NODE_OPTIONS": f"--max-old-space-size={settings.MODELO_3D_MEMORIA_MB}",
                },
                # Fuera del grupo de la terminal: un Ctrl-C al procesador no mata al trabajo a
                # medias, que termina antes de salir.
                start_new_session=True,
            )
        except subprocess.TimeoutExpired:
            raise ErrorProcesamiento(
                f"El proceso tardó más de {_duracion(settings.MODELO_3D_TIEMPO_MAXIMO_S)}: el modelo es "
                "demasiado pesado. Exporta el escaneo con menos detalle."
            ) from None
        except OSError:
            logger.exception("SPEC-026: no se pudo ejecutar %s %s", node, settings.MODELO_3D_SCRIPT)
            raise ErrorProcesamiento(
                "No se pudo ejecutar el procesador de modelos en el servidor: avisa a quien administra el "
                "servidor."
            ) from None

    respuesta = _ultima_linea_json(proceso.stdout)
    if respuesta is not None and proceso.returncode == 0 and respuesta.get("ok") is True:
        return respuesta
    error = respuesta.get("error") if respuesta is not None and respuesta.get("ok") is False else None
    if isinstance(error, str) and error.strip():
        raise ErrorProcesamiento(error.strip()[:ERROR_MAXIMO])
    logger.error(
        "SPEC-026: el procesador terminó con el código %s sin una respuesta válida. stderr: %s",
        proceso.returncode, (proceso.stderr or "")[-STDERR_MAXIMO:],
    )
    if proceso.returncode < 0:
        if detencion_pedida():
            raise TrabajoInterrumpido()
        raise ErrorProcesamiento(
            "El proceso se detuvo antes de terminar, posiblemente por falta de memoria: el modelo es "
            "demasiado pesado. Exporta el escaneo con menos detalle."
        )
    raise ErrorProcesamiento("El procesador falló sin dar un motivo: avisa a quien administra el servidor.")


# --- Lo que hace la API (etapa 3) -----------------------------------------------


def mensaje_de_peso(cantidad_bytes, maximo_mb):
    """El 413 de la API (S5), en palabras, con un decimal. Nunca dice «pesa 100,0; el máximo es 100»."""
    megas = max(round(cantidad_bytes / MB, 1), maximo_mb + 0.1)
    return f"El archivo pesa {f'{megas:.1f}'.replace('.', ',')} MB; el máximo es {maximo_mb} MB."


def _retirar(fila, *nombres):
    """
    Los archivos reemplazados pasan a «retirados» y se siguen sirviendo durante la gracia
    (regla 16): un menú abierto conserva su dirección hasta el siguiente refresco.
    """
    hasta = (timezone.now() + timedelta(seconds=settings.MODELO_3D_GRACIA_S)).isoformat()
    fila.retirados = [*(fila.retirados or []), *({"ruta": nombre, "hasta": hasta} for nombre in nombres if nombre)]


def nombre_para_mostrar(nombre):
    """El nombre del archivo subido, solo para mostrarlo (S6): sin carpetas ni caracteres de control."""
    limpio = PurePosixPath(str(nombre or "").replace("\\", "/")).name
    return re.sub(r"[\x00-\x1f\x7f]", "", limpio).strip()[:120]


def encolar_archivo_nuevo(plato, archivo, usuario=None):
    """
    SPEC-026 (D23): encola la optimización de un GLB recién subido y ya revisado con
    `validar_glb`. Crea el modelo si el plato no tenía. NO toca `archivo`, `usdz`, `publicado`
    ni las medidas: el cliente sigue viendo el vigente hasta que el nuevo quede listo. Si
    quedaba otro pendiente, se borra al confirmar: dos subidas seguidas dejan un solo archivo en
    espera (S24). El trabajo nuevo descarta el resultado de uno en curso (S14).

    Lo que responde la API antes (permisos, peso, promoción) va en la vista.
    """
    guardado = None
    try:
        with transaction.atomic():
            modelo = Modelo3D.objects.select_for_update().filter(pk=plato.pk).first() or Modelo3D(plato=plato)
            if modelo.pendiente.name:
                borrar_al_confirmar(modelo.pendiente)
            nombre = getattr(archivo, "name", None) or "modelo.glb"
            modelo.pendiente.save(nombre, archivo, save=False)
            guardado = modelo.pendiente.name
            modelo.nombre_original = nombre_para_mostrar(nombre)
            modelo.estado, modelo.tarea = Modelo3D.PENDIENTE, Modelo3D.OPTIMIZAR
            modelo.trabajo, modelo.intentos, modelo.procesando_desde, modelo.error = uuid4(), 0, None, ""
            modelo.cambiado_por, modelo.cambiado_en = usuario, timezone.now()
            modelo.save()
    except Exception:
        if guardado:
            almacen_privado().delete(guardado)
        raise
    return modelo


def encolar_reescalado(modelo, eje, cm, usuario=None):
    """
    SPEC-026 (S9): encola el reescalado del archivo vigente a la medida real de un eje. El
    vigente y su publicación no cambian hasta que el nuevo quede listo (pregunta 19). Sin
    archivo vigente o con un trabajo en curso lanza `ConflictoModelo` (la API responde 409).
    """
    with transaction.atomic():
        fila = Modelo3D.objects.select_for_update().filter(pk=modelo.pk).first()
        if fila is None or not fila.archivo.name:
            raise ConflictoModelo(SIN_VIGENTE)
        if fila.en_curso:
            raise ConflictoModelo(TRABAJO_EN_CURSO)
        fila.medida_eje = eje
        fila.medida_cm = Decimal(str(cm)).quantize(UN_DECIMAL, rounding=ROUND_HALF_UP)
        fila.estado, fila.tarea = Modelo3D.PENDIENTE, Modelo3D.ESCALAR
        fila.trabajo, fila.intentos, fila.procesando_desde, fila.error = uuid4(), 0, None, ""
        fila.cambiado_por, fila.cambiado_en = usuario, timezone.now()
        fila.save()
    return fila


def cambiar_publicacion(plato, publicado, usuario=None):
    """
    SPEC-026 (§9.1, P5): «Publicar en AR». Encenderlo exige un archivo vigente, cualquiera sea
    el estado del último trabajo; apagarlo se permite siempre. La vista y la restricción
    `modelo_3d_publicado_tiene_archivo` dicen lo mismo, así que el error de la base nunca llega
    al administrador. Devuelve el modelo, o None si el plato no tiene (apagar no tiene qué hacer).
    """
    with transaction.atomic():
        fila = Modelo3D.objects.select_for_update().filter(pk=plato.pk).first()
        if publicado and (fila is None or not fila.archivo.name):
            raise ConflictoModelo(SIN_VIGENTE)
        if fila is not None and fila.publicado != publicado:
            fila.publicado = publicado
            fila.cambiado_por, fila.cambiado_en = usuario, timezone.now()
            fila.save(update_fields=["publicado", "cambiado_por", "cambiado_en"])
    return fila


def quitar_modelo(plato):
    """
    SPEC-026 (§9.3, S18): quita el modelo del plato. Sus archivos (vigente, USDZ, pendiente y
    retirados) se borran al confirmar, con la señal `post_delete`. La fila se lee bloqueada:
    así la señal ve los archivos de ese momento, aunque el procesador acabe de aplicar uno.
    Un trabajo en curso descarta su resultado al terminar (S14). Devuelve True si había modelo.
    """
    with transaction.atomic():
        fila = Modelo3D.objects.select_for_update().filter(pk=plato.pk).first()
        if fila is None:
            return False
        fila.delete()
    return True


def guardar_usdz_propio(plato, archivo, usuario=None):
    """
    SPEC-026 (§8): guarda el USDZ propio, ya revisado con `validar_usdz`, con un nombre
    generado. Solo con un GLB vigente y sin un trabajo en curso: el USDZ va atado a ese GLB, y
    uno nuevo lo quitará al quedar listo (S10). El anterior pasa a «retirados». Si la
    transacción falla, el archivo recién escrito se borra.
    """
    guardado = None
    try:
        with transaction.atomic():
            fila = Modelo3D.objects.select_for_update().filter(pk=plato.pk).first()
            if fila is None or not fila.archivo.name:
                raise ConflictoModelo(SIN_VIGENTE)
            if fila.en_curso:
                raise ConflictoModelo(TRABAJO_EN_CURSO)
            anterior = fila.usdz.name
            fila.usdz.save(getattr(archivo, "name", None) or "modelo.usdz", archivo, save=False)
            guardado = fila.usdz.name
            _retirar(fila, anterior)
            fila.cambiado_por, fila.cambiado_en = usuario, timezone.now()
            fila.save(update_fields=["usdz", "retirados", "cambiado_por", "cambiado_en"])
    except Exception:
        if guardado:
            default_storage.delete(guardado)
        raise
    return fila


def quitar_usdz_propio(plato, usuario=None):
    """
    SPEC-026 (§8): quita el USDZ propio; el iPhone vuelve al que genera el visor. El archivo
    pasa a «retirados» (regla 16). Se permite siempre, también con un trabajo en curso.
    Devuelve el modelo, o None si el plato no tiene.
    """
    with transaction.atomic():
        fila = Modelo3D.objects.select_for_update().filter(pk=plato.pk).first()
        if fila is None or not fila.usdz.name:
            return fila
        _retirar(fila, fila.usdz.name)
        fila.usdz = ""
        fila.cambiado_por, fila.cambiado_en = usuario, timezone.now()
        fila.save(update_fields=["usdz", "retirados", "cambiado_por", "cambiado_en"])
    return fila


# --- La cola -------------------------------------------------------------------


def _existe(campo):
    return bool(campo.name) and campo.storage.exists(campo.name)


def reclamar_siguiente(plato_id=None):
    """
    Toma el trabajo más viejo de la cola y lo marca «procesando», en una transacción corta: el
    trabajo corre FUERA de ella. `skip_locked` deja pasar una fila que otro tiene tomada.

    Si es una optimización y su archivo ya no existe (un respaldo restaurado no trae
    `privado/`), la fila pasa a error con «El archivo subido se perdió…» y sigue con la
    siguiente (S24). Devuelve el modelo, o None si no hay nada.
    """
    while True:
        with transaction.atomic():
            cola = Modelo3D.objects.select_for_update(skip_locked=True).filter(estado=Modelo3D.PENDIENTE)
            if plato_id is not None:
                cola = cola.filter(pk=plato_id)
            modelo = cola.order_by("creado_en").first()
            if modelo is None:
                return None
            if modelo.tarea != Modelo3D.OPTIMIZAR or _existe(modelo.pendiente):
                modelo.estado, modelo.procesando_desde = Modelo3D.PROCESANDO, timezone.now()
                modelo.intentos += 1
                modelo.save(update_fields=["estado", "procesando_desde", "intentos"])
                return modelo
            logger.warning("SPEC-026: el archivo subido del plato %s no está en el disco", modelo.pk)
            modelo.estado, modelo.tarea, modelo.error = Modelo3D.ERROR, "", PENDIENTE_PERDIDO
            modelo.pendiente, modelo.procesando_desde = "", None
            modelo.save(update_fields=["estado", "tarea", "error", "pendiente", "procesando_desde"])


def _argumentos(modelo, salida):
    if modelo.tarea == Modelo3D.OPTIMIZAR:
        if not _existe(modelo.pendiente):
            raise ErrorProcesamiento(PENDIENTE_PERDIDO)
        return [
            "optimizar", "--entrada", modelo.pendiente.path, "--salida", salida,
            "--triangulos", settings.MODELO_3D_TRIANGULOS, "--textura", settings.MODELO_3D_TEXTURA_PX,
            "--peso-objetivo", settings.MODELO_3D_PESO_OBJETIVO_MB * MB,
            "--peso-maximo", settings.MODELO_3D_PESO_SALIDA_MAXIMO_MB * MB,
        ]
    if not _existe(modelo.archivo):
        raise ErrorProcesamiento("El archivo del modelo ya no está en el servidor; súbelo de nuevo.")
    return [
        "escalar", "--entrada", modelo.archivo.path, "--salida", salida,
        "--eje", modelo.medida_eje, "--cm", modelo.medida_cm,
    ]


def _revisar_salida(ruta, tarea):
    """
    La salida pasa otra vez por `validar_glb`, por el tope de peso y por el perfil de S7 antes
    de guardarse: lo que escribió otro programa no se sirve sin mirarlo.
    """
    if not ruta.is_file():
        raise ErrorProcesamiento("El procesador no dejó el archivo optimizado: avisa a quien administra el servidor.")
    peso, maximo = ruta.stat().st_size, settings.MODELO_3D_PESO_SALIDA_MAXIMO_MB * MB
    if peso > maximo:
        raise ErrorProcesamiento(
            f"El modelo optimizado pesa {_megas(peso)} MB; el máximo es {settings.MODELO_3D_PESO_SALIDA_MAXIMO_MB} MB. "
            "Exporta el escaneo con menos detalle o texturas más pequeñas."
        )
    try:
        info = validar_glb(ruta)
    except ArchivoInvalido as error:
        raise ErrorProcesamiento(f"El archivo optimizado salió dañado: {error}") from None
    sobrantes = sorted(set(info.extensiones_usadas) - EXTENSIONES_DE_SALIDA)
    if sobrantes:
        raise ErrorProcesamiento(
            f"El archivo optimizado trae extensiones que no todos los visores entienden ({', '.join(sobrantes)}): "
            "avisa a quien administra el servidor."
        )
    if tarea == Modelo3D.OPTIMIZAR and info.triangulos > settings.MODELO_3D_TRIANGULOS * 1.1:
        raise ErrorProcesamiento(
            f"El modelo optimizado quedó con {_miles(info.triangulos)} triángulos; el máximo es "
            f"{_miles(settings.MODELO_3D_TRIANGULOS)}. Exporta el escaneo con menos detalle."
        )
    return info


def _medidas(respuesta):
    """Las medidas del contrato, en cm con un decimal (ancho = X, fondo = Z, alto = Y)."""
    medidas = respuesta.get("medidas_cm")
    if not isinstance(medidas, dict):
        raise ErrorProcesamiento("El procesador no informó las medidas del modelo: avisa a quien administra el servidor.")
    resultado = {}
    for eje in (Modelo3D.ANCHO, Modelo3D.FONDO, Modelo3D.ALTO):
        valor = medidas.get(eje)
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor < 0:
            raise ErrorProcesamiento("El procesador informó medidas que no son válidas: avisa a quien administra el servidor.")
        cm = Decimal(str(valor)).quantize(UN_DECIMAL, rounding=ROUND_HALF_UP)
        if cm > MEDIDA_MAXIMA:
            raise ErrorProcesamiento(
                f"El modelo mide {_miles(int(cm))} cm de {eje}: revisa que la app lo exportó en metros."
            )
        resultado[eje] = cm
    if not any(resultado.values()):
        raise ErrorProcesamiento("El modelo no mide nada: está vacío. Vuelve a exportarlo desde la app.")
    return resultado


def _avisos(respuesta):
    avisos = respuesta.get("avisos")
    if not isinstance(avisos, list):
        return []
    return [a.strip()[:AVISO_MAXIMO] for a in avisos if isinstance(a, str) and a.strip()][:AVISOS_MAXIMOS]


def _texto_medidas(medidas):
    return " × ".join(str(medidas[eje]).replace(".", ",") for eje in (Modelo3D.ANCHO, Modelo3D.FONDO, Modelo3D.ALTO))


def procesar(modelo):
    """
    SPEC-026: corre el trabajo recién reclamado, fuera de toda transacción, y aplica el
    resultado. Un fallo del trabajo nunca se propaga: el modelo queda en «error» con el motivo,
    y el vigente y su publicación siguen como estaban (S13). La salida temporal se borra
    siempre, se aplique o se descarte (S14). Devuelve True si el modelo quedó listo.
    """
    inicio = time.monotonic()
    logger.info(
        "SPEC-026: %s el modelo del plato %s (intento %s)",
        "optimizando" if modelo.tarea == Modelo3D.OPTIMIZAR else "reescalando", modelo.pk, modelo.intentos,
    )
    try:
        with tempfile.TemporaryDirectory(prefix="spec026-", dir=settings.FILE_UPLOAD_TEMP_DIR) as carpeta:
            salida = Path(carpeta) / "salida.glb"
            respuesta = ejecutar_procesador(_argumentos(modelo, salida), carpeta=carpeta)
            resultado = Resultado(
                medidas=_medidas(respuesta), avisos=_avisos(respuesta), info=_revisar_salida(salida, modelo.tarea),
            )
            aplicado = aplicar_resultado(modelo, salida, resultado)
    except TrabajoInterrumpido:
        logger.warning("SPEC-026: el trabajo del plato %s se interrumpió al detener el procesador; se retomará", modelo.pk)
        return False
    except ErrorProcesamiento as error:
        registrar_error(modelo, str(error))
        return False
    except Exception:
        logger.exception("SPEC-026: error inesperado al procesar el modelo del plato %s", modelo.pk)
        registrar_error(modelo, ERROR_INTERNO)
        return False
    if aplicado:
        logger.info(
            "SPEC-026: plato %s listo en %s s: %s cm · %s triángulos · %s MB",
            modelo.pk, f"{time.monotonic() - inicio:.1f}".replace(".", ","), _texto_medidas(resultado.medidas),
            _miles(resultado.info.triangulos), _megas(resultado.info.peso),
        )
    return aplicado


def _descartar_pendiente_viejo(modelo, fila):
    """El archivo subido de un trabajo descartado, si la fila ya espera otro, sobra (S24)."""
    if modelo.tarea == Modelo3D.OPTIMIZAR and modelo.pendiente.name and modelo.pendiente.name != fila.pendiente.name:
        borrar_al_confirmar(modelo.pendiente)


def aplicar_resultado(modelo, salida, resultado):
    """
    SPEC-026: el archivo nuevo pasa a vigente, en una transacción corta que bloquea la fila.

    - Si la fila ya no existe (se quitó el modelo o se borró el plato), o su trabajo cambió
      (otra subida u otra medida), el resultado se descarta (S14).
    - El vigente anterior y el USDZ propio pasan a «retirados» y se siguen sirviendo durante la
      gracia (regla 16, S10, S21).
    - Un archivo nuevo queda sin publicar, para revisarlo antes (S12); reescalar no cambia la
      publicación (pregunta 19). Con `on_commit` se borra el pendiente (S6).

    Si la transacción falla, el archivo recién escrito se borra. Devuelve True si se aplicó.
    """
    nuevo = None
    try:
        with transaction.atomic():
            fila = Modelo3D.objects.select_for_update().filter(pk=modelo.pk).first()
            if fila is None:
                logger.info("SPEC-026: el modelo del plato %s se quitó mientras se procesaba; se descarta", modelo.pk)
                return False
            if fila.trabajo != modelo.trabajo:
                logger.info("SPEC-026: llegó otro trabajo para el plato %s; el resultado viejo se descarta", modelo.pk)
                _descartar_pendiente_viejo(modelo, fila)
                return False

            retirar = (fila.archivo.name, fila.usdz.name)
            with salida.open("rb") as archivo:
                fila.archivo.save(salida.name, File(archivo), save=False)
            nuevo = fila.archivo.name
            _retirar(fila, *retirar)
            fila.usdz = ""
            if fila.tarea == Modelo3D.OPTIMIZAR:
                fila.publicado = False
                # La corrección de medida era del archivo anterior.
                fila.medida_eje, fila.medida_cm = "", None
                borrar_al_confirmar(fila.pendiente)
                fila.pendiente = ""
            medidas, info = resultado.medidas, resultado.info
            fila.ancho_cm, fila.fondo_cm, fila.alto_cm = medidas["ancho"], medidas["fondo"], medidas["alto"]
            fila.triangulos, fila.peso, fila.textura_px = info.triangulos, info.peso, info.textura_px or None
            fila.avisos = resultado.avisos
            fila.estado, fila.tarea, fila.error, fila.procesando_desde = Modelo3D.LISTO, "", "", None
            fila.save()
    except Exception:
        if nuevo:
            default_storage.delete(nuevo)
        raise
    return True


def registrar_error(modelo, mensaje):
    """
    SPEC-026: el último trabajo queda en «error» con el motivo (S13). El archivo vigente y su
    publicación no se tocan, y el pendiente se borra al confirmar (S24). Un trabajo viejo no
    pisa al nuevo (S14). Devuelve True si se registró.
    """
    with transaction.atomic():
        fila = Modelo3D.objects.select_for_update().filter(pk=modelo.pk).first()
        if fila is None:
            return False
        if fila.trabajo != modelo.trabajo:
            _descartar_pendiente_viejo(modelo, fila)
            return False
        borrar_al_confirmar(fila.pendiente)
        fila.pendiente = ""
        fila.estado, fila.tarea, fila.error, fila.procesando_desde = Modelo3D.ERROR, "", mensaje[:ERROR_MAXIMO], None
        fila.save(update_fields=["pendiente", "estado", "tarea", "error", "procesando_desde"])
    logger.warning("SPEC-026: el modelo del plato %s quedó en error: %s", modelo.pk, mensaje)
    return True


def devolver_abandonados():
    """
    SPEC-026 (S15): un trabajo «procesando» desde hace más que el tiempo máximo y un margen
    quedó así porque el proceso murió. Vuelve a la cola una vez; la segunda, queda en error.
    Devuelve (devueltos, fallidos).
    """
    limite = timezone.now() - timedelta(seconds=settings.MODELO_3D_TIEMPO_MAXIMO_S + MARGEN_ABANDONO_S)
    devueltos = fallidos = 0
    with transaction.atomic():
        filas = Modelo3D.objects.select_for_update(skip_locked=True).filter(
            Q(procesando_desde__lt=limite) | Q(procesando_desde__isnull=True), estado=Modelo3D.PROCESANDO,
        )
        for fila in filas:
            if fila.intentos < INTENTOS_MAXIMOS:
                fila.estado, fila.procesando_desde = Modelo3D.PENDIENTE, None
                fila.save(update_fields=["estado", "procesando_desde"])
                devueltos += 1
                logger.warning("SPEC-026: el trabajo del plato %s quedó abandonado; vuelve a la cola", fila.pk)
                continue
            mensaje = INTERRUMPIDO.get(fila.tarea, INTERRUMPIDO[Modelo3D.OPTIMIZAR])
            borrar_al_confirmar(fila.pendiente)
            fila.pendiente = ""
            fila.estado, fila.tarea, fila.error, fila.procesando_desde = Modelo3D.ERROR, "", mensaje, None
            fila.save(update_fields=["pendiente", "estado", "tarea", "error", "procesando_desde"])
            fallidos += 1
            logger.warning("SPEC-026: el trabajo del plato %s se interrumpió dos veces; queda en error", fila.pk)
    return devueltos, fallidos


def _vencido(retirado, ahora):
    if not isinstance(retirado, dict):
        return True
    try:
        hasta = datetime.fromisoformat(str(retirado.get("hasta")))
    except ValueError:
        return True
    if timezone.is_naive(hasta):
        hasta = timezone.make_aware(hasta)
    return hasta <= ahora


def retirar_vencidos(ahora=None):
    """
    SPEC-026 (S21): borra los archivos retirados cuya gracia ya pasó y los quita de la lista.
    Devuelve cuántos retiró.
    """
    ahora = ahora or timezone.now()
    retirados = 0
    with transaction.atomic():
        for fila in Modelo3D.objects.select_for_update(skip_locked=True).exclude(retirados=[]):
            quedan, vencidos = [], []
            for retirado in fila.retirados or []:
                (vencidos if _vencido(retirado, ahora) else quedan).append(retirado)
            if not vencidos:
                continue
            fila.retirados = quedan
            fila.save(update_fields=["retirados"])
            borrar_al_confirmar(*[r.get("ruta") for r in vencidos if isinstance(r, dict) and r.get("ruta")])
            retirados += len(vencidos)
    return retirados


def _referenciados():
    """Los nombres que nombra alguna fila: (en MEDIA_ROOT, en los pendientes)."""
    medios, pendientes = set(), set()
    for archivo, usdz, pendiente, retirados in Modelo3D.objects.values_list("archivo", "usdz", "pendiente", "retirados"):
        medios.update(nombre for nombre in (archivo, usdz) if nombre)
        if pendiente:
            pendientes.add(pendiente)
        medios.update(r["ruta"] for r in retirados or [] if isinstance(r, dict) and isinstance(r.get("ruta"), str))
    return medios, pendientes


def barrer_huerfanos(edad_s=BARRIDO_EDAD_S):
    """
    SPEC-026: borra de los pendientes y de media/platos/modelos/ los archivos que ninguna fila
    nombra (archivo, USDZ, pendiente o retirados) y que tienen más de una hora: lo que dejó un
    proceso que murió a mitad, o un borrado que falló. Solo nombres que genera el sistema.
    Devuelve cuántos borró.
    """
    limite = time.time() - edad_s
    lugares = (
        (Path(settings.MODELO_3D_PENDIENTES_ROOT), "", RUTA_GENERADA_PENDIENTE, False),
        (Path(settings.MEDIA_ROOT) / CARPETA_MODELOS, f"{CARPETA_MODELOS}/", RUTA_GENERADA_MEDIOS, True),
    )
    candidatos = []
    for carpeta, prefijo, patron, en_medios in lugares:
        if not carpeta.is_dir():
            continue
        for ruta in carpeta.iterdir():
            nombre = f"{prefijo}{ruta.name}"
            if (patron.fullmatch(nombre) and ruta.is_file() and not ruta.is_symlink()
                    and ruta.stat().st_mtime < limite):
                candidatos.append((ruta, nombre, en_medios))
    if not candidatos:
        return 0
    medios, pendientes = _referenciados()
    borrados = 0
    for ruta, nombre, en_medios in candidatos:
        if nombre in (medios if en_medios else pendientes):
            continue
        try:
            ruta.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            logger.exception("SPEC-026: no se pudo borrar el huérfano «%s»", nombre)
            continue
        borrados += 1
        logger.info("SPEC-026: se borró el archivo huérfano «%s»", nombre)
    return borrados


# --- Latido y candado -----------------------------------------------------------


def tocar_latido():
    """El bucle del procesador toca este archivo en cada vuelta (D25)."""
    ruta = Path(settings.MODELO_3D_LATIDO)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.touch()


def procesador_activo():
    """
    SPEC-026 (S23): el latido tiene menos de 30 s (o de 3 × el intervalo, si es mayor). El
    procesador sigue latiendo mientras corre un trabajo (`latiendo`), así que un procesador
    detenido se nota en 30 s aunque se haya caído a mitad de un trabajo.
    """
    umbral = max(UMBRAL_LATIDO_S, 3 * settings.MODELO_3D_INTERVALO_S)
    try:
        edad = time.time() - Path(settings.MODELO_3D_LATIDO).stat().st_mtime
    except OSError:
        return False
    return edad < umbral


@contextmanager
def latiendo():
    """Mientras corre un trabajo, un hilo sigue tocando el latido (el bucle está ocupado)."""
    intervalo = max(1, min(settings.MODELO_3D_INTERVALO_S, UMBRAL_LATIDO_S // 3))
    fin = threading.Event()

    def latir():
        while not fin.wait(intervalo):
            try:
                tocar_latido()
            except OSError:
                logger.exception("SPEC-026: no se pudo tocar el latido")

    hilo = threading.Thread(target=latir, name="spec026-latido", daemon=True)
    hilo.start()
    try:
        yield
    finally:
        fin.set()
        hilo.join()


@contextmanager
def candado(ruta):
    """
    Candado de archivo (`flock`) para procesar de a uno: en un VPS con varias instancias,
    `MODELO_3D_CANDADO` apunta a uno común. Da True si este procesador tiene el turno.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(ruta, os.O_RDWR | os.O_CREAT, 0o660)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            tengo_turno = False
        else:
            tengo_turno = True
        try:
            yield tengo_turno
        finally:
            if tengo_turno:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)

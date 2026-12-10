"""
SPEC-026: GLB y USDZ de prueba armados en memoria, sin archivos binarios en el repositorio.

Lo mínimo para ejercitar la revisión de `menu/modelos_3d.py`: un triángulo con su `POSITION`,
texturas PNG reales o solo con la cabecera (para declarar tamaños enormes sin gastar memoria),
y piezas sueltas para armar contenedores rotos a propósito.
"""

import io
import json
import struct
import zipfile
import zlib

from PIL import Image

FIRMA_GLB = 0x46546C67
BLOQUE_JSON = 0x4E4F534A
BLOQUE_BIN = 0x004E4942

# Cabecera de un USDC binario. El validador no la lee: basta con que el archivo exista.
USDC_FALSO = b"PXR-USDC" + bytes(56)


# --- GLB ---------------------------------------------------------------------


def alinear(datos, relleno=b"\x00"):
    return bytes(datos) + relleno * (-len(datos) % 4)


def bloque(tipo, datos):
    """Un bloque tal cual: `datos` ya alineados (o no, si la prueba lo quiere roto)."""
    return struct.pack("<II", len(datos), tipo) + bytes(datos)


def bloque_json(gltf):
    crudo = gltf if isinstance(gltf, bytes) else json.dumps(gltf).encode("utf-8")
    return bloque(BLOQUE_JSON, alinear(crudo, b" "))


def bloque_bin(binario):
    return bloque(BLOQUE_BIN, alinear(binario))


def ensamblar(bloques, *, firma=FIRMA_GLB, version=2, longitud=None):
    cuerpo = b"".join(bloques)
    total = 12 + len(cuerpo) if longitud is None else longitud
    return struct.pack("<III", firma, version, total) + cuerpo


def triangulo():
    """(gltf, binario) de un triángulo de 1 m con su `POSITION`: el GLB válido más chico."""
    posiciones = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    gltf = {
        "asset": {"version": "2.0", "generator": "pruebas SPEC-026"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{
            "bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
            "min": [0, 0, 0], "max": [1, 1, 0],
        }],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(posiciones)}],
        "buffers": [{"byteLength": len(posiciones)}],
    }
    return gltf, bytearray(posiciones)


# Las seis caras de una caja: normal y los dos ejes que la recorren.
CARAS = (
    ((1, 0, 0), (0, 0, -1), (0, 1, 0)),
    ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    ((0, -1, 0), (1, 0, 0), (0, 0, 1)),
    ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
)


def caja(x=0.2, y=0.1, z=0.3):
    """
    (gltf, binario) de una caja de `x` × `y` × `z` METROS, centrada en el origen, con normales
    e índices: lo que el procesador de verdad acepta y mide (S8, `Spec026ProcesadorReal`).
    """
    mitad = (x / 2, y / 2, z / 2)
    posiciones, normales, indices = [], [], []
    for n, u, v in CARAS:
        base = len(posiciones) // 3
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            posiciones.extend((n[i] + su * u[i] + sv * v[i]) * mitad[i] for i in range(3))
            normales.extend(n)
        indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))
    datos_posiciones = struct.pack(f"<{len(posiciones)}f", *posiciones)
    datos_normales = struct.pack(f"<{len(normales)}f", *normales)
    datos_indices = struct.pack(f"<{len(indices)}H", *indices)
    binario = bytearray(datos_posiciones + datos_normales + datos_indices)
    vertices = len(posiciones) // 3
    gltf = {
        "asset": {"version": "2.0", "generator": "pruebas SPEC-026"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": vertices, "type": "VEC3",
             "min": [-m for m in mitad], "max": list(mitad)},
            {"bufferView": 1, "componentType": 5126, "count": vertices, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(datos_posiciones), "target": 34962},
            {"buffer": 0, "byteOffset": len(datos_posiciones), "byteLength": len(datos_normales), "target": 34962},
            {"buffer": 0, "byteOffset": len(datos_posiciones) + len(datos_normales),
             "byteLength": len(datos_indices), "target": 34963},
        ],
        "buffers": [{"byteLength": len(binario)}],
    }
    return gltf, binario


def glb_falso(modo="ok", medidas=None):
    """
    Un GLB para `procesador_falso.py`: el modo (ok, error, lento, basura, mudo, entorno) y las
    medidas que debe informar viajan en `asset.extras`.
    """
    gltf, binario = triangulo()
    gltf["asset"]["extras"] = {"procesador_falso_modo": modo, **({"medidas_cm": medidas} if medidas else {})}
    return glb(gltf, binario)


def agregar_imagen(gltf, binario, datos, tipo="image/png"):
    """Agrega una textura embebida al binario y al JSON. Devuelve su índice."""
    binario.extend(b"\x00" * (-len(binario) % 4))
    gltf.setdefault("bufferViews", []).append(
        {"buffer": 0, "byteOffset": len(binario), "byteLength": len(datos)})
    binario.extend(datos)
    gltf["buffers"][0]["byteLength"] = len(binario)
    gltf.setdefault("images", []).append(
        {"bufferView": len(gltf["bufferViews"]) - 1, "mimeType": tipo})
    return len(gltf["images"]) - 1


def glb(gltf=None, binario=None, *, extra=()):
    """Un GLB completo. Sin argumentos, el triángulo. `extra`: bloques (tipo, datos) al final."""
    if gltf is None:
        gltf, binario = triangulo()
    bloques = [bloque_json(gltf)]
    if binario is not None:
        bloques.append(bloque_bin(binario))
    bloques.extend(bloque(tipo, alinear(datos)) for tipo, datos in extra)
    return ensamblar(bloques)


def png(ancho=4, alto=4):
    """Un PNG de verdad, hecho con Pillow."""
    salida = io.BytesIO()
    Image.new("RGB", (ancho, alto), (200, 120, 40)).save(salida, format="PNG")
    return salida.getvalue()


def png_cabecera(ancho, alto):
    """
    Un PNG que solo trae la cabecera: declara `ancho` × `alto` sin los píxeles. Pillow lo abre
    (solo lee la cabecera), así que sirve para probar los topes sin fabricar 268 millones de
    píxeles.
    """
    def trozo(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", ihdr) + trozo(b"IDAT", b"") + trozo(b"IEND", b"")


# --- USDZ --------------------------------------------------------------------


def usdz(entradas=(("modelo.usdc", USDC_FALSO),), *, comprimir=False, alinear_datos=True):
    """
    Un USDZ como lo arma `usdzip`: zip sin compresión, con los datos de cada entrada alineados
    a 64 bytes mediante un campo «extra» de relleno en la cabecera local.
    """
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as paquete:
        for nombre, datos in entradas:
            info = zipfile.ZipInfo(nombre, date_time=(2026, 10, 28, 12, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED if comprimir else zipfile.ZIP_STORED
            if alinear_datos:
                inicio = salida.tell() + 30 + len(nombre.encode("utf-8")) + 4
                relleno = -inicio % 64
                info.extra = struct.pack("<HH", 0x1986, relleno) + bytes(relleno)
            paquete.writestr(info, datos)
    return salida.getvalue()


def cifrar_primera_entrada(datos):
    """Marca la primera entrada como cifrada (bit 0 de las banderas), en la cabecera local y en la central."""
    datos = bytearray(datos)
    datos[6] |= 0x01
    central = datos.find(b"PK\x01\x02")
    datos[central + 8] |= 0x01
    return bytes(datos)

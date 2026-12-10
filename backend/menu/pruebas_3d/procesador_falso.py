"""
SPEC-026: hace de Node en las pruebas de Django.

Las pruebas lo usan con `MODELO_3D_NODE=sys.executable` y `MODELO_3D_SCRIPT=<este archivo>`,
y cumple el mismo contrato que `backend/herramientas/modelos3d/procesar-modelo.mjs`: recibe
`optimizar` o `escalar` con sus opciones, escribe el GLB de salida e imprime UNA línea JSON.
Así las pruebas de Django no necesitan Node (D20).

El modo viaja dentro del GLB de entrada, en `asset.extras.procesador_falso_modo`, porque el
procesador corre con un entorno mínimo (PATH, HOME y NODE_OPTIONS): una variable de entorno
del proceso de pruebas no llegaría hasta aquí. Los modos:

- `ok` (por defecto): una salida válida, con las medidas de `asset.extras.medidas_cm` (o
  26,4 × 25,9 × 7,2 cm). Al escalar, las tres siguen en proporción, y la salida las lleva en
  sus `extras` para el siguiente trabajo.
- `error`: el JSON de error del contrato, y sale con 1.
- `lento`: duerme más que cualquier tiempo máximo de prueba.
- `basura`: dice que salió bien, pero lo que escribe no es un GLB.
- `mudo`: falla sin JSON, solo con stderr.
- `entorno`: como `ok`, y además devuelve sus argumentos, su entorno y su carpeta.
"""

import argparse
import json
import os
import struct
import sys
import time
from pathlib import Path

import fabricar  # está en la misma carpeta: Python la pone primero en sys.path

MEDIDAS_POR_DEFECTO = {"ancho": 26.4, "fondo": 25.9, "alto": 7.2}
ERROR_FALSO = "El modelo usa texturas KTX2: expórtalo con texturas JPG o PNG."


def leer_gltf(ruta):
    datos = Path(ruta).read_bytes()
    largo = struct.unpack_from("<I", datos, 12)[0]
    return json.loads(datos[20:20 + largo])


def glb_con_extras(extras):
    gltf, binario = fabricar.triangulo()
    gltf["asset"]["extras"] = extras
    return fabricar.glb(gltf, binario)


def responder(objeto):
    sys.stdout.write(json.dumps(objeto, ensure_ascii=False) + "\n")


def principal():
    parser = argparse.ArgumentParser()
    parser.add_argument("operacion", choices=["optimizar", "escalar"])
    for opcion in ("--entrada", "--salida"):
        parser.add_argument(opcion, required=True)
    for opcion in ("--triangulos", "--textura", "--peso-objetivo", "--peso-maximo"):
        parser.add_argument(opcion, type=int)
    parser.add_argument("--eje", choices=["ancho", "fondo", "alto"])
    parser.add_argument("--cm", type=float)
    argumentos = parser.parse_args()

    extras = leer_gltf(argumentos.entrada).get("asset", {}).get("extras", {})
    modo = extras.get("procesador_falso_modo", "ok")
    medidas = dict(extras.get("medidas_cm") or MEDIDAS_POR_DEFECTO)
    if argumentos.operacion == "escalar":
        factor = argumentos.cm / medidas[argumentos.eje]
        medidas = {eje: round(valor * factor, 1) for eje, valor in medidas.items()}

    if modo == "error":
        responder({"ok": False, "error": ERROR_FALSO})
        return 1
    if modo == "lento":
        time.sleep(60)
    if modo == "mudo":
        print("TypeError: algo se rompió dentro del optimizador\n" + "detalle " * 600, file=sys.stderr)
        return 1

    salida = Path(argumentos.salida)
    salida.write_bytes(b"esto no es un GLB" if modo == "basura" else glb_con_extras({"medidas_cm": medidas}))
    respuesta = {
        "ok": True, "medidas_cm": medidas, "triangulos": 1, "textura_px": 0,
        "peso": salida.stat().st_size, "avisos": [f"Procesado por el procesador falso ({argumentos.operacion})."],
    }
    if modo == "entorno":
        respuesta["entorno"] = {"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd()}
    responder(respuesta)
    return 0


if __name__ == "__main__":
    sys.exit(principal())

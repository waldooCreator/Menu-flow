"""
SPEC-026, etapa 0.B: descarga de Poly Haven (CC0, escala real en metros) los
modelos de comida de la prueba y deja su glTF en fuentes/<id>/. La conversión a
GLB la hace `npx gltf-transform copy` (ver descargar-muestras.sh).

Uso: python3 -I descargar-muestras.py croissant carrot_cake ...
"""
import json
import sys
import urllib.request
from pathlib import Path, PurePosixPath

RESOLUCION = "1k"
FUENTES = Path(__file__).resolve().parent / "fuentes"
# Poly Haven rechaza (403) el agente por defecto de urllib.
AGENTE = {"User-Agent": "MenuFlow-prueba-ra/1.0 (SPEC-026)"}


def abrir(url, espera):
    return urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=espera)


def bajar(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    with abrir(url, 60) as r:
        destino.write_bytes(r.read())


for modelo in sys.argv[1:]:
    with abrir(f"https://api.polyhaven.com/files/{modelo}", 30) as r:
        gltf = json.load(r)["gltf"][RESOLUCION]["gltf"]
    carpeta = FUENTES / modelo
    bajar(gltf["url"], carpeta / f"{modelo}.gltf")
    for ruta, datos in gltf.get("include", {}).items():
        relativa = PurePosixPath(ruta)
        # Nada fuera de la carpeta del modelo, venga lo que venga en la lista.
        if relativa.is_absolute() or ".." in relativa.parts:
            raise SystemExit(f"{modelo}: ruta sospechosa {ruta!r}")
        bajar(datos["url"], carpeta / relativa)
    print(f"{modelo}: {len(gltf.get('include', {}))} archivos")

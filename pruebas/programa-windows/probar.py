"""
Prueba el programa de Windows como lo usaría un restaurante (SPEC-028, A6).

Corre en un Windows de verdad, dentro de `.github/workflows/programa-windows.yml`,
con MenúFlow en 127.0.0.1:8001, las impresoras falsas y una impresora instalada
en Windows que escribe en un archivo. No reemplaza probar una impresora real.

    python probar.py <MenuFlow-Impresion.exe> <carpeta para las fotos>
"""

import atexit
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import winreg
from pathlib import Path

EXE, FOTOS = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
MENU, FALSAS = "http://127.0.0.1:8001/api", "http://127.0.0.1:8790"
COLA, SALIDA = "Tiquetes USB", Path(r"C:\papeles\usb.prn")
INSTALADO = Path(os.environ["LOCALAPPDATA"]) / "MenuFlow-Impresion" / "MenuFlow Impresion.exe"
CONFIG = Path(os.environ["PROGRAMDATA"]) / "MenuFlow-Impresion"
INICIO = Path(os.environ["APPDATA"]) / r"Microsoft\Windows\Start Menu\Programs\Startup\MenuFlow Impresion.bat"
DESCARGAS = Path.home() / "Downloads"
fallas = []


def ok(que, bien, detalle=""):
    print("BIEN" if bien else "MAL ", que, "" if bien else f"→ {detalle}", flush=True)
    if not bien:
        fallas.append(que)


def pedir(metodo, ruta, datos=None, token=None, base=MENU, crudo=False):
    cabeceras = {"Content-Type": "application/json", **({"Authorization": f"Token {token}"} if token else {})}
    cuerpo = json.dumps(datos or {}).encode() if metodo != "GET" else None
    with urllib.request.urlopen(urllib.request.Request(base + ruta, cuerpo, cabeceras, method=metodo), timeout=60) as r:
        return (r.headers, r.read()) if crudo else json.loads(r.read() or b"null")


def espera(condicion, segundos=40):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        try:
            if valor := condicion():
                return valor
        except (urllib.error.URLError, OSError, StopIteration, IndexError):
            pass
        time.sleep(0.5)
    return None


def foto(nombre):
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(FOTOS / f"{nombre}.png")
    except Exception as e:
        print("sin foto:", e)


def titulos():
    """Las ventanas a la vista, con quién es su dueño."""
    salida = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Process | ? MainWindowTitle | % { $_.ProcessName + '|' + $_.MainWindowTitle }"],
        capture_output=True).stdout.decode("utf-8", "replace")
    return [x for x in salida.splitlines() if x.startswith("MenuFlow")]


def corriendo(nombre="MenuFlow Impresion.exe"):
    salida = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {nombre}", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    return salida.stdout.count(nombre)


def cerrar_todo():
    for nombre in ("MenuFlow Impresion.exe", "MenuFlow-Impresion*"):
        subprocess.run(["taskkill", "/F", "/T", "/IM", nombre], capture_output=True)
    time.sleep(1)


def inicio():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as clave:
        return winreg.QueryValueEx(clave, "MenúFlow Impresión")[0]


def papeles(nombre):
    return next(i for i in pedir("GET", "/estado", base=FALSAS) if i["nombre"] == nombre)["papeles"]


def main():
    FOTOS.mkdir(parents=True, exist_ok=True)
    DESCARGAS.mkdir(exist_ok=True)
    jefe = pedir("POST", "/auth/login/", {"username": "jefe", "password": "prueba-de-windows"})["token"]
    puentes = lambda: pedir("GET", "/impresion/puentes/", token=jefe)

    def descargar():
        codigo = pedir("POST", "/impresion/puentes/codigo/", token=jefe)["codigo"]
        cabeceras, datos = pedir("GET", f"/impresion/programa/?sistema=windows&codigo={codigo}", token=jefe, crudo=True)
        nombre = re.search(r'filename="([^"]+)"', cabeceras["Content-Disposition"])[1]
        (DESCARGAS / nombre).write_bytes(datos)
        return DESCARGAS / nombre

    def doble_clic(archivo):
        os.startfile(archivo)

    # 0. Un Windows recién instalado no trae la autoridad de Let's Encrypt.
    quedan = subprocess.run(["pwsh", "-NoProfile", "-Command",
                             "$c = { Get-ChildItem Cert:\\LocalMachine\\Root, Cert:\\LocalMachine\\AuthRoot, Cert:\\LocalMachine\\CA, Cert:\\CurrentUser\\Root | ? Subject -like '*ISRG*' };"
                             "& $c | Remove-Item -ErrorAction SilentlyContinue; (& $c | Measure-Object).Count"],
                            capture_output=True, text=True).stdout.split()
    print("autoridades de Let's Encrypt que le quedan a Windows:", quedan)
    sitio, porque = "https://letsencrypt.org/", Path(tempfile.gettempdir()) / "menuflow-revisar.txt"
    try:
        urllib.request.urlopen(sitio, timeout=20)
        print("   (Python solo, sin la lista propia, también confía)")
    except OSError as e:
        print("   Python solo, sin la lista propia:", e)
    bien = subprocess.run([str(EXE), "--revisar", sitio], timeout=60).returncode == 0
    ok("confía en el certificado del servidor", bien, porque.read_text("utf-8") if porque.exists() else "")
    # Y este computador tenía el programa de antes, el que usaba Python.
    viejo_py = Path(r"C:\papeles\puente_impresion.py")
    viejo_py.write_text("import time; time.sleep(600)")
    INICIO.parent.mkdir(parents=True, exist_ok=True)
    INICIO.write_text("rem")
    de_antes = subprocess.Popen([sys.executable, str(viejo_py)], stdin=-3, stdout=-3, stderr=-3)
    atexit.register(de_antes.kill)

    # 1. Descargar y doble clic: nada más.
    archivo = descargar()
    print("descargado:", archivo.name, f"{archivo.stat().st_size / 1e6:.1f} MB")
    empezo = time.monotonic()
    doble_clic(archivo)
    ok("con solo el doble clic queda conectado", espera(lambda: puentes() and puentes()[0]["conectado"], 60), puentes())
    print(f"   en {time.monotonic() - empezo:.0f} segundos")
    ok("quedó instalado y para abrirse solo", espera(lambda: INSTALADO.is_file() and str(INSTALADO) in inicio(), 40))
    print(f"   instalado a los {time.monotonic() - empezo:.0f} segundos")
    time.sleep(1.5)
    foto("1-listo")
    print("   ventanas:", titulos())
    ok("quitó el programa de antes", espera(lambda: de_antes.poll() is not None, 15) and not INICIO.exists())
    ok("el instalado está corriendo", espera(corriendo, 20))
    ok("la ventana se va sola", espera(lambda: not corriendo(archivo.name), 40))
    permisos = subprocess.run(["icacls", str(CONFIG)], capture_output=True, text=True).stdout
    ok("los demás usuarios del computador usan la misma conexión", "BUILTIN\\Users:(OI)(CI)(M)" in permisos and "Everyone" not in permisos, permisos)

    # 2. Encuentra la impresora instalada en Windows y no ofrece «imprimir a PDF».
    vistas = lambda: [v["nombre"] for v in puentes()[0]["impresoras_vistas"]]
    ok("aparece la impresora instalada", espera(lambda: COLA in vistas(), 40), vistas())
    ok("no ofrece el PDF de Windows", not any("PDF" in v or "XPS" in v for v in vistas()), vistas())

    # 3. Imprime: por red, por Windows en crudo y por Windows en hoja.
    pc = puentes()[0]["id"]
    crear = lambda **d: pedir("POST", "/impresoras/", {"puerto": 9100, "copias": 1, "activa": True, "puente": pc, **d}, jefe)["id"]
    probar = lambda i: pedir("POST", f"/impresoras/{i}/probar/", token=jefe)
    estado = lambda i: next(x for x in pedir("GET", "/impresoras/", token=jefe) if x["id"] == i)
    cocina = crear(nombre="Cocina", conexion="red", direccion="127.0.0.11", ancho=80, lenguaje="escpos")
    usb = crear(nombre="Caja", conexion="sistema", cola=COLA, ancho=80, lenguaje="escpos")
    hoja = crear(nombre="Oficina", conexion="sistema", cola=COLA, ancho=0, lenguaje="texto")
    probar(cocina)
    ok("sale en la de red", espera(lambda: papeles("Cocina"), 20), estado(cocina))
    letras = " ".join(p["t"] for r in (papeles("Cocina") or [{"renglones": []}])[0]["renglones"] for p in r)
    ok("con tildes y eñes", "á é í ó ú ü ñ Ñ" in letras, letras)
    probar(usb)
    ok("sale en la instalada en Windows", espera(lambda: SALIDA.exists() and b"Prueba" in SALIDA.read_bytes(), 40), estado(usb))
    crudo = SALIDA.read_bytes() if SALIDA.exists() else b""
    ok("sin que Windows toque los bytes", crudo.startswith(b"\x1b@") and b"\x1dVB" in crudo, crudo[:60])
    ok("y queda como lista", espera(lambda: estado(usb)["estado"] == "lista", 30), estado(usb))
    SALIDA.unlink(missing_ok=True)
    probar(hoja)
    ok("sale en la de hoja", espera(lambda: SALIDA.exists() and SALIDA.stat().st_size > 50, 70), estado(hoja))
    ok("y queda como lista (hoja)", espera(lambda: estado(hoja)["estado"] == "lista", 70), estado(hoja))

    # 4. Falla y vuelve.
    pedir("POST", "/estado", {"impresora": "Cocina", "estado": "sin_papel"}, base=FALSAS)
    probar(cocina)
    ok("avisa que no tiene papel", espera(lambda: "papel" in (estado(cocina)["ultimo_error"] or ""), 20), estado(cocina))
    pedir("POST", "/estado", {"impresora": "Cocina", "estado": "lista"}, base=FALSAS)

    # 5. Apagan el computador y lo vuelven a encender.
    cerrar_todo()
    ok("cerrado de verdad", not corriendo())
    subprocess.Popen(shlex.split(inicio(), posix=False)[0].strip('"') + " --instalado")
    antes = len(papeles("Cocina"))
    probar(cocina)
    ok("al encender imprime solo", espera(lambda: len(papeles("Cocina")) > antes, 40))
    time.sleep(3)
    foto("2-junto-al-reloj")
    ok("no deja ninguna ventana abierta", not titulos(), titulos())

    # 6. Lo descargan otra vez con el de antes abierto: el mismo computador.
    vinculado = puentes()[0]["vinculado_en"]
    archivo = descargar()
    doble_clic(archivo)
    ok("conectarlo otra vez no lo duplica", espera(lambda: puentes()[0]["vinculado_en"] != vinculado, 60) and len(puentes()) == 1, puentes())
    ok("se actualiza y sigue corriendo", espera(lambda: not corriendo(archivo.name), 40) and espera(corriendo, 10))
    antes = len(papeles("Cocina"))
    probar(cocina)
    ok("y sigue imprimiendo", espera(lambda: len(papeles("Cocina")) > antes, 40))
    time.sleep(8)  # más de lo que tardaría el de antes en olvidar la clave
    ok("la clave nueva sigue ahí", json.loads((CONFIG / "config.json").read_text("utf-8")).get("token"))

    # 7. Vuelven a abrir el archivo de la otra vez: su número ya se usó.
    viejo = archivo.with_name(re.sub(r"_\d{6}_", "_000000_", archivo.name))
    archivo.rename(viejo)
    doble_clic(viejo)
    espera(lambda: corriendo(viejo.name), 15)
    ok("abrir el archivo viejo no pide nada", espera(lambda: not corriendo(viejo.name), 40) and len(puentes()) == 1)
    antes = len(papeles("Cocina"))
    probar(cocina)
    ok("y sigue imprimiendo después", espera(lambda: len(papeles("Cocina")) > antes, 40))

    # 8. Lo quitan desde Ajustes.
    pedir("DELETE", f"/impresion/puentes/{pc}/", token=jefe)
    ok("al quitarlo en Ajustes lo dice", espera(titulos, 40))
    time.sleep(1)
    foto("3-lo-quitaron")
    cerrar_todo()

    # 9. Sin conexión previa y con un número que no sirve: la ventana lo pide.
    doble_clic(viejo)
    ok("con un número vencido sale la ventana", espera(titulos, 30))
    time.sleep(3)
    foto("4-pide-el-numero")
    cerrar_todo()
    subprocess.run(["taskkill", "/F", "/T", "/IM", viejo.name], capture_output=True)

    # 10. Lo conectan de nuevo: MenúFlow reconoce el computador.
    archivo = descargar()
    doble_clic(archivo)
    ok("se puede conectar otra vez", espera(lambda: puentes() and puentes()[0]["conectado"], 60))
    print((CONFIG / "registro.txt").read_text("utf-8")[-3500:])


try:
    main()
except Exception as e:
    fallas.append(repr(e))
    foto("falla")
    registro = CONFIG / "registro.txt"
    print(registro.read_text("utf-8")[-4000:] if registro.exists() else "sin registro")
    raise
finally:
    cerrar_todo()
print("FALLAS:", fallas or "ninguna")
sys.exit(bool(fallas))

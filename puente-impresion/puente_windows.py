"""
El programa que imprime, para Windows y en un solo archivo (SPEC-028, A6).

Es `puente_impresion.py` con lo que hace falta para que un restaurante lo use
sin saber de computadores: se descarga, se le da doble clic y queda.

- **El nombre del archivo trae la dirección y el número** de seis cifras:
  `MenuFlow-Impresion_302941_mirestaurante.com.exe`. Por eso no hay que escribir
  nada. Va en el nombre y no adentro para poder firmar el programa algún día:
  cambiarle un byte por descarga dañaría la firma.
- Se copia a la carpeta del usuario y se anota para abrirse al iniciar sesión.
  No pide permiso de administrador.
- La conexión es del computador y no de cada usuario de Windows: si la caja
  tiene uno para cada turno, los dos usan la misma.
- Vive junto al reloj, con un ícono que dice si está conectado.
- Si el número ya venció, o le cambiaron el nombre al archivo, sale una ventana
  pequeña que lo pide.

Se arma con PyInstaller en `.github/workflows/programa-windows.yml`, que además
lo prueba en un Windows de verdad.
"""

import argparse
import ctypes
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import puente_impresion as base

PROGRAMA = "MenuFlow Impresion.exe"
NOMBRE = "MenúFlow Impresión"
CLAVE_INICIO = r"Software\Microsoft\Windows\CurrentVersion\Run"
SIN_VENTANA = 0x08000000

VERDE, TINTA, GRIS, ROJO, FONDO = "#00473C", "#1A1D1A", "#5F625C", "#B00020", "#F7F7F4"

log = base.log


# ============================================================================
# Lo que trae el nombre del archivo
# ============================================================================

def leer_nombre(archivo):
    """
    `(servidor, codigo)` de «MenuFlow-Impresion_302941_sitio.com~8000 (1).exe».

    El «(1)» lo pone el navegador cuando ya había otra descarga, y «~» es el
    «:» del puerto, que Windows no deja usar en un nombre.
    """
    encontrado = re.match(
        r"MenuFlow-Impresion_(\d{6})?_([A-Za-z0-9.\-]+(?:~\d{1,5})?)", Path(archivo).stem, re.I)
    if not encontrado:
        return "", ""
    codigo, servidor = encontrado.groups()
    return servidor.rstrip(".-").replace("~", ":"), codigo or ""


# ============================================================================
# Quedar instalado
# ============================================================================

def carpeta_del_programa():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MenuFlow-Impresion"


def instalado():
    return carpeta_del_programa() / PROGRAMA


def carpeta_comun():
    """
    La conexión, para todos los usuarios de Windows de este computador. Si algún
    usuario ya la tenía en su carpeta (versiones de antes), se trae de ahí.
    """
    comun = Path(os.environ.get("PROGRAMDATA") or r"C:\ProgramData") / "MenuFlow-Impresion"
    if not comun.exists():
        comun.mkdir(parents=True)
        # Usuarios (cambiar), Sistema y Administradores (todo). Por número: el
        # nombre del grupo cambia con el idioma de Windows.
        callado("icacls", str(comun), "/inheritance:r", "/grant:r", "*S-1-5-32-545:(OI)(CI)M",
                "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F")
        for nombre in ("config.json", "impresos.json"):
            try:
                shutil.copyfile(base.carpeta_por_defecto() / nombre, comun / nombre)
            except OSError:
                pass
    return comun


class ConfiguracionComun(base.Configuracion):
    def _cerrar_en_windows(self):
        """Los permisos se ponen al crearla (`carpeta_comun`); aquí la cerrarían a un solo usuario."""


def callado(*orden):
    """Un comando de Windows sin que asome una ventana negra. Si falla, no pasa nada."""
    try:
        # Sin PSModulePath: si lo abrieron desde un PowerShell nuevo, el de siempre
        # hereda los módulos del otro y no encuentra los suyos.
        entorno = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        subprocess.run(orden, capture_output=True, timeout=30, creationflags=SIN_VENTANA, env=entorno)
    except (OSError, subprocess.SubprocessError):
        pass


def quitar_el_de_python():
    """El que se instalaba con `instalar-windows.bat`: abriría dos programas."""
    callado("schtasks", "/End", "/TN", "MenuFlow Impresion")
    callado("schtasks", "/Delete", "/F", "/TN", "MenuFlow Impresion")
    inicio = Path(os.environ.get("APPDATA") or Path.home()) / r"Microsoft\Windows\Start Menu\Programs\Startup"
    (inicio / "MenuFlow Impresion.bat").unlink(missing_ok=True)
    callado("powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
            "Where-Object CommandLine -like '*puente_impresion.py*' | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")


def con_paciencia(accion):
    for intento in range(20):
        try:
            return accion()
        except PermissionError:
            if intento == 19:
                raise
            time.sleep(0.5)  # el antivirus lo está mirando, o todavía se está cerrando


def instalar():
    """
    Primero se copia al lado y solo entonces se cierra el de antes: si el
    antivirus no deja, el que estaba imprimiendo sigue.
    """
    import winreg

    destino = instalado()
    destino.parent.mkdir(parents=True, exist_ok=True)
    nuevo = destino.with_suffix(".nuevo")
    con_paciencia(lambda: shutil.copyfile(sys.executable, nuevo))
    quitar_el_de_python()
    callado("taskkill", "/F", "/T", "/IM", PROGRAMA)
    con_paciencia(lambda: os.replace(nuevo, destino))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_INICIO) as clave:
        winreg.SetValueEx(clave, NOMBRE, 0, winreg.REG_SZ, f'"{destino}" --instalado')
    return destino


def desinstalar():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLAVE_INICIO, 0, winreg.KEY_SET_VALUE) as clave:
            winreg.DeleteValue(clave, NOMBRE)
    except OSError:
        pass


def abrir_instalado():
    # Sin esto, el nuevo creería que es un hijo de este y usaría la carpeta
    # temporal que PyInstaller borra cuando este se cierra.
    entorno = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen([str(instalado()), "--instalado"], env=entorno, close_fds=True,
                     cwd=carpeta_del_programa())


# ============================================================================
# La ventana
# ============================================================================

class Ventana:
    """Conectando → listo, o pide el número. Una sola, y se cierra con la equis."""

    def __init__(self, config, servidor="", codigo=""):
        import tkinter as tk

        self.tk, self.config = tk, config
        self.servidor = servidor or config.datos.get("servidor") or ""
        self.conectado = self.fuera = False
        self.raiz = r = tk.Tk()
        r.title(NOMBRE)
        r.configure(bg=FONDO, padx=32, pady=26)
        r.resizable(False, False)
        try:
            r.iconbitmap(default=sys.executable)  # el ícono que ya trae el programa
        except tk.TclError:
            pass
        self.titulo = tk.Label(r, bg=FONDO, fg=VERDE, font=("Segoe UI Semibold", 17), justify="left", anchor="w", wraplength=400)
        self.titulo.pack(fill="x")
        self.texto = tk.Label(r, bg=FONDO, fg=GRIS, font=("Segoe UI", 11), justify="left", anchor="w", wraplength=400)
        self.texto.pack(fill="x", pady=(8, 0))
        self.cuerpo = tk.Frame(r, bg=FONDO)
        self.cuerpo.pack(fill="x", pady=(18, 0))
        if codigo and self.servidor:
            self.conectar(codigo)
        else:
            self.pedir()
        self.centrar()
        r.attributes("-topmost", True)
        r.after(600, lambda: r.attributes("-topmost", False))

    def centrar(self):
        self.raiz.update_idletasks()
        ancho, alto = self.raiz.winfo_reqwidth(), self.raiz.winfo_reqheight()
        x = (self.raiz.winfo_screenwidth() - ancho) // 2
        y = (self.raiz.winfo_screenheight() - alto) // 3
        self.raiz.geometry(f"+{x}+{y}")

    def decir(self, titulo, texto):
        self.titulo.config(text=titulo)
        self.texto.config(text=texto)
        for hijo in self.cuerpo.winfo_children():
            hijo.destroy()

    def boton(self, texto, accion, principal=True):
        self.tk.Button(
            self.cuerpo, text=texto, command=accion, relief="flat", cursor="hand2", bd=0, padx=18, pady=9,
            font=("Segoe UI Semibold", 11), bg=VERDE if principal else FONDO, fg="white" if principal else GRIS,
            activebackground="#00362E" if principal else FONDO, activeforeground="white" if principal else TINTA,
        ).pack(fill="x", pady=(10, 0) if principal else (4, 0))

    def campo(self, nombre, valor, letra=13):
        self.tk.Label(self.cuerpo, text=nombre, bg=FONDO, fg=TINTA, font=("Segoe UI Semibold", 10), anchor="w").pack(fill="x", pady=(0, 4))
        campo = self.tk.Entry(self.cuerpo, font=("Segoe UI", letra), relief="solid", bd=1, width=30)
        campo.insert(0, valor)
        campo.pack(fill="x", ipady=6, pady=(0, 12))
        campo.bind("<Return>", lambda _: self.enviar())
        return campo

    def pedir(self, error=""):
        self.decir("Conecte este computador", "En MenúFlow entre a Ajustes › Impresoras y toque «Conectar un computador». Ahí sale un número.")
        # Si algo falló, puede ser la dirección: que se pueda corregir.
        self.campo_servidor = self.campo("Dirección de MenúFlow", self.servidor) if error or not self.servidor else None
        self.campo_codigo = self.campo("Número de seis cifras", "", 20)
        if error:
            self.tk.Label(self.cuerpo, text=error, bg=FONDO, fg=ROJO, font=("Segoe UI", 10), justify="left", anchor="w", wraplength=400).pack(fill="x")
        self.boton("Conectar", self.enviar)
        (self.campo_codigo if self.servidor else self.campo_servidor).focus_force()
        self.centrar()

    def enviar(self):
        servidor = self.campo_servidor.get().strip() if self.campo_servidor else self.servidor
        codigo = "".join(c for c in self.campo_codigo.get() if c.isdigit())
        if not servidor or len(codigo) != 6:
            return self.pedir("Escriba el número de seis cifras tal como sale en la pantalla."
                              if servidor else "Escriba la dirección con la que entra a MenúFlow.")
        self.servidor = servidor
        self.conectar(codigo)

    def conectar(self, codigo):
        self.decir("Conectando…", "Un momento, por favor.")
        self.resultado = None

        def trabajo():
            try:
                base.conectar(self.config, self.servidor, codigo, nombre_del_computador(self.config))
                self.resultado = ""
            except base.Rechazo as e:
                # Volvieron a abrir el archivo de la otra vez: su número ya se
                # usó, pero este computador sigue conectado.
                self.resultado = "" if self.sigue_conectado() else str(e)
            except base.SinServidor as e:
                self.resultado = str(e)
            except Exception as e:
                log.exception("No se pudo conectar")
                self.resultado = f"No se pudo conectar: {e}"

        # En un hilo: con mala señal la ventana quedaría pegada.
        threading.Thread(target=trabajo, daemon=True).start()
        self.raiz.after(150, self.esperar)

    def sigue_conectado(self):
        datos = self.config.datos
        if not datos.get("token") or datos.get("servidor") not in base.direcciones_posibles(self.servidor):
            return False
        try:
            base.Servidor(datos["servidor"], datos["token"]).enviar("latido/")
            return True
        except (base.Rechazo, base.SinServidor, base.NoAutorizado):
            return False

    def esperar(self):
        if self.resultado is None:
            self.raiz.after(150, self.esperar)
        elif self.resultado:
            log.error("%s", self.resultado)
            self.pedir(self.resultado)
        else:
            self.conectado = True
            self.raiz.quit()

    def mientras(self, titulo, accion):
        """Hace algo demorado sin que la ventana se quede pegada. Lanza lo que lance `accion`."""
        self.decir(titulo, "Un momento, por favor.")
        fallo, hilo = [], None

        def trabajo():
            try:
                accion()
            except Exception as e:
                fallo.append(e)

        def mirar():
            if hilo.is_alive():
                self.raiz.after(150, mirar)
            else:
                self.raiz.quit()

        hilo = threading.Thread(target=trabajo, daemon=True)
        hilo.start()
        self.raiz.protocol("WM_DELETE_WINDOW", lambda: None)  # a mitad quedaría a medias
        self.raiz.after(150, mirar)
        self.raiz.mainloop()
        if fallo:
            raise fallo[0]

    def listo(self, segundos=12):
        self.decir("Listo, este computador ya imprime",
                   "Vuelva a MenúFlow y escoja qué impresora usa cada servicio. "
                   "Déjelo encendido mientras el restaurante esté abierto: el programa se abre solo.")
        self.boton("Entendido", self.raiz.quit)
        self.centrar()
        self.raiz.after(segundos * 1000, self.raiz.quit)
        self.mostrar()

    def fallo(self, texto):
        self.decir("No se pudo terminar", texto)
        self.boton("Cerrar", self.raiz.quit)
        self.mostrar()

    def mostrar(self):
        self.raiz.protocol("WM_DELETE_WINDOW", self.raiz.quit)
        self.raiz.mainloop()
        return self.conectado

    def cerrar(self):
        self.raiz.destroy()


def nombre_del_computador(config):
    return config.datos.get("nombre") or socket.gethostname() or "Computador"


# ============================================================================
# Junto al reloj
# ============================================================================

def dibujo(conectado, lado=64):
    """Una impresora; verde si está conectado y gris si no."""
    from PIL import Image, ImageDraw

    n = lado * 4
    imagen = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(imagen)
    color = VERDE if conectado else "#8A8D87"
    d.rounded_rectangle((0, 0, n - 1, n - 1), n // 5, fill=color)
    d.rectangle((n * .30, n * .17, n * .70, n * .40), fill="white")
    d.rounded_rectangle((n * .17, n * .36, n * .83, n * .68), n // 16, fill="white")
    d.rectangle((n * .30, n * .55, n * .70, n * .84), fill="white", outline=color, width=n // 26)
    d.ellipse((n * .70, n * .42, n * .77, n * .49), fill=color)
    return imagen.resize((lado, lado), Image.LANCZOS)


class Bandeja:
    def __init__(self, config, puente):
        import pystray

        self.config, self.puente, self.quitar, self.visto = config, puente, False, None
        m = pystray.MenuItem
        self.icono = pystray.Icon("menuflow", dibujo(False), NOMBRE, pystray.Menu(
            m(lambda _: self.estado(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            m("Abrir MenúFlow", lambda: webbrowser.open(config.datos["servidor"]), default=True),
            m("Ver qué ha pasado", lambda: os.startfile(config.carpeta / "registro.txt")),
            pystray.Menu.SEPARATOR,
            m("Quitar el programa de este computador", self.preguntar_quitar),
        ))

    def estado(self):
        return "Conectado: listo para imprimir" if self.puente.conectado else "Sin conexión con MenúFlow"

    def preguntar_quitar(self):
        SI, PREGUNTA, SEGUNDO_BOTON, ENCIMA = 6, 0x4 | 0x20, 0x100, 0x40000
        respuesta = ctypes.windll.user32.MessageBoxW(
            None, "Este computador dejará de imprimir lo del restaurante. ¿Quitar el programa?",
            NOMBRE, PREGUNTA | SEGUNDO_BOTON | ENCIMA)
        if respuesta == SI:
            self.quitar = True
            self.puente.fin.set()

    def vigilar(self, icono):
        icono.visible = True
        while not self.puente.fin.wait(1):
            if self.puente.conectado != self.visto:
                self.visto = self.puente.conectado
                icono.icon = dibujo(bool(self.visto))
                icono.title = f"{NOMBRE}. {self.estado()}"
                icono.update_menu()
        icono.stop()

    def correr(self):
        self.icono.run(setup=self.vigilar)


# ============================================================================
# Andando
# ============================================================================

def trabajar(config):
    """`(salida del puente, si pidieron quitarlo)`. Vuelve cuando el puente termina."""
    puente = base.Puente(config)
    salida = []
    hilo = threading.Thread(target=lambda: salida.append(puente.trabajar()), daemon=True)
    hilo.start()
    bandeja = None
    try:
        bandeja = Bandeja(config, puente)
        bandeja.correr()
    except Exception:
        # Sin barra de tareas (un quiosco, una sesión remota) igual imprime.
        log.exception("No se pudo poner el ícono junto al reloj")
    hilo.join()
    return salida[0] if salida else 1, bool(bandeja and bandeja.quitar)


def residente(config):
    """El instalado: imprime hasta que se apague el computador."""
    # Uno por sesión de Windows. Otro usuario puede tener el suyo abierto: ese
    # imprime mientras tanto, y este espera su turno por si cierra la sesión.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    turno = kernel.CreateMutexW(None, False, "Local\\MenuFlowImpresion")
    if turno and ctypes.get_last_error() == 183:  # ya existe
        return 0
    while (candado := base.tomar_candado(config.carpeta)) is None:
        time.sleep(3)
    config = ConfiguracionComun(config.carpeta)  # lo que haya dejado el otro
    with candado:
        while True:
            if not config.datos.get("token") or not config.datos.get("servidor"):
                ventana = Ventana(config)
                conectado = ventana.mostrar()
                if conectado:
                    ventana.listo()
                ventana.cerrar()
                if not conectado:
                    return base.SALIDA_SIN_VINCULAR
            salida, quitar = trabajar(config)
            if quitar:
                desinstalar()
                config.olvidar_token()
                return 0
            if salida != base.SALIDA_SIN_VINCULAR:
                return salida


def primera_vez(config, servidor, codigo):
    """El que descargaron: conecta, se instala, abre el instalado y se va."""
    ventana = Ventana(config, servidor, codigo)
    try:
        if not ventana.mostrar():
            return base.SALIDA_SIN_VINCULAR
        try:
            ventana.mientras("Ya casi…", instalar)
            abrir_instalado()
        except OSError as e:
            log.exception("No se pudo instalar")
            try:
                abrir_instalado()  # el de antes, si todavía está
            except OSError:
                pass
            ventana.fallo(f"El computador quedó conectado, pero el programa no se pudo copiar ({e}). "
                          "Revise que el antivirus no lo haya bloqueado y ábralo otra vez.")
            return 1
        ventana.listo()
        return 0
    finally:
        ventana.cerrar()


def main():
    lector = argparse.ArgumentParser()
    lector.add_argument("--instalado", action="store_true")
    lector.add_argument("--revisar", help="dice (con su salida) si puede hablar con una dirección https")
    args, _ = lector.parse_known_args()
    if args.revisar:
        try:
            with urllib.request.urlopen(args.revisar, timeout=20, context=base.certificados()):
                return 0
        except (OSError, ValueError) as e:
            # Sin consola no hay dónde decirlo, y una falla suelta abriría una ventana.
            (Path(tempfile.gettempdir()) / "menuflow-revisar.txt").write_text(str(e), "utf-8")
            return 1
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # letras nítidas en pantallas de hoy
    except (AttributeError, OSError):
        pass
    config = ConfiguracionComun(carpeta_comun())
    base.preparar_registro(config.carpeta)
    try:
        if args.instalado:
            return residente(config)
        return primera_vez(config, *leer_nombre(sys.executable))
    except Exception:
        log.exception("El programa se cerró por una falla")
        raise


if __name__ == "__main__":
    sys.exit(main())

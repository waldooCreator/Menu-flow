"""Arma el programa de Windows en un solo archivo. Se corre en Windows, con PyInstaller, Pillow, pystray y certifi."""

import sys
from pathlib import Path

import PyInstaller.__main__

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

from puente_impresion import VERSION  # noqa: E402
from puente_windows import dibujo  # noqa: E402

trabajo = Path(sys.argv[1] if len(sys.argv) > 1 else "armado").resolve()
trabajo.mkdir(parents=True, exist_ok=True)
dibujo(True, 256).save(trabajo / "icono.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

numeros = tuple([*map(int, VERSION.split(".")), 0, 0, 0][:4])
textos = {
    "FileDescription": "MenúFlow Impresión", "ProductName": "MenúFlow", "FileVersion": VERSION,
    "ProductVersion": VERSION, "OriginalFilename": "MenuFlow-Impresion.exe", "InternalName": "MenuFlow-Impresion",
}
# Lo que Windows muestra en Propiedades y en el Administrador de tareas.
(trabajo / "version.txt").write_text(
    f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}), kids=["
    f"StringFileInfo([StringTable('0C0A04B0', [{', '.join(f'StringStruct({k!r}, {v!r})' for k, v in textos.items())}])]),"
    "VarFileInfo([VarStruct('Translation', [0x0C0A, 1200])])])", "utf-8")

PyInstaller.__main__.run([
    str(AQUI / "puente_windows.py"), "--onefile", "--windowed", "--noconfirm", "--clean", "--noupx",
    "--name", "MenuFlow-Impresion", "--icon", str(trabajo / "icono.ico"), "--version-file", str(trabajo / "version.txt"),
    "--paths", str(AQUI), "--hidden-import", "pystray._win32", "--collect-data", "certifi", "--hidden-import", "certifi",
    "--distpath", str(trabajo), "--workpath", str(trabajo / "temporal"), "--specpath", str(trabajo),
])

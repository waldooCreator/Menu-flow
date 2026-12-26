"""
Cómo se arma y cómo se escribe un papel (SPEC-028, A).

Un papel se arma UNA vez como una lista de bloques («este texto, centrado y
grande», «esta fila con su valor a la derecha») sin saber en qué impresora va
a salir. Aparte, dos funciones lo escriben: `a_escpos` para las de tiquetes y
`a_texto` para las de hoja. Una impresora nueva con otro ancho no obliga a
tocar ningún papel.

ESC/POS es el lenguaje de casi todas las impresoras de tiquetes. Se genera
aquí, sin librerías: de sus cientos de comandos hacen falta nueve.
"""

import textwrap
import unicodedata

NORMAL, ALTO, GRANDE = "normal", "alto", "grande"

# --- Letras que la impresora sí tiene ---------------------------------------
# Las impresoras de tiquetes no entienden UTF-8, sino una tabla de 256 letras.
# La PC850 trae todo el español (á é í ó ú ü ñ Ñ ¿ ¡ « » ×) y es la que casi
# ninguna impresora omite; la PC858 es la misma con el símbolo del euro, que
# aquí no se usa, y varias impresoras económicas no la traen.
TABLA = "cp850"
NUMERO_TABLA = 2  # ESC t 2 = PC850

REEMPLAZOS = str.maketrans({
    "−": "-", "–": "-", "—": "-", "→": ">", "…": "...", "•": "-",
    "“": '"', "”": '"', "‘": "'", "’": "'", "€": "EUR", "\t": " ", "\u00a0": " ",
})


def limpiar(texto):
    """
    Deja solo lo que se puede imprimir. Dos motivos:

    - Un emoji en una observación saldría como basura.
    - La observación y el nombre los escribe el cliente desde la calle. Los
      caracteres de control son ÓRDENES para la impresora (abrir el cajón de
      la plata es una de ellas): no pueden llegar en un texto.
    """
    salida = []
    for letra in unicodedata.normalize("NFC", str(texto or "")).translate(REEMPLAZOS):
        if letra == "\n":
            salida.append(letra)
        elif unicodedata.category(letra).startswith("C"):
            continue
        else:
            try:
                letra.encode(TABLA)
                salida.append(letra)
            except UnicodeEncodeError:
                # «ś» se imprime como «s»: se entiende. Lo que no tiene una
                # letra base (emojis, otros alfabetos) se omite.
                base = unicodedata.normalize("NFKD", letra)
                salida.append(base.encode("ascii", "ignore").decode())
    return "".join(salida)


class Documento:
    """Los bloques de un papel. Es una lista de diccionarios para guardarla en JSON."""

    def __init__(self):
        self.bloques = []

    def texto(self, valor, centro=False, negrita=False, tam=NORMAL, prefijo=""):
        """`prefijo` va en la primera línea y las siguientes se alinean tras él."""
        if str(valor or "").strip():
            self.bloques.append({
                "t": "texto", "v": str(valor), "c": centro, "n": negrita, "s": tam, "p": prefijo,
            })
        return self

    def fila(self, izquierda, derecha, negrita=False, tam=NORMAL):
        self.bloques.append({
            "t": "fila", "v": str(izquierda), "d": str(derecha), "n": negrita, "s": tam,
        })
        return self

    def raya(self):
        self.bloques.append({"t": "raya"})
        return self

    def espacio(self):
        self.bloques.append({"t": "espacio"})
        return self


def _partir(texto, ancho, prefijo=""):
    ancho = max(ancho, len(prefijo) + 4)
    lineas = []
    for parrafo in limpiar(texto).split("\n"):
        lineas += textwrap.wrap(
            parrafo, ancho, initial_indent=prefijo if not lineas else " " * len(prefijo),
            subsequent_indent=" " * len(prefijo), break_on_hyphens=False,
        )
    return lineas


def _fila(izquierda, derecha, ancho):
    """El valor va pegado a la derecha en la primera línea; el nombre largo sigue debajo."""
    derecha = limpiar(derecha).replace("\n", " ").strip()
    if len(derecha) > ancho - 6:
        return [*_partir(izquierda, ancho), *_partir(derecha, ancho)]
    lineas = _partir(izquierda, ancho - len(derecha) - 1) or [""]
    lineas[0] = lineas[0].ljust(ancho - len(derecha)) + derecha
    return lineas


def lineas_de(bloques, columnas, ancho_grande=2):
    """
    `(texto, centrado, negrita, tamaño)` por renglón, ya cortado al ancho del
    papel. En una de tiquetes la letra grande ocupa dos columnas; en texto
    solo hay una letra, y ocupa una.
    """
    for b in bloques:
        tipo, tam = b.get("t"), b.get("s", NORMAL)
        ancho = columnas // ancho_grande if tam == GRANDE else columnas
        if tipo == "raya":
            yield "-" * columnas, False, False, NORMAL
        elif tipo == "espacio":
            yield "", False, False, NORMAL
        elif tipo == "fila":
            for linea in _fila(b["v"], b["d"], ancho):
                yield linea, False, b.get("n", False), tam
        elif tipo == "texto":
            for linea in _partir(b["v"], ancho, limpiar(b.get("p", ""))):
                yield linea, b.get("c", False), b.get("n", False), tam


# --- ESC/POS -----------------------------------------------------------------
INICIAR = b"\x1b@"
# Muchas impresoras económicas arrancan en modo chino: ahí las letras con
# tilde, de a dos bytes, salen como un ideograma. FS . lo apaga.
APAGAR_CHINO = b"\x1c."
ESCOGER_TABLA = b"\x1bt" + bytes([NUMERO_TABLA])
CENTRAR = {True: b"\x1ba\x01", False: b"\x1ba\x00"}
NEGRITA = {True: b"\x1bE\x01", False: b"\x1bE\x00"}
TAMANO = {NORMAL: b"\x1d!\x00", ALTO: b"\x1d!\x01", GRANDE: b"\x1d!\x11"}
AVANZAR = b"\x1bd\x03"
# Avanza hasta la cuchilla y corta dejando una puntica, para que la tira no
# caiga al piso. Las que no tienen cuchilla lo ignoran.
CORTAR = b"\x1dVB\x00"


def a_escpos(bloques, columnas, copias=1):
    cuerpo = bytearray(INICIAR + APAGAR_CHINO + ESCOGER_TABLA)
    antes = (False, False, NORMAL)
    for texto, *ahora in lineas_de(bloques, columnas):
        for viejo, nuevo, orden in zip(antes, ahora, (CENTRAR, NEGRITA, TAMANO)):
            if viejo != nuevo:
                cuerpo += orden[nuevo]
        antes = tuple(ahora)
        cuerpo += texto.rstrip().encode(TABLA, "replace") + b"\n"
    cuerpo += AVANZAR + CORTAR
    return bytes(cuerpo) * max(1, copias)


SALTO_DE_HOJA = "\f"


def a_texto(bloques, columnas, copias=1):
    """
    Para las de hoja (y las de tiquete que solo aceptan texto). Sin tamaños de
    letra, lo grande va en MAYÚSCULAS. Las copias se separan con un salto de
    hoja; el puente sabe convertirlo en papel en blanco si es un rollo.
    """
    renglones = []
    for texto, centrado, _negrita, tam in lineas_de(bloques, columnas, ancho_grande=1):
        texto = texto.rstrip()
        if tam == GRANDE:
            texto = texto.upper()
        renglones.append(texto.center(columnas).rstrip() if centrado else texto)
    hoja = "\n".join(renglones) + "\n"
    return SALTO_DE_HOJA.join([hoja] * max(1, copias)).encode("utf-8")


def escribir(bloques, impresora):
    """Los bytes que se le entregan al puente para esa impresora."""
    escritor = a_texto if impresora.lenguaje == impresora.TEXTO else a_escpos
    return escritor(bloques, impresora.columnas, impresora.copias)

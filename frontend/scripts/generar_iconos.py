"""
Genera los iconos de la app instalable (SPEC-027, sección 5) en public/iconos/.

Un plato visto desde arriba, con tenedor y cuchillo, en blanco sobre el verde
del panel (#00473C). Se dibuja con figuras (sin fuentes) para que salga igual
en cualquier equipo. Se dibuja a 4× y se reduce: así los bordes salen suaves.

Uso (desde frontend/):
    ../backend/.venv/bin/python scripts/generar_iconos.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

VERDE = (0, 71, 60, 255)
BLANCO = (255, 255, 255, 255)
ESCALA = 4
DESTINO = Path(__file__).resolve().parent.parent / "public" / "iconos"


def dibujar_plato(d, lado, zona, color):
    """Plato, tenedor y cuchillo centrados, dentro de un cuadrado de `zona` px."""
    c = lado / 2
    u = zona / 100  # unidad: 1 % de la zona útil

    # Plato: aro exterior y aro interior más fino.
    r_ext, r_int = 30 * u, 21 * u
    d.ellipse([c - r_ext, c - r_ext, c + r_ext, c + r_ext], outline=color, width=round(5 * u))
    d.ellipse([c - r_int, c - r_int, c + r_int, c + r_int], outline=color, width=round(2.2 * u))

    alto, arriba = 56 * u, c - 28 * u
    abajo = arriba + alto
    ancho_mango = 4.4 * u

    # Tenedor (izquierda): tres púas, unión y mango.
    xt = c - 42 * u
    for dx in (-4.2 * u, 0, 4.2 * u):
        d.rounded_rectangle([xt + dx - 1.2 * u, arriba, xt + dx + 1.2 * u, arriba + 15 * u], radius=1.2 * u, fill=color)
    d.rounded_rectangle([xt - 5.4 * u, arriba + 12 * u, xt + 5.4 * u, arriba + 19 * u], radius=3 * u, fill=color)
    d.rounded_rectangle([xt - ancho_mango / 2, arriba + 15 * u, xt + ancho_mango / 2, abajo], radius=ancho_mango / 2, fill=color)

    # Cuchillo (derecha): hoja redondeada arriba y mango.
    xc = c + 42 * u
    d.rounded_rectangle([xc - 3.6 * u, arriba, xc + 3.6 * u, arriba + 30 * u], radius=3.6 * u, fill=color)
    d.rectangle([xc - 3.6 * u, arriba + 15 * u, xc + 3.6 * u, arriba + 30 * u], fill=color)
    d.rounded_rectangle([xc - ancho_mango / 2, arriba + 26 * u, xc + ancho_mango / 2, abajo], radius=ancho_mango / 2, fill=color)


def icono(tamano, *, enmascarable=False, redondeado=True):
    lado = tamano * ESCALA
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if enmascarable or not redondeado:
        # Enmascarable: fondo a sangre; el sistema recorta la forma. El dibujo
        # va dentro del 80 % central (zona segura del estándar).
        d.rectangle([0, 0, lado, lado], fill=VERDE)
    else:
        d.rounded_rectangle([0, 0, lado - 1, lado - 1], radius=lado * 0.225, fill=VERDE)
    zona = lado * (0.62 if enmascarable else 0.78)
    dibujar_plato(d, lado, zona, BLANCO)
    return img.resize((tamano, tamano), Image.LANCZOS)


def insignia(tamano=96):
    """Insignia de la barra de estado (Android): solo la silueta, blanca."""
    lado = tamano * ESCALA
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    dibujar_plato(ImageDraw.Draw(img), lado, lado * 0.92, BLANCO)
    return img.resize((tamano, tamano), Image.LANCZOS)


def main():
    DESTINO.mkdir(parents=True, exist_ok=True)
    icono(192).save(DESTINO / "icono-192.png", optimize=True)
    icono(512).save(DESTINO / "icono-512.png", optimize=True)
    icono(512, enmascarable=True).save(DESTINO / "icono-maskable-512.png", optimize=True)
    # iOS pone sus propias esquinas y rellena la transparencia de negro: va cuadrado y lleno.
    icono(180, redondeado=False).convert("RGB").save(DESTINO / "apple-touch-icon.png", optimize=True)
    insignia().save(DESTINO / "insignia-96.png", optimize=True)
    print(f"Iconos generados en {DESTINO}")


if __name__ == "__main__":
    main()

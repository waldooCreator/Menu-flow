"""
SPEC-026, etapa 5: recorrido automático de la hoja de detalle del plato (criterios H1 a H13
de la spec) y de lo que SPEC-023 pide a la hoja de una promo.

Etapa 6: el visor 3D y la AR (A1, A10, A11, A13, A15, A16, R1, R4, más H10 y H11 con el
visor). Necesita un plato con modelo 3D publicado (el panel o `curl`, ver GUION-DEMO); el
recorrido enciende el interruptor general mientras corre y lo deja como estaba. Lo que solo
pasa en un teléfono con AR (la cámara, Quick Look) se simula sobre <model-viewer>: su
`canActivateAR` y la clase de la ranura de su botón, o su `activateAR()`.

Va fuera del producto (pregunta 15 de la spec): Playwright con versión exacta en
`requirements.txt`, sin Django. No llama `django.setup()`, que desde `pruebas/` no
encontraría `nucleo.settings` ni el `.env`: habla con el sistema encendido como el
navegador, por Vite (que reenvía `/api` a Django), con los datos de demostración.

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m playwright install chromium
    RECORRIDO_USUARIO=admin RECORRIDO_CLAVE=… \\
    RECORRIDO_USUARIO_COCINA=cocina RECORRIDO_CLAVE_COCINA=… \\
    .venv/bin/python recorrido_hoja.py

Variables opcionales:

    RECORRIDO_URL         dirección del frontend (por defecto http://localhost:5173)
    RECORRIDO_CHROMIUM    ruta de un Chromium ya instalado, en vez del de Playwright
    RECORRIDO_CAPTURAS    carpeta donde guardar capturas de la hoja en cada tamaño
    RECORRIDO_SIN_ESPERA  con 1, salta H13, que espera hasta 65 s el refresco del menú
    RECORRIDO_TAMANOS     solo algunos tamaños, p. ej. «375x812,1366x768» (por defecto, los cinco)
    RECORRIDO_SOLO        «hoja» o «visor»: solo las revisiones de la etapa 5 o las de la 6
    RECORRIDO_NODE        el Node con el que se fabrica el GLB con Draco de R4 (por defecto, `node`)

Lo que el recorrido cambia en la base (los textos de la hoja y del visor, el interruptor
general, un plato agotado y una promo de prueba) vuelve a como estaba al terminar, también si
algo falla. Sale con 0 si todo pasó y con 1 si algo falló.
"""

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Error as ErrorDePlaywright
from playwright.sync_api import TimeoutError as TiempoAgotado
from playwright.sync_api import sync_playwright

URL = os.environ.get("RECORRIDO_URL", "http://localhost:5173").rstrip("/")
RAIZ = Path(__file__).resolve().parents[2]
DIAGNOSTICO = RAIZ / "frontend" / "herramientas" / "diagnostico-responsive.js"

# Los tamaños de `backend/capturas_responsive.py` (SPEC-022), en el orden del criterio H10.
TAMANOS = [(320, 568), (375, 812), (768, 1024), (812, 375), (1366, 768)]
# Desde `sm` (40rem) la hoja es un panel centrado; por debajo, sube desde abajo.
ANCHO_SM = 640

CLAVES_HOJA = [
    "texto-cerrar", "texto-agregar-al-pedido", "texto-en-el-pedido",
    "texto-reintentar", "texto-plato-no-disponible",
]
ID_INEXISTENTE = 987654321
# El menú se refresca cada 60 s (SPEC-017); H13 da 65.
ESPERA_REFRESCO_MS = 66_000

DIALOGO = "dialog[open]"
PIE = f"{DIALOGO} footer"

# --- Etapa 6 ---
INTERRUPTOR_AR = "realidad-aumentada-activa"
# Los textos del visor y de la AR que se ven desde la etapa 6 (H11, K3). La insignia, «Copiar
# enlace» y su nota llegan con la etapa 8.
CLAVES_AR = [
    "texto-ver-en-3d", "texto-ver-en-tu-mesa", "texto-ar-preparando", "texto-ar-ayuda-mesa",
    "texto-ar-aviso-presentacion", "texto-ar-instrucciones-3d", "texto-ar-cargando", "texto-ar-error",
    "texto-ar-no-compatible", "texto-ar-fallo-camara", "texto-ar-volver-a-intentar",
    "texto-ar-aviso-recarga", "texto-ar-qr", "texto-ar-salir", "texto-ar-alt",
]
CLAVES_AR_ETAPA_8 = ["texto-insignia-3d", "texto-ar-copiar-enlace", "texto-ar-enlace-copiado",
                     "texto-ar-abrir-en-navegador"]
# Las doce posiciones que anuncia model-viewer 4.4.0 al girar el plato (A11).
POSICIONES_A11Y = {f"{altura}{lado}" for altura in ("upper-", "", "lower-")
                   for lado in ("front", "right", "back", "left")}
# Lo que se descarga al pedir el 3D: el componente, la librería y el modelo (R1).
PIDE_EL_VISOR = re.compile(r"model-viewer|VisorModelo3D|\.glb(?:\?|$)")
# Las fuentes del tema (SPEC-007) vienen de Google Fonts desde antes de esta spec; no son del visor.
FUENTES_DEL_TEMA = re.compile(r"^https://fonts\.(?:googleapis|gstatic)\.com/")
LISTA_DE_PLATOS = re.compile(r"/api/platos/\?")
AGENTE_IOS_15_4 = ("Mozilla/5.0 (iPhone; CPU iPhone OS 15_4 like Mac OS X) AppleWebKit/605.1.15 "
                   "(KHTML, like Gecko) Version/15.4 Mobile/15E148 Safari/604.1")
AGENTE_IOS_17 = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
                 "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")
# WebGL por software en Chromium sin ventana: sin esto el visor no dibuja nada.
ARGUMENTOS_CHROMIUM = ["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"]
VISOR = f"{DIALOGO} model-viewer"
ICONO_AR = f"{DIALOGO} button[aria-pressed]"
BOTON_MESA = f"{VISOR} [slot=ar-button]"
BLOQUE_QR = f"{DIALOGO} section"
CARGA_MAXIMA_MS = 30_000

# Lo que hace model-viewer en un equipo con AR: `canActivateAR` pasa a verdadero y la ranura de
# su botón recibe la clase `enabled`. El visor se entera por esa clase (D27).
SIMULAR_AR = """() => {
  const mv = document.querySelector('dialog[open] model-viewer');
  Object.defineProperty(mv, 'canActivateAR', { configurable: true, get: () => true });
  mv.shadowRoot.querySelector('.slot.ar-button').classList.add('enabled');
}"""


# --- La API, con lo mismo que usaría el panel -----------------------------------------------

class Api:
    def __init__(self, token=None):
        self.token = token

    def __call__(self, metodo, ruta, datos=None):
        cabeceras = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            cabeceras["Authorization"] = f"Token {self.token}"
        cuerpo = None if datos is None else json.dumps(datos).encode()
        pedido = urllib.request.Request(f"{URL}/api{ruta}", data=cuerpo, method=metodo, headers=cabeceras)
        try:
            with urllib.request.urlopen(pedido, timeout=30) as respuesta:
                texto = respuesta.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{metodo} {ruta} respondió {e.code}: {e.read()[:300]!r}") from None
        return json.loads(texto) if texto else None


def variable(nombre):
    valor = os.environ.get(nombre)
    if not valor:
        raise SystemExit(f"Falta la variable de entorno {nombre}: ver el comentario al inicio del archivo.")
    return valor


def iniciar_sesion(usuario, clave):
    return Api(Api()("POST", "/auth/login/", {"username": usuario, "password": clave})["token"])


# --- Resultados ------------------------------------------------------------------------------

class Resultados:
    def __init__(self):
        self.filas = []

    @contextmanager
    def criterio(self, codigo, donde, que, pagina=None):
        try:
            yield
        except (AssertionError, ErrorDePlaywright, RuntimeError) as e:
            motivo = (str(e).strip().splitlines() or ["(sin detalle)"])[0][:240]
            self.filas.append((codigo, donde, que, False, motivo))
            print(f"  ✗ {codigo:6} {donde:10} {que} — {motivo}")
            if pagina is not None:
                cerrar_lo_que_quedo(pagina)
        else:
            self.filas.append((codigo, donde, que, True, ""))
            print(f"  ✓ {codigo:6} {donde:10} {que}")

    def nota(self, codigo, que):
        print(f"  · {codigo:6} {'':10} {que}")

    @property
    def fallas(self):
        return [f for f in self.filas if not f[3]]


def cerrar_lo_que_quedo(pagina):
    """Tras una revisión fallida, la hoja abierta no debe arrastrar a las siguientes."""
    try:
        if pagina.locator("dialog").count():
            pagina.keyboard.press("Escape")
            pagina.wait_for_function("() => !document.querySelector('dialog')", timeout=3000)
    except ErrorDePlaywright:
        abrir_menu(pagina)


def afirmar(condicion, motivo):
    if not condicion:
        raise AssertionError(motivo)


def esperar(pagina, js, motivo, arg=None, tiempo=5000):
    """Espera a que la función de página dé verdadero; si no, falla con el motivo en palabras."""
    try:
        pagina.wait_for_function(js, arg=arg, timeout=tiempo)
    except TiempoAgotado:
        raise AssertionError(motivo) from None


# --- La página -------------------------------------------------------------------------------

def abrir_menu(pagina, ruta="/", espera="networkidle"):
    # Con un modelo que no termina de llegar (etapa 6) la red nunca queda quieta: `espera="load"`.
    pagina.goto(URL + ruta, wait_until=espera)
    esperar(pagina, "() => document.querySelector('#menu article')", f"El menú no cargó en {ruta}", tiempo=15000)


def consulta(pagina):
    return urllib.parse.parse_qs(urllib.parse.urlparse(pagina.url).query)


def ruta_actual(pagina):
    return urllib.parse.urlparse(pagina.url).path


def hoja_abierta(pagina, nombre):
    """Espera la hoja abierta y quieta, y revisa que se anuncie como diálogo con el nombre del plato."""
    # Quieta de verdad: Vue da la entrada por terminada con los eventos del diálogo, y el panel
    # puede seguir un cuadro más en scale(0,99998), que mide la ✕ en 43,999 px (H10).
    esperar(
        pagina,
        """() => {
          const d = document.querySelector('dialog[open]');
          return d && !/hoja-enter/.test(d.className)
            && getComputedStyle(d.querySelector('.hoja-panel')).transform === 'none';
        }""",
        f"No se abrió la hoja de «{nombre}»",
    )
    afirmar(pagina.get_by_role("dialog", name=nombre, exact=True).count() == 1,
            f"La hoja abierta no se anuncia como diálogo con el nombre «{nombre}»")


def hoja_cerrada(pagina):
    esperar(pagina, "() => !document.querySelector('dialog')", "La hoja no se cerró")


def foco_en_el_nombre(pagina, plato_id):
    esperar(
        pagina,
        "(id) => document.activeElement === document.querySelector(`#plato-${id} [aria-haspopup=dialog]`)",
        "El foco no volvió al nombre del plato en su tarjeta",
        arg=plato_id, tiempo=3000,
    )


def foto(pagina, plato_id):
    return pagina.locator(f'#plato-{plato_id} figure > button[aria-hidden="true"]')


def nombre(pagina, plato_id):
    return pagina.locator(f"#plato-{plato_id} h3 button")


def boton_mas(pagina, plato_id):
    return pagina.locator(f"#plato-{plato_id} figure > button:not([aria-hidden])")


def boton_cerrar(pagina, datos):
    return pagina.locator(f'{DIALOGO} button[aria-label="{datos.config["texto-cerrar"]}"]')


def texto_pie(pagina):
    return " ".join((pagina.locator(PIE).text_content() or "").split())


def carta_a_la_vista(pagina, plato_id):
    esperar(
        pagina,
        """(id) => {
          const r = document.getElementById(`plato-${id}`)?.getBoundingClientRect();
          return r && r.top >= 0 && r.top < innerHeight - 40;
        }""",
        "La página no quedó en la tarjeta del plato",
        arg=plato_id, tiempo=4000,
    )


def contador_flotante(pagina):
    boton = pagina.locator("button", has_text="Ver pedido")
    return int(boton.locator("span").text_content()) if boton.count() else 0


def instalar_medidor_de_transicion(pagina):
    """Anota la duración de la transición de la hoja mientras entra (H9)."""
    pagina.evaluate("""() => {
      window.__duraciones = [];
      new MutationObserver(() => {
        const d = document.querySelector('dialog');
        if (!d || !d.classList.contains('hoja-enter-active')) return;
        const panel = d.querySelector('.hoja-panel');
        for (const el of [d, panel]) {
          for (const t of getComputedStyle(el).transitionDuration.split(',')) {
            window.__duraciones.push(parseFloat(t));
          }
        }
      }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
    }""")


# --- Los datos del recorrido -----------------------------------------------------------------

@dataclass
class Datos:
    config: dict
    plato: dict     # disponible y con todo: foto, descripción, alérgenos, métricas, etiquetas
    agotado: dict
    otro: dict      # otro plato disponible, para H13
    promo: dict
    mesa: str
    con_modelo: dict | None = None  # un plato con modelo 3D publicado (etapa 6)
    sin_modelo: dict | None = None  # un plato sin modelo, para A15


def preparar(admin, cocina, deshacer):
    publico = Api()
    platos = publico("GET", "/platos/?page_size=200")["results"]
    solo_platos = [p for p in platos if p["tipo"] == "plato"]
    completos = [
        p for p in solo_platos
        if p["disponible"] and p["foto"] and p["descripcion"] and p["alergenos"]
        and p["estadisticas"] and p["etiquetas"]
    ]
    afirmar(completos, "Hace falta un plato disponible con foto, descripción, alérgenos, métricas y etiquetas")
    # El de nombre más largo: el peor caso para el diseño (H10).
    plato = max(completos, key=lambda p: len(p["nombre"]))
    otro = next(p for p in solo_platos if p["disponible"] and p["id"] != plato["id"])

    agotado = next((p for p in solo_platos if not p["disponible"]), None)
    if agotado is None:
        agotado = next(p for p in solo_platos if p["disponible"] and p["id"] not in (plato["id"], otro["id"]))
        cocina("POST", f"/platos/{agotado['id']}/disponibilidad/", {"disponible": False})
        deshacer.append(lambda i=agotado["id"]: cocina("POST", f"/platos/{i}/disponibilidad/", {"disponible": True}))

    # Una promo de prueba, vigente desde ayer todos los días, que se borra al terminar.
    ayer = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    creada = admin("POST", "/platos/", {
        "tipo": "promocion", "nombre": "Combo del recorrido", "precio": 25000,
        "descripcion": "", "activa": True, "vigente_desde": ayer, "dias_semana": list(range(7)),
        "componentes": [
            {"cantidad": 2, "nombre": "Arepa de choclo", "especificacion": "Con queso campesino"},
            {"cantidad": 1, "nombre": "Limonada de coco", "especificacion": ""},
        ],
    })
    deshacer.append(lambda i=creada["id"]: admin("DELETE", f"/platos/{i}/"))
    promo = next((p for p in publico("GET", "/platos/?page_size=200")["results"] if p["id"] == creada["id"]), None)
    afirmar(promo, "La promo de prueba no sale en el menú público")

    mesas = admin("GET", "/mesas-admin/?page_size=100")["results"]
    mesa = next(m["codigo"] for m in mesas if m["activa"])
    encender_ar(admin, deshacer)
    config = publico("GET", "/configuracion/publica/")
    faltan = [c for c in CLAVES_HOJA + CLAVES_AR if c not in config]
    afirmar(not faltan, f"Faltan textos en la configuración (¿migraciones 0009 y 0010?): {faltan}")

    # Etapa 6: con el interruptor general en Sí, la API trae `modelo_3d` de los platos publicados.
    platos = publico("GET", "/platos/?page_size=200")["results"]
    con_modelo = next((p for p in platos if p["modelo_3d"]), None)
    sin_modelo = next((p for p in platos if p["tipo"] == "plato" and not p["modelo_3d"] and p["foto"]), None)
    return Datos(config=config, plato=plato, agotado=agotado, otro=otro, promo=promo, mesa=mesa,
                 con_modelo=con_modelo, sin_modelo=sin_modelo)


def parametros_de_configuracion(admin):
    return {p["clave"]: p for p in admin("GET", "/configuracion/?page_size=100")["results"]}


def encender_ar(admin, deshacer):
    """El interruptor general en Sí mientras corre el recorrido (spec §11); al final, como estaba."""
    interruptor = parametros_de_configuracion(admin).get(INTERRUPTOR_AR)
    afirmar(interruptor, "Falta el interruptor «Realidad aumentada en el menú» (¿migración 0009?)")
    if interruptor["valor"] != "si":
        poner_interruptor(admin, interruptor, "si")
        deshacer.append(lambda: poner_interruptor(admin, interruptor, interruptor["valor"]))


def poner_interruptor(admin, interruptor, valor):
    admin("PATCH", f"/configuracion/{interruptor['id']}/", {"valor": valor})


# --- Las revisiones por tamaño ---------------------------------------------------------------

def revisar_tamano(navegador, ancho, alto, datos, res, capturas):
    donde = f"{ancho}×{alto}"
    print(f"\n{donde}")
    ctx = navegador.new_context(viewport={"width": ancho, "height": alto})
    pagina = ctx.new_page()
    pid, pnombre = datos.plato["id"], datos.plato["nombre"]
    try:
        abrir_menu(pagina)

        with res.criterio("H1", donde, "la foto y el nombre abren la hoja, desde abajo o centrada", pagina):
            foto(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            afirmar(consulta(pagina).get("plato") == [str(pid)], f"La dirección no lleva ?plato={pid}")
            panel = pagina.locator(f"{DIALOGO} .hoja-panel").bounding_box()
            if ancho < ANCHO_SM:
                afirmar(abs(panel["y"] + panel["height"] - alto) <= 1, "En el teléfono la hoja no queda abajo")
            else:
                centro = panel["y"] + panel["height"] / 2
                afirmar(abs(centro - alto / 2) <= 2, "Desde sm la hoja no queda centrada")
            boton_cerrar(pagina, datos).click()
            hoja_cerrada(pagina)
            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            boton_cerrar(pagina, datos).click()
            hoja_cerrada(pagina)

        with res.criterio("H3", donde, "nombre, precio, foto, descripción, alérgenos, métricas y etiquetas", pagina):
            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            hoja = pagina.locator(DIALOGO)
            texto = " ".join((hoja.text_content() or "").split())
            precio = " ".join((pagina.locator(f"#plato-{pid} .whitespace-nowrap").first.text_content() or "").split())
            esperados = [pnombre, precio, datos.plato["descripcion"], datos.plato["alergenos"],
                         *(v for par in datos.plato["estadisticas"] for v in par), *datos.plato["etiquetas"]]
            faltan = [e for e in esperados if e not in texto]
            afirmar(not faltan, f"Faltan en la hoja: {faltan}")
            afirmar(hoja.locator(f'img[src="{datos.plato["foto"]}"]').count() == 1, "La hoja no muestra la foto")

        with res.criterio("H5", donde, "Tab no sale de la hoja y el menú de fondo no se desplaza", pagina):
            # Después del último control de un diálogo modal, Chrome lleva el foco a su propia
            # interfaz (en la página se ve como `document.body`) y de ahí vuelve al primero de
            # la hoja: nunca a la página de fondo.
            for _ in range(10):
                pagina.keyboard.press("Tab")
                dentro = pagina.evaluate(
                    "() => document.querySelector('dialog[open]').contains(document.activeElement)"
                    " || document.activeElement === document.body")
                afirmar(dentro, "Con Tab, el foco salió de la hoja")
            antes = pagina.evaluate("() => scrollY")
            pagina.mouse.move(4, 4)
            pagina.mouse.wheel(0, 900)
            caja = pagina.locator(f"{DIALOGO} .hoja-panel").bounding_box()
            pagina.mouse.move(caja["x"] + caja["width"] / 2, caja["y"] + caja["height"] * 0.6)
            pagina.mouse.wheel(0, 900)
            pagina.wait_for_timeout(400)
            afirmar(pagina.evaluate("() => scrollY") == antes, "El menú de fondo se desplazó con la hoja abierta")

        with res.criterio("H4", donde, "Escape, la ✕, tocar fuera y atrás la cierran; el foco vuelve al nombre", pagina):
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)
            foco_en_el_nombre(pagina, pid)
            afirmar("plato" not in consulta(pagina), "Escape dejó ?plato en la dirección")

            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            boton_cerrar(pagina, datos).click()
            hoja_cerrada(pagina)
            foco_en_el_nombre(pagina, pid)

            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            # Arrastrar desde el panel y soltar en el fondo NO la cierra.
            caja = pagina.locator(f"{DIALOGO} .hoja-panel").bounding_box()
            pagina.mouse.move(caja["x"] + caja["width"] / 2, caja["y"] + caja["height"] / 2)
            pagina.mouse.down()
            pagina.mouse.move(4, 4, steps=6)
            pagina.mouse.up()
            pagina.wait_for_timeout(400)
            afirmar(pagina.locator(DIALOGO).count() == 1, "Arrastrar desde el panel y soltar fuera la cerró")
            pagina.mouse.click(4, 4)
            hoja_cerrada(pagina)
            foco_en_el_nombre(pagina, pid)

            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            pagina.go_back()
            hoja_cerrada(pagina)
            foco_en_el_nombre(pagina, pid)
            afirmar("plato" not in consulta(pagina) and ruta_actual(pagina) == "/",
                    f"Atrás no dejó el menú sin la hoja: {pagina.url}")

        with res.criterio("H2", donde, "«+» agrega sin abrir la hoja y conserva el nombre del plato", pagina):
            mas = boton_mas(pagina, pid)
            etiqueta = mas.get_attribute("aria-label")
            afirmar(etiqueta == f"{pnombre}: {datos.config['texto-agregar-al-pedido']}",
                    f"El «+» se llama «{etiqueta}»")
            mas.click()
            pagina.wait_for_timeout(500)
            afirmar(pagina.locator("dialog").count() == 0, "El «+» abrió la hoja")
            afirmar("plato" not in consulta(pagina), "El «+» cambió la dirección")
            afirmar(mas.text_content().strip() == "1", "El «+» no muestra 1 en el pedido")

        with res.criterio("H12", donde, "«Agregar al pedido» suma uno, cierra y al reabrir dice cuántos van", pagina):
            flotante = contador_flotante(pagina)
            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            en_el_pedido = datos.config["texto-en-el-pedido"]
            afirmar(f"· 1 {en_el_pedido}" in texto_pie(pagina), f"El pie dice «{texto_pie(pagina)}»")
            pagina.locator(f"{PIE} button").click()
            hoja_cerrada(pagina)
            afirmar("plato" not in consulta(pagina), "Agregar no quitó ?plato de la dirección")
            afirmar(boton_mas(pagina, pid).text_content().strip() == "2", "El «+» no subió a 2")
            esperar(pagina, "(n) => { const b = [...document.querySelectorAll('button')].find((x) => /Ver pedido/.test(x.textContent));"
                            " return b && Number(b.querySelector('span').textContent) === n; }",
                    "El botón flotante no subió", arg=flotante + 1)
            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            afirmar(f"· 2 {en_el_pedido}" in texto_pie(pagina), f"Al reabrir, el pie dice «{texto_pie(pagina)}»")

        with res.criterio("H10", donde, "sin desborde ni cortes, todo ≥ 44 px, la ✕ y el pie a la vista", pagina):
            pagina.add_script_tag(path=str(DIAGNOSTICO))
            revisar_diagnostico(pagina, ancho, alto, datos, "plato")
            if capturas:
                pagina.screenshot(path=str(capturas / f"hoja-plato-{ancho}x{alto}.png"))
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)

        with res.criterio("H8", donde, "el plato agotado dice «Agotado hoy» y no deja agregar", pagina):
            aid = datos.agotado["id"]
            foto(pagina, aid).click()
            hoja_abierta(pagina, datos.agotado["nombre"])
            afirmar(texto_pie(pagina) == datos.config["texto-plato-agotado"], f"El pie dice «{texto_pie(pagina)}»")
            afirmar(pagina.locator(f"{PIE} button").count() == 0, "La hoja de un agotado tiene botón de agregar")
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)

        with res.criterio("H3", donde, "la promo abre por foto, nombre y «Ver qué incluye» con lo que incluye", pagina):
            revisar_promo(pagina, ancho, alto, datos, capturas)
    finally:
        ctx.close()


def revisar_diagnostico(pagina, ancho, alto, datos, que):
    d = pagina.evaluate("() => window.__diag()")
    afirmar(d["ov"] == 0, f"Desborde horizontal de {d['ov']} px con la hoja de {que} abierta")
    afirmar(d["nCortado"] == 0, f"Texto cortado con la hoja de {que} abierta: {d['cortado']}")
    afirmar(d["bajo44"] == 0, f"Tocables bajo 44 px con la hoja de {que} abierta: {d['peores']}")
    for etiqueta, loc in (("la ✕", boton_cerrar(pagina, datos)), ("el pie", pagina.locator(PIE))):
        caja = loc.bounding_box()
        afirmar(caja and caja["x"] >= 0 and caja["y"] >= 0
                and caja["x"] + caja["width"] <= ancho + 0.5 and caja["y"] + caja["height"] <= alto + 0.5,
                f"{etiqueta} de la hoja de {que} no queda entera a la vista: {caja}")


def revisar_promo(pagina, ancho, alto, datos, capturas):
    """SPEC-023 sigue cumpliéndose: la promo, de primera, abre su hoja con todo lo que incluye."""
    promo = datos.promo
    pid = promo["id"]
    primero = pagina.locator("#menu h2").first.text_content().strip()
    afirmar(primero == (datos.config.get("titulo-promociones") or "Promociones"),
            f"La sección de promociones no es la primera: «{primero}»")
    ver = pagina.locator(f"#plato-{pid} button", has_text=datos.config.get("texto-ver-promo") or "Ver qué incluye")
    for como, control in (("la foto", foto(pagina, pid)), ("el nombre", nombre(pagina, pid)), ("«Ver qué incluye»", ver)):
        control.click()
        hoja_abierta(pagina, promo["nombre"])
        texto = " ".join((pagina.locator(DIALOGO).text_content() or "").split())
        incluye = datos.config.get("texto-promo-incluye") or "Incluye"
        faltan = [t for t in (incluye, *(c["nombre"] for c in promo["componentes"]),
                              *(c["especificacion"] for c in promo["componentes"] if c["especificacion"]))
                  if t not in texto]
        afirmar(not faltan, f"Abierta con {como}, a la hoja de la promo le faltan: {faltan}")
        afirmar(pagina.locator(f"{DIALOGO} :is(input, select, textarea)").count() == 0,
                "La hoja de la promo ofrece cambiar algo")
        if como == "la foto":
            revisar_diagnostico(pagina, ancho, alto, datos, "promo")
            if capturas:
                pagina.screenshot(path=str(capturas / f"hoja-promo-{ancho}x{alto}.png"))
        pagina.keyboard.press("Escape")
        hoja_cerrada(pagina)
        foco_en_el_nombre(pagina, pid)
    nombre(pagina, pid).click()
    hoja_abierta(pagina, promo["nombre"])
    pagina.locator(f"{PIE} button").click()
    hoja_cerrada(pagina)
    afirmar(boton_mas(pagina, pid).text_content().strip() == "1", "Agregar la promo desde su hoja no la sumó")


def revisar_enlaces(navegador, ancho, alto, datos, res):
    donde = f"{ancho}×{alto}"
    ctx = navegador.new_context(viewport={"width": ancho, "height": alto})
    pagina = ctx.new_page()
    pid, pnombre = datos.plato["id"], datos.plato["nombre"]
    try:
        with res.criterio("H6", donde, "/?plato=<id> abre la hoja; al cerrarla, el menú en su tarjeta"):
            abrir_menu(pagina, f"/?plato={pid}")
            hoja_abierta(pagina, pnombre)
            boton_cerrar(pagina, datos).click()
            hoja_cerrada(pagina)
            afirmar("plato" not in consulta(pagina) and ruta_actual(pagina) == "/",
                    f"Al cerrar quedó en {pagina.url}")
            afirmar(pagina.url.startswith(URL), f"Al cerrar salió del sitio: {pagina.url}")
            carta_a_la_vista(pagina, pid)

        with res.criterio("H6", donde, "entrando por enlace, atrás la cierra y deja el menú"):
            abrir_menu(pagina, f"/?plato={pid}")
            hoja_abierta(pagina, pnombre)
            pagina.go_back()
            hoja_cerrada(pagina)
            afirmar(pagina.url.startswith(URL) and ruta_actual(pagina) == "/" and "plato" not in consulta(pagina),
                    f"Atrás dejó {pagina.url}")
            carta_a_la_vista(pagina, pid)

        with res.criterio("H6", donde, "/m/<codigo>?plato=<id> pasa a /mesa, abre la hoja y al cerrarla queda la mesa"):
            abrir_menu(pagina, f"/m/{datos.mesa}?plato={pid}")
            hoja_abierta(pagina, pnombre)
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)
            afirmar(ruta_actual(pagina) == "/mesa" and "plato" not in consulta(pagina),
                    f"Al cerrar quedó en {pagina.url}")
            carta_a_la_vista(pagina, pid)

        with res.criterio("H7", donde, "un plato que ya no está: el menú con el aviso, sin hoja"):
            abrir_menu(pagina, f"/?plato={ID_INEXISTENTE}")
            esperar(pagina, "(t) => document.querySelector('[role=status]')?.textContent.trim() === t",
                    "No salió el aviso configurado", arg=datos.config["texto-plato-no-disponible"])
            afirmar(pagina.locator("dialog").count() == 0, "Se abrió una hoja")
            afirmar("plato" not in consulta(pagina), "La dirección sigue con ?plato")
    finally:
        ctx.close()


def revisar_movimiento(navegador, ancho, alto, datos, res):
    donde = f"{ancho}×{alto}"
    with res.criterio("H9", donde, "con prefers-reduced-motion la hoja aparece sin moverse"):
        maximos = {}
        for preferencia in ("no-preference", "reduce"):
            ctx = navegador.new_context(viewport={"width": ancho, "height": alto}, reduced_motion=preferencia)
            pagina = ctx.new_page()
            try:
                abrir_menu(pagina)
                instalar_medidor_de_transicion(pagina)
                nombre(pagina, datos.plato["id"]).click()
                hoja_abierta(pagina, datos.plato["nombre"])
                medidas = pagina.evaluate("() => window.__duraciones")
                afirmar(medidas, "No se pudo medir la transición de la hoja")
                maximos[preferencia] = max(medidas)
            finally:
                ctx.close()
        # El testigo: sin la preferencia, la hoja sí se mueve (si no, la medida no probaría nada).
        afirmar(maximos["no-preference"] >= 0.2, f"Sin la preferencia la transición dura {maximos['no-preference']} s")
        afirmar(maximos["reduce"] < 0.01, f"Con reduced-motion la transición dura {maximos['reduce']} s")


def revisar_agotar_en_vivo(navegador, datos, cocina, res):
    """H13: con la hoja abierta, cocina agota el plato y el pie cambia en el siguiente refresco."""
    ctx = navegador.new_context(viewport={"width": 375, "height": 812})
    pagina = ctx.new_page()
    oid, onombre = datos.otro["id"], datos.otro["nombre"]
    try:
        with res.criterio("H13", "375×812", "agotado desde cocina, el pie pasa a «Agotado hoy» sin cerrarse"):
            abrir_menu(pagina)
            nombre(pagina, oid).click()
            hoja_abierta(pagina, onombre)
            cocina("POST", f"/platos/{oid}/disponibilidad/", {"disponible": False})
            esperar(pagina, "(t) => document.querySelector('dialog[open] footer')?.textContent.trim() === t",
                    "En 65 s el pie no pasó a «Agotado hoy»", arg=datos.config["texto-plato-agotado"],
                    tiempo=ESPERA_REFRESCO_MS)
            afirmar(pagina.locator(DIALOGO).count() == 1, "La hoja se cerró al agotarse el plato")
            afirmar(consulta(pagina).get("plato") == [str(oid)], "La dirección perdió ?plato")
    finally:
        cocina("POST", f"/platos/{oid}/disponibilidad/", {"disponible": True})
        ctx.close()


def revisar_textos(navegador, datos, admin, res):
    """H11: cambiar cada texto de la hoja por la API se ve al recargar el menú."""
    parametros = {p["clave"]: p for p in admin("GET", "/configuracion/?page_size=100")["results"]}
    marcas = {clave: f"Recorrido {clave}" for clave in CLAVES_HOJA}
    ctx = navegador.new_context(viewport={"width": 375, "height": 812})
    pagina = ctx.new_page()
    pid, pnombre = datos.plato["id"], datos.plato["nombre"]
    try:
        for clave, marca in marcas.items():
            admin("PATCH", f"/configuracion/{parametros[clave]['id']}/", {"valor": marca})

        with res.criterio("H11", "375×812", "texto-cerrar: el nombre de la ✕"):
            abrir_menu(pagina, f"/?plato={pid}")
            hoja_abierta(pagina, pnombre)
            afirmar(pagina.locator(f'{DIALOGO} button[aria-label="{marcas["texto-cerrar"]}"]').count() == 1,
                    "La ✕ no tomó el texto nuevo")
        with res.criterio("H11", "375×812", "texto-agregar-al-pedido: el pie y el nombre del «+»"):
            afirmar(texto_pie(pagina) == marcas["texto-agregar-al-pedido"], f"El pie dice «{texto_pie(pagina)}»")
            etiqueta = boton_mas(pagina, pid).get_attribute("aria-label")
            afirmar(etiqueta == f"{pnombre}: {marcas['texto-agregar-al-pedido']}", f"El «+» se llama «{etiqueta}»")
        with res.criterio("H11", "375×812", "texto-en-el-pedido: «· N …» en el pie"):
            pagina.locator(f"{PIE} button").click()
            hoja_cerrada(pagina)
            nombre(pagina, pid).click()
            hoja_abierta(pagina, pnombre)
            esperado = f"· 1 {marcas['texto-en-el-pedido']}"
            afirmar(esperado in texto_pie(pagina), f"El pie dice «{texto_pie(pagina)}»")
        with res.criterio("H11", "375×812", "texto-plato-no-disponible: el aviso"):
            abrir_menu(pagina, f"/?plato={ID_INEXISTENTE}")
            esperar(pagina, "(t) => document.querySelector('[role=status]')?.textContent.trim() === t",
                    "El aviso no tomó el texto nuevo", arg=marcas["texto-plato-no-disponible"])
        res.nota("H11", "texto-reintentar: lo muestra el visor 3D; se revisa con los textos de la AR (etapa 6)")
    finally:
        for clave in CLAVES_HOJA:
            admin("PATCH", f"/configuracion/{parametros[clave]['id']}/", {"valor": parametros[clave]["valor"]})
        ctx.close()


# =============================================================================================
# Etapa 6 — el visor 3D y la realidad aumentada
# =============================================================================================

class MenuFalso:
    """
    Cambia `modelo_3d` de un plato en las respuestas de `GET /api/platos/` de una página, para
    probar lo que el servidor nunca entregaría: un modelo roto, uno con Draco, uno que no termina
    de llegar. Con `modelo` en SIN_CAMBIO, la respuesta pasa tal cual; con None, sin modelo.
    """

    SIN_CAMBIO = object()

    def __init__(self, pagina, plato_id, modelo=SIN_CAMBIO):
        self.plato_id = plato_id
        self.modelo = modelo
        self.pedidos = 0
        pagina.route(LISTA_DE_PLATOS, self._responder)

    def _responder(self, ruta):
        self.pedidos += 1
        respuesta = ruta.fetch()
        if self.modelo is MenuFalso.SIN_CAMBIO:
            ruta.fulfill(response=respuesta)
            return
        datos = respuesta.json()
        for plato in datos["results"]:
            if plato["id"] == self.plato_id:
                plato["modelo_3d"] = self.modelo
                plato["modelo_3d_usdz"] = None
        ruta.fulfill(response=respuesta, json=datos)


# Las peticiones de GLB que se dejaron sin respuesta: se cortan antes de cerrar la página.
_colgadas = []


def servir_glb(pagina, nombre, cuerpo=None):
    """Sirve un GLB de prueba en /media/…; sin `cuerpo`, la petición se queda sin respuesta."""
    url = f"{URL}/media/platos/modelos/{nombre}"

    def responder(ruta):
        if cuerpo is None:
            _colgadas.append(ruta)  # el modelo sigue «cargando» hasta cerrar la página
        else:
            ruta.fulfill(status=200, body=cuerpo, content_type="model/gltf-binary")

    pagina.route(url, responder)
    return url


def cerrar(contexto_o_pagina):
    while _colgadas:
        try:
            _colgadas.pop().abort()
        except ErrorDePlaywright:
            pass  # la página ya no estaba
    contexto_o_pagina.close()


def fabricar_glb_con_draco():
    """El GLB con Draco de R4, del mismo fabricante que usan las pruebas del procesador."""
    carpeta = RAIZ / "backend" / "herramientas" / "modelos3d"
    with tempfile.TemporaryDirectory() as tmp:
        salida = Path(tmp) / "draco.glb"
        nodo = os.environ.get("RECORRIDO_NODE", "node")
        hecho = subprocess.run([nodo, "pruebas/fabricar.mjs", "draco", str(salida)], cwd=carpeta,
                               capture_output=True, text=True, timeout=120, check=False)
        afirmar(hecho.returncode == 0 and salida.exists(),
                f"No se pudo fabricar el GLB con Draco (¿npm ci en {carpeta}?): {hecho.stderr.strip()[:200]}")
        return salida.read_bytes()


def contexto(navegador, ancho=375, alto=812, **opciones):
    return navegador.new_context(viewport={"width": ancho, "height": alto}, **opciones)


def visor_cargado(pagina):
    esperar(pagina, "() => document.querySelector('dialog[open] model-viewer')?.loaded === true",
            "El modelo 3D no cargó", tiempo=CARGA_MAXIMA_MS)


def estado_del_visor(pagina):
    # `p`: model-viewer trae su propia región role=status en su shadow root, y el localizador entra ahí.
    return " ".join((pagina.locator(f"{DIALOGO} p[role=status]").text_content() or "").split())


def esperar_estado(pagina, texto, motivo, tiempo=CARGA_MAXIMA_MS):
    esperar(pagina, "(t) => (document.querySelector('dialog[open] p[role=status]')?.textContent ?? '').trim() === t",
            motivo, arg=texto, tiempo=tiempo)


def esperar_bloque_qr(pagina, texto, motivo):
    """El aviso (sin AR o de la cámara) con el QR a este plato."""
    esperar(pagina, """(t) => {
              const s = document.querySelector('dialog[open] section');
              return s && s.textContent.includes(t) && s.querySelector('img')?.complete;
            }""", motivo, arg=texto, tiempo=CARGA_MAXIMA_MS)


def solo_foto(pagina, plato, motivo):
    """La hoja muestra la foto y no el visor."""
    esperar(pagina, "() => !document.querySelector('dialog[open] model-viewer')", motivo, tiempo=3000)
    afirmar(pagina.locator(f'{DIALOGO} img[src="{plato["foto"]}"]').count() == 1, f"{motivo}: no está la foto")


def pide_el_visor(registro):
    return [u for u in registro if PIDE_EL_VISOR.search(urllib.parse.urlparse(u).path)]


def info_del_visor(pagina):
    return pagina.evaluate("""() => {
      const mv = document.querySelector('dialog[open] model-viewer');
      return {
        arScale: mv.getAttribute('ar-scale'), arModes: mv.getAttribute('ar-modes'), ar: mv.ar,
        alt: mv.alt, a11y: mv.getAttribute('a11y'), prompt: mv.getAttribute('interaction-prompt'),
        region: mv.shadowRoot.querySelector('[role=region]')?.getAttribute('aria-label'),
        etiqueta: mv.shadowRoot.querySelector('.userInput')?.getAttribute('aria-label') ?? '',
        autoRotate: mv.hasAttribute('auto-rotate'), xr: mv.hasAttribute('xr-environment'),
        orbita: mv.getAttribute('max-camera-orbit'), toque: mv.getAttribute('touch-action'),
        controles: mv.hasAttribute('camera-controls'),
        ranuras: [...mv.children].map((e) => e.getAttribute('slot')).filter(Boolean),
      };
    }""")


def orbita(pagina):
    return pagina.evaluate("""() => {
      const mv = document.querySelector('dialog[open] model-viewer');
      const o = mv.getCameraOrbit();
      return { theta: o.theta, phi: o.phi, radio: o.radius,
               anuncio: mv.shadowRoot.querySelector('#status').textContent };
    }""")


def revisar_carga_diferida(navegador, datos, res):
    """R1: lo que no se pide no se descarga (regla 3)."""
    c = datos.con_modelo
    with res.criterio("R1", "375×812", "el menú y la hoja no descargan el visor ni el modelo; el ícono sí"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            registro = []
            pagina.on("request", lambda r: registro.append(r.url))
            abrir_menu(pagina)
            nombre(pagina, c["id"]).click()
            hoja_abierta(pagina, c["nombre"])
            pagina.wait_for_timeout(1500)
            afirmar(not pide_el_visor(registro), f"Sin tocar el ícono se pidió: {pide_el_visor(registro)[:3]}")
            pagina.locator(ICONO_AR).click()
            visor_cargado(pagina)
            pedidos = pide_el_visor(registro)
            afirmar(any("model-viewer" in u for u in pedidos), "Al tocar el ícono no se pidió model-viewer")
            afirmar(any(u.endswith(".glb") for u in pedidos), "Al tocar el ícono no se pidió el modelo")
        finally:
            cerrar(ctx)

    with res.criterio("R1", "375×812", "/?plato=<id> no descarga el visor; con &vista=3d, sí"):
        for ruta, debe in ((f"/?plato={c['id']}", False), (f"/?plato={c['id']}&vista=3d", True)):
            ctx = contexto(navegador)
            try:
                pagina = ctx.new_page()
                registro = []
                pagina.on("request", lambda r, registro=registro: registro.append(r.url))
                abrir_menu(pagina, ruta)
                hoja_abierta(pagina, c["nombre"])
                if debe:
                    visor_cargado(pagina)
                else:
                    pagina.wait_for_timeout(1500)
                pedidos = pide_el_visor(registro)
                afirmar(bool(pedidos) == debe, f"{ruta}: {'no ' if debe else ''}se pidió el visor {pedidos[:3]}")
            finally:
                cerrar(ctx)


def revisar_accesibilidad(navegador, datos, res):
    """A1, A2 (en el PC) y A11: el ícono, los gestos y lo que oye el lector de pantalla."""
    c, cfg = datos.con_modelo, datos.config
    ctx = contexto(navegador, 1366, 768)
    try:
        pagina = ctx.new_page()
        with res.criterio("A1", "1366×768", "el ícono de AR solo en el plato con modelo publicado"):
            abrir_menu(pagina, f"/?plato={c['id']}")
            hoja_abierta(pagina, c["nombre"])
            icono = pagina.locator(ICONO_AR)
            afirmar(icono.count() == 1, "La hoja del plato con modelo no tiene el ícono de AR")
            afirmar(icono.get_attribute("aria-label") == cfg["texto-ver-en-3d"]
                    and icono.get_attribute("aria-pressed") == "false", "El ícono no tiene su nombre ni aria-pressed")
            caja = icono.bounding_box()
            panel = pagina.locator(f"{DIALOGO} .hoja-panel").bounding_box()
            afirmar(caja["x"] - panel["x"] < panel["width"] / 3 and caja["y"] - panel["y"] < 30,
                    "El ícono no está arriba a la izquierda")
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)
            if datos.sin_modelo:
                abrir_menu(pagina, f"/?plato={datos.sin_modelo['id']}")
                hoja_abierta(pagina, datos.sin_modelo["nombre"])
                afirmar(pagina.locator(ICONO_AR).count() == 0, "Un plato sin modelo tiene el ícono de AR")
                pagina.keyboard.press("Escape")
                hoja_cerrada(pagina)

        with res.criterio("A11", "1366×768", "texto alternativo, doce posiciones y anuncios en español; sin giro solo"):
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            info = info_del_visor(pagina)
            alt = f"{cfg['texto-ar-alt']} {c['nombre']}"
            afirmar(info["arScale"] == "fixed", f"ar-scale es «{info['arScale']}»")
            afirmar(info["arModes"] == "webxr quick-look", f"ar-modes es «{info['arModes']}»")
            afirmar(info["alt"] == alt, f"El texto alternativo es «{info['alt']}»")
            a11y = json.loads(info["a11y"] or "{}")
            faltan = sorted(POSICIONES_A11Y - a11y.keys())
            afirmar(not faltan and a11y.get("interaction-prompt"), f"Al JSON de a11y le faltan: {faltan}")
            afirmar(info["region"] == "Anuncios del visor", f"La región de anuncios se llama «{info['region']}»")
            afirmar(info["etiqueta"].startswith(alt) and "Use mouse" not in info["etiqueta"],
                    f"El visor se anuncia como «{info['etiqueta']}»")
            afirmar({"ar-button", "exit-webxr-ar-button", "poster"} <= set(info["ranuras"]),
                    f"Faltan botones propios en las ranuras (saldrían los de inglés): {info['ranuras']}")
            afirmar(not info["autoRotate"] and not info["xr"], "El visor gira solo o usa xr-environment")
            afirmar(info["prompt"] == "auto", f"Sin la preferencia, interaction-prompt es «{info['prompt']}»")

        with res.criterio("A2", "1366×768", "flechas, ratón y rueda mueven la cámara, que no baja de la mesa"):
            pagina.locator(f"{VISOR} .userInput").focus()
            pagina.wait_for_timeout(300)
            inicio = orbita(pagina)
            afirmar(inicio["anuncio"] in a11y.values(), f"Al enfocarlo anuncia «{inicio['anuncio']}»")
            for _ in range(6):
                pagina.keyboard.press("ArrowLeft")
            pagina.wait_for_timeout(1200)
            girado = orbita(pagina)
            afirmar(abs(girado["theta"] - inicio["theta"]) > 0.5, "Las flechas no giran el plato")
            afirmar(girado["anuncio"] in a11y.values(), f"Al girarlo anuncia «{girado['anuncio']}»")
            for _ in range(15):
                pagina.keyboard.press("ArrowUp")
            pagina.wait_for_timeout(1200)
            afirmar(orbita(pagina)["phi"] <= 1.5708 + 1e-3, "Con las flechas la cámara baja del plano de la mesa")
            caja = pagina.locator(VISOR).bounding_box()
            cx, cy = caja["x"] + caja["width"] / 2, caja["y"] + caja["height"] / 2
            antes = orbita(pagina)
            # Arrastrar desde el visor y soltar fuera del panel: gira, no baja de la mesa, no cierra.
            pagina.mouse.move(cx, cy)
            pagina.mouse.down()
            pagina.mouse.move(4, cy - 300, steps=15)
            pagina.mouse.up()
            pagina.wait_for_timeout(1200)
            despues = orbita(pagina)
            afirmar(abs(despues["theta"] - antes["theta"]) > 0.2, "Arrastrar con el ratón no gira el plato")
            afirmar(despues["phi"] <= 1.5708 + 1e-3, "Arrastrando, la cámara baja del plano de la mesa")
            afirmar(pagina.locator(DIALOGO).count() == 1, "Girar el visor y soltar fuera cerró la hoja")
            pagina.mouse.move(cx, cy)
            pagina.mouse.wheel(0, -600)
            pagina.wait_for_timeout(1200)
            afirmar(orbita(pagina)["radio"] < despues["radio"] * 0.9, "La rueda no acerca el plato")
    finally:
        cerrar(ctx)

    with res.criterio("A11", "375×812", "con prefers-reduced-motion, sin la animación que invita a girarlo"):
        ctx = contexto(navegador, reduced_motion="reduce")
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            esperar(pagina, "() => document.querySelector('dialog[open] model-viewer')", "No se montó el visor")
            prompt = pagina.locator(VISOR).get_attribute("interaction-prompt")
            afirmar(prompt == "none", f"Con reduced-motion, interaction-prompt es «{prompt}»")
        finally:
            cerrar(ctx)


def revisar_carga_y_errores(navegador, datos, res):
    """A10, A13 y R4: mientras carga, si falla, si se vuelve a la foto, y sin CDN."""
    c, cfg = datos.con_modelo, datos.config

    with res.criterio("A10", "375×812", "mientras carga: la foto, el progreso y «Cargando…»"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            MenuFalso(pagina, c["id"], servir_glb(pagina, "recorrido-lento.glb"))
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d", espera="load")
            hoja_abierta(pagina, c["nombre"])
            esperar_estado(pagina, cfg["texto-ar-cargando"], "No dice que está cargando")
            esperar(pagina, """(foto) => {
                      const mv = document.querySelector('dialog[open] model-viewer');
                      const img = mv?.querySelector('[slot=poster] img');
                      return img?.getAttribute('src') === foto && img.getBoundingClientRect().height > 0
                        && mv.shadowRoot.querySelector('.slot.poster.show')
                        && mv.shadowRoot.querySelector('#default-progress-bar .bar');
                    }""", "Mientras carga no se ven la foto y la barra de progreso", arg=c["foto"], tiempo=15000)
        finally:
            cerrar(ctx)

    with res.criterio("A10", "375×812", "si falla: el mensaje y «Reintentar», que vuelve a pedir el menú"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            menu = MenuFalso(pagina, c["id"], servir_glb(pagina, "recorrido-roto.glb", b"esto no es un GLB"))
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            esperar_estado(pagina, cfg["texto-ar-error"], "Un modelo roto no muestra el error")
            reintentar = pagina.locator(f"{DIALOGO} button", has_text=cfg["texto-reintentar"])
            afirmar(reintentar.count() == 1, "No está el botón «Reintentar»")
            # El menú ahora trae el modelo de verdad: «Reintentar» lo pide y carga el nuevo.
            menu.modelo = MenuFalso.SIN_CAMBIO
            antes = menu.pedidos
            reintentar.click()
            visor_cargado(pagina)
            afirmar(menu.pedidos > antes, "«Reintentar» no volvió a pedir GET /api/platos/")
            esperar_estado(pagina, "", "Después de cargar, sigue el mensaje de carga o de error", tiempo=5000)
            # `src` va como propiedad del elemento, no como atributo.
            src = pagina.evaluate("() => document.querySelector('dialog[open] model-viewer').src")
            afirmar(src == c["modelo_3d"], f"No cargó el modelo nuevo: {src}")
        finally:
            cerrar(ctx)

    with res.criterio("A10", "375×812", "si al reintentar el plato ya no tiene modelo, vuelve a la foto sin ícono"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            menu = MenuFalso(pagina, c["id"], servir_glb(pagina, "recorrido-roto.glb", b"roto"))
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            esperar_estado(pagina, cfg["texto-ar-error"], "Un modelo roto no muestra el error")
            menu.modelo = None
            pagina.locator(f"{DIALOGO} button", has_text=cfg["texto-reintentar"]).click()
            solo_foto(pagina, c, "Sin modelo, la hoja no volvió a la foto")
            afirmar(pagina.locator(ICONO_AR).count() == 0, "Sin modelo, la hoja sigue con el ícono")
            afirmar(estado_del_visor(pagina) == "", "Sin modelo, la hoja sigue con un mensaje del visor")
            afirmar(pagina.locator(f"{PIE} button").count() == 1, "La hoja dejó de funcionar")
        finally:
            cerrar(ctx)

    with res.criterio("A13", "375×812", "tocar otra vez el ícono mientras carga vuelve a la foto"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            MenuFalso(pagina, c["id"], servir_glb(pagina, "recorrido-lento.glb"))
            abrir_menu(pagina, f"/?plato={c['id']}")
            hoja_abierta(pagina, c["nombre"])
            pagina.locator(ICONO_AR).click()
            esperar(pagina, "() => document.querySelector('dialog[open] model-viewer')", "No se montó el visor",
                    tiempo=15000)
            esperar_estado(pagina, cfg["texto-ar-cargando"], "No dice que está cargando")
            afirmar(pagina.locator(ICONO_AR).get_attribute("aria-pressed") == "true", "El ícono no queda presionado")
            pagina.locator(ICONO_AR).click()
            solo_foto(pagina, c, "Tocar otra vez el ícono no volvió a la foto")
            afirmar(pagina.locator(ICONO_AR).get_attribute("aria-pressed") == "false", "El ícono sigue presionado")
            afirmar(estado_del_visor(pagina) == "", "Con la foto, sigue el mensaje de carga")
        finally:
            cerrar(ctx)

    with res.criterio("A14", "375×812", "(en el PC) con la hoja en 3D, el refresco monta el archivo nuevo o vuelve a la foto"):
        with urllib.request.urlopen(c["modelo_3d"], timeout=30) as respuesta:
            glb = respuesta.read()
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            menu = MenuFalso(pagina, c["id"])
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            # Lo que pasa al reescalar o reemplazar: el siguiente refresco trae otra dirección.
            # El refresco de 60 s se adelanta con el que hace el menú al volver a la pestaña.
            nueva = servir_glb(pagina, "recorrido-reescalado.glb", glb)
            menu.modelo = nueva
            pagina.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
            esperar(pagina, "(u) => { const mv = document.querySelector('dialog[open] model-viewer');"
                            " return mv?.src === u && mv.loaded; }",
                    "Con la hoja abierta, el visor no cargó el archivo nuevo", arg=nueva, tiempo=CARGA_MAXIMA_MS)
            # Lo que pasa al quitar el modelo o apagar el interruptor: vuelve a la foto, sin ícono.
            menu.modelo = None
            pagina.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
            solo_foto(pagina, c, "Sin modelo, la hoja abierta no volvió a la foto")
            afirmar(pagina.locator(ICONO_AR).count() == 0, "Sin modelo, la hoja abierta sigue con el ícono")
            afirmar(pagina.locator(DIALOGO).count() == 1, "La hoja se cerró")
        finally:
            cerrar(ctx)

    with res.criterio("R4", "375×812", "un GLB con Draco pide el decodificador a la instancia (404), nada a un CDN"):
        glb = fabricar_glb_con_draco()
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            MenuFalso(pagina, c["id"], servir_glb(pagina, "recorrido-draco.glb", glb))
            abrir_menu(pagina, f"/?plato={c['id']}")
            hoja_abierta(pagina, c["nombre"])
            pedidas, respuestas = [], []
            pagina.on("request", lambda r: pedidas.append(r.url))
            pagina.on("response", lambda r: respuestas.append((r.url, r.status)))
            pagina.locator(ICONO_AR).click()
            esperar_estado(pagina, cfg["texto-ar-error"], "El GLB con Draco no terminó en el error del visor")
            draco = [(u, s) for u, s in respuestas if "/decodificadores/draco/" in u]
            afirmar(draco, "No se pidió el decodificador de Draco a la instancia")
            afirmar(all(u.startswith(URL) and s == 404 for u, s in draco), f"El decodificador respondió: {draco}")
            externas = [u for u in pedidas if not u.startswith((URL, "data:", "blob:")) and not FUENTES_DEL_TEMA.match(u)]
            afirmar(not externas, f"Ver el plato en 3D pidió fuera de la instancia: {externas[:3]}")
        finally:
            cerrar(ctx)


def revisar_entradas(navegador, datos, admin, res):
    """A15 y A16: el QR de un plato sin modelo, el interruptor apagado y un iPhone viejo."""
    c, cfg = datos.con_modelo, datos.config

    with res.criterio("A15", "375×812", "&vista=3d de un plato sin modelo abre con la foto, sin aviso"):
        afirmar(datos.sin_modelo, "Hace falta un plato con foto y sin modelo publicado")
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            s = datos.sin_modelo
            abrir_menu(pagina, f"/?plato={s['id']}&vista=3d")
            hoja_abierta(pagina, s["nombre"])
            solo_foto(pagina, s, "Un plato sin modelo abrió con el visor")
            afirmar(estado_del_visor(pagina) == "" and pagina.locator(BLOQUE_QR).count() == 0,
                    "Un plato sin modelo muestra un aviso")
        finally:
            cerrar(ctx)

    with res.criterio("A15", "375×812", "&vista=3d con el interruptor general en No abre con la foto, sin aviso"):
        interruptor = parametros_de_configuracion(admin)[INTERRUPTOR_AR]
        poner_interruptor(admin, interruptor, "no")
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            solo_foto(pagina, c, "Con el interruptor en No abrió el visor")
            afirmar(pagina.locator(ICONO_AR).count() == 0, "Con el interruptor en No está el ícono de AR")
            afirmar(estado_del_visor(pagina) == "" and pagina.locator(BLOQUE_QR).count() == 0,
                    "Con el interruptor en No hay un aviso")
        finally:
            cerrar(ctx)
            poner_interruptor(admin, interruptor, "si")

    with res.criterio("A16", "375×812", "iPhone con iOS 15.4 y sin USDZ propio: sin «Ver en tu mesa», aviso y QR"):
        ctx = contexto(navegador, user_agent=AGENTE_IOS_15_4)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            afirmar(info_del_visor(pagina)["ar"] is False, "En iOS 15.4 sin USDZ propio, `ar` no quedó en falso")
            esperar_bloque_qr(pagina, cfg["texto-ar-no-compatible"], "En iOS 15.4 no salen el aviso y el QR")
            afirmar(not pagina.locator(BOTON_MESA).is_visible(), "En iOS 15.4 se ve «Ver en tu mesa»")
        finally:
            cerrar(ctx)
        ctx = contexto(navegador, user_agent=AGENTE_IOS_17)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            esperar(pagina, "() => document.querySelector('dialog[open] model-viewer')", "No se montó el visor")
            afirmar(info_del_visor(pagina)["ar"] is True, "En iOS 17, `ar` quedó en falso")
        finally:
            cerrar(ctx)


def revisar_camara(navegador, datos, res):
    """D28 y spec §3: la cámara que no se abre, en Android (WebXR) y en el iPhone (Quick Look)."""
    c, cfg = datos.con_modelo, datos.config
    with res.criterio("A8", "375×812", "(simulado) WebXR falla: aviso de cámara, «Volver a intentar» y QR en toda la visita"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            pagina.evaluate(SIMULAR_AR)
            # Lo que hace model-viewer cuando WebXR falla: `ar-status: failed` dentro de activateAR().
            pagina.evaluate("""() => {
              const mv = document.querySelector('dialog[open] model-viewer');
              mv.activateAR = async () => {
                mv.dispatchEvent(new CustomEvent('ar-status', { detail: { status: 'failed' } }));
              };
            }""")
            pagina.locator(BOTON_MESA).click()
            esperar_bloque_qr(pagina, cfg["texto-ar-fallo-camara"], "No salió el aviso de la cámara con el QR")
            afirmar(pagina.locator(f"{BLOQUE_QR} button", has_text=cfg["texto-ar-volver-a-intentar"]).count() == 1,
                    "Falta «Volver a intentar»")
            # Otra hoja de la misma visita: el mismo aviso, no el de «equipo sin AR».
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)
            nombre(pagina, c["id"]).click()
            hoja_abierta(pagina, c["nombre"])
            pagina.locator(ICONO_AR).click()
            esperar_bloque_qr(pagina, cfg["texto-ar-fallo-camara"], "Después del fallo, otra hoja no muestra el aviso de cámara")
        finally:
            cerrar(ctx)

    with res.criterio("A8", "375×812", "(simulado) el iPhone no prepara el modelo: el mismo aviso, solo esa vez"):
        ctx = contexto(navegador)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            pagina.evaluate(SIMULAR_AR)
            pagina.evaluate("""() => {
              document.querySelector('dialog[open] model-viewer').activateAR = () => Promise.reject(new Error('USDZ'));
            }""")
            pagina.locator(BOTON_MESA).click()
            esperar_bloque_qr(pagina, cfg["texto-ar-fallo-camara"], "Si el iPhone no prepara el modelo no sale el aviso")
            pagina.keyboard.press("Escape")
            hoja_cerrada(pagina)
            nombre(pagina, c["id"]).click()
            hoja_abierta(pagina, c["nombre"])
            pagina.locator(ICONO_AR).click()
            esperar_bloque_qr(pagina, cfg["texto-ar-no-compatible"], "Al reabrir no sale el aviso de equipo sin AR")
        finally:
            cerrar(ctx)


def revisar_visor_tamano(navegador, ancho, alto, datos, res, capturas):
    """H10 con el visor: sin AR, el QR; con AR, «Ver en tu mesa» a la vista y sin el QR."""
    c, cfg = datos.con_modelo, datos.config
    donde = f"{ancho}×{alto}"
    with res.criterio("H10", donde, "en 3D: sin desborde, todo ≥ 44 px; ✕, ícono, «Ver en tu mesa» y pie a la vista"):
        ctx = contexto(navegador, ancho, alto)
        try:
            pagina = ctx.new_page()
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            esperar_bloque_qr(pagina, cfg["texto-ar-no-compatible"], "En el PC no salen el aviso y el QR")
            afirmar(not pagina.locator(BOTON_MESA).is_visible(), "Sin AR se ve «Ver en tu mesa»")
            if capturas:
                pagina.screenshot(path=str(capturas / f"visor-sin-ar-{ancho}x{alto}.png"))
            pagina.evaluate(SIMULAR_AR)
            esperar(pagina, "() => !document.querySelector('dialog[open] section')",
                    "Cuando el equipo resulta tener AR, el QR no se quita")
            afirmar(pagina.locator(BOTON_MESA).is_visible(), "Con AR no se ve «Ver en tu mesa»")
            pagina.add_script_tag(path=str(DIAGNOSTICO))
            revisar_diagnostico(pagina, ancho, alto, datos, "plato en 3D")
            for etiqueta, loc in (("el ícono de AR", pagina.locator(ICONO_AR)), ("«Ver en tu mesa»", pagina.locator(BOTON_MESA))):
                caja = loc.bounding_box()
                afirmar(caja and caja["x"] >= 0 and caja["y"] >= 0 and caja["x"] + caja["width"] <= ancho + 0.5
                        and caja["y"] + caja["height"] <= alto + 0.5 and min(caja["width"], caja["height"]) >= 44,
                        f"{etiqueta} no queda entero a la vista o mide menos de 44 px: {caja}")
            if capturas:
                pagina.screenshot(path=str(capturas / f"visor-con-ar-{ancho}x{alto}.png"))
        finally:
            cerrar(ctx)


def revisar_textos_ar(navegador, datos, admin, res):
    """H11 y K3: cada texto del visor y de la AR, cambiado por la API, se ve al recargar."""
    c = datos.con_modelo
    parametros = parametros_de_configuracion(admin)
    claves = [*CLAVES_AR, "texto-reintentar"]
    marcas = {clave: f"Recorrido {clave}" for clave in claves}
    ctx = contexto(navegador)
    try:
        for clave, marca in marcas.items():
            admin("PATCH", f"/configuracion/{parametros[clave]['id']}/", {"valor": marca})
        pagina = ctx.new_page()

        with res.criterio("H11", "375×812", "texto-ver-en-3d, texto-ar-alt y texto-ar-instrucciones-3d"):
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            icono = pagina.locator(ICONO_AR)
            afirmar(icono.get_attribute("aria-label") == marcas["texto-ver-en-3d"]
                    and icono.get_attribute("title") == marcas["texto-ver-en-3d"], "El ícono no tomó el texto nuevo")
            visor_cargado(pagina)
            afirmar(info_del_visor(pagina)["alt"] == f"{marcas['texto-ar-alt']} {c['nombre']}",
                    "El texto alternativo no tomó el texto nuevo")
            afirmar(marcas["texto-ar-instrucciones-3d"] in pagina.locator(DIALOGO).text_content(),
                    "La ayuda bajo el visor no tomó el texto nuevo")

        with res.criterio("H11", "375×812", "texto-ar-no-compatible y texto-ar-qr (aviso, QR y su texto alternativo)"):
            esperar_bloque_qr(pagina, marcas["texto-ar-no-compatible"], "El aviso sin AR no tomó el texto nuevo")
            qr = pagina.locator(f"{BLOQUE_QR} img")
            afirmar(qr.get_attribute("alt") == marcas["texto-ar-qr"], "El QR no tomó el texto alternativo nuevo")
            afirmar(marcas["texto-ar-qr"] in pagina.locator(f"{BLOQUE_QR} figcaption").text_content(),
                    "El texto bajo el QR no tomó el nuevo")

        with res.criterio("H11", "375×812", "texto-ver-en-tu-mesa, texto-ar-ayuda-mesa, -aviso-presentacion y -salir"):
            pagina.evaluate(SIMULAR_AR)
            esperar(pagina, "(t) => document.querySelector('dialog[open] model-viewer [slot=ar-button]')"
                            "?.textContent.trim() === t", "«Ver en tu mesa» no tomó el texto nuevo",
                    arg=marcas["texto-ver-en-tu-mesa"])
            texto = pagina.locator(DIALOGO).text_content()
            afirmar(marcas["texto-ar-ayuda-mesa"] in texto, "La nota de la mesa no tomó el texto nuevo")
            afirmar(marcas["texto-ar-aviso-presentacion"] in texto, "La nota de la presentación no tomó el texto nuevo")
            salir = pagina.locator(f"{VISOR} [slot=exit-webxr-ar-button]").text_content().strip()
            afirmar(salir == marcas["texto-ar-salir"], f"El botón de salir de la cámara dice «{salir}»")

        with res.criterio("H11", "375×812", "texto-ar-preparando, en el botón mientras se prepara"):
            pagina.evaluate("() => { document.querySelector('dialog[open] model-viewer').activateAR = () => new Promise(() => {}); }")
            pagina.locator(BOTON_MESA).click()
            esperar(pagina, "(t) => document.querySelector('dialog[open] model-viewer [slot=ar-button]')"
                            "?.textContent.trim() === t", "El botón no dice que está preparando",
                    arg=marcas["texto-ar-preparando"])

        with res.criterio("H11", "375×812", "texto-ar-fallo-camara, -volver-a-intentar y -aviso-recarga"):
            abrir_menu(pagina)
            boton_mas(pagina, datos.otro["id"]).click()  # algo en el pedido: «Volver a intentar» avisa
            nombre(pagina, c["id"]).click()
            hoja_abierta(pagina, c["nombre"])
            pagina.locator(ICONO_AR).click()
            visor_cargado(pagina)
            pagina.evaluate(SIMULAR_AR)
            pagina.evaluate("() => { document.querySelector('dialog[open] model-viewer').activateAR = () => Promise.reject(new Error('prueba')); }")
            pagina.locator(BOTON_MESA).click()
            esperar_bloque_qr(pagina, marcas["texto-ar-fallo-camara"], "El aviso de la cámara no tomó el texto nuevo")
            avisos = []

            def responder(dialogo):
                avisos.append(dialogo.message)
                dialogo.dismiss()  # no recargar: el recorrido sigue en esta página

            pagina.once("dialog", responder)
            url = pagina.url
            pagina.locator(f"{BLOQUE_QR} button", has_text=marcas["texto-ar-volver-a-intentar"]).click()
            pagina.wait_for_timeout(500)
            afirmar(avisos == [marcas["texto-ar-aviso-recarga"]], f"El aviso antes de recargar fue {avisos}")
            afirmar(pagina.url == url and pagina.locator(DIALOGO).count() == 1, "Cancelar el aviso igual recargó")

        with res.criterio("H11", "375×812", "texto-ar-cargando, texto-ar-error y texto-reintentar"):
            lenta = ctx.new_page()
            MenuFalso(lenta, c["id"], servir_glb(lenta, "recorrido-lento.glb"))
            abrir_menu(lenta, f"/?plato={c['id']}&vista=3d", espera="load")
            esperar_estado(lenta, marcas["texto-ar-cargando"], "«Cargando…» no tomó el texto nuevo")
            cerrar(lenta)
            rota = ctx.new_page()
            MenuFalso(rota, c["id"], servir_glb(rota, "recorrido-roto.glb", b"roto"))
            abrir_menu(rota, f"/?plato={c['id']}&vista=3d")
            esperar_estado(rota, marcas["texto-ar-error"], "El error del visor no tomó el texto nuevo")
            afirmar(rota.locator(f"{DIALOGO} button", has_text=marcas["texto-reintentar"]).count() == 1,
                    "«Reintentar» no tomó el texto nuevo")
            cerrar(rota)

        with res.criterio("H11", "375×812", "texto-ar-aviso-presentacion vacío no se muestra (pregunta 23)"):
            admin("PATCH", f"/configuracion/{parametros['texto-ar-aviso-presentacion']['id']}/", {"valor": ""})
            abrir_menu(pagina, f"/?plato={c['id']}&vista=3d")
            hoja_abierta(pagina, c["nombre"])
            visor_cargado(pagina)
            pagina.evaluate(SIMULAR_AR)
            esperar(pagina, "(t) => document.querySelector('dialog[open]')?.textContent.includes(t)",
                    "No salió la nota de la mesa", arg=marcas["texto-ar-ayuda-mesa"])
            texto = pagina.locator(DIALOGO).text_content()
            afirmar(marcas["texto-ar-aviso-presentacion"] not in texto and "La presentación puede variar" not in texto,
                    "Vacía, la nota de la presentación se muestra igual")
        res.nota("H11", f"en la etapa 8: {', '.join(CLAVES_AR_ETAPA_8)}")
    finally:
        for clave in claves:
            admin("PATCH", f"/configuracion/{parametros[clave]['id']}/", {"valor": parametros[clave]["valor"]})
        cerrar(ctx)


def revisar_etapa_6(navegador, datos, admin, res, capturas):
    if datos.con_modelo is None:
        with res.criterio("—", "", "un plato con modelo 3D publicado para revisar el visor"):
            afirmar(False, "No hay ningún plato con modelo publicado: súbelo y publícalo (GUION-DEMO) y vuelve a correr")
        return
    print(f"\nVisor 3D — plato «{datos.con_modelo['nombre']}»")
    revisar_carga_diferida(navegador, datos, res)
    revisar_accesibilidad(navegador, datos, res)
    revisar_carga_y_errores(navegador, datos, res)
    revisar_entradas(navegador, datos, admin, res)
    revisar_camara(navegador, datos, res)
    for ancho, alto in tamanos_pedidos():
        revisar_visor_tamano(navegador, ancho, alto, datos, res, capturas)
    revisar_textos_ar(navegador, datos, admin, res)


def tamanos_pedidos():
    pedidos = os.environ.get("RECORRIDO_TAMANOS")
    if not pedidos:
        return TAMANOS
    return [tuple(int(n) for n in t.strip().split("x")) for t in pedidos.split(",") if t.strip()]


def main():
    admin = iniciar_sesion(variable("RECORRIDO_USUARIO"), variable("RECORRIDO_CLAVE"))
    cocina = iniciar_sesion(variable("RECORRIDO_USUARIO_COCINA"), variable("RECORRIDO_CLAVE_COCINA"))
    capturas = Path(os.environ["RECORRIDO_CAPTURAS"]) if os.environ.get("RECORRIDO_CAPTURAS") else None
    if capturas:
        capturas.mkdir(parents=True, exist_ok=True)
    res = Resultados()
    deshacer = []
    try:
        datos = preparar(admin, cocina, deshacer)
        print(f"Plato: «{datos.plato['nombre']}» · agotado: «{datos.agotado['nombre']}»"
              f" · promo de prueba: {datos.promo['id']} · mesa: {datos.mesa}")
        solo = os.environ.get("RECORRIDO_SOLO", "")
        with sync_playwright() as p:
            ejecutable = os.environ.get("RECORRIDO_CHROMIUM") or None
            navegador = p.chromium.launch(executable_path=ejecutable, args=ARGUMENTOS_CHROMIUM)
            try:
                if solo != "visor":
                    for ancho, alto in tamanos_pedidos():
                        revisar_tamano(navegador, ancho, alto, datos, res, capturas)
                        revisar_enlaces(navegador, ancho, alto, datos, res)
                        revisar_movimiento(navegador, ancho, alto, datos, res)
                    print()
                    revisar_textos(navegador, datos, admin, res)
                    if os.environ.get("RECORRIDO_SIN_ESPERA") == "1":
                        res.nota("H13", "saltado (RECORRIDO_SIN_ESPERA=1)")
                    else:
                        revisar_agotar_en_vivo(navegador, datos, cocina, res)
                if solo != "hoja":
                    revisar_etapa_6(navegador, datos, admin, res, capturas)
            finally:
                navegador.close()
    finally:
        for paso in reversed(deshacer):
            try:
                paso()
            except Exception as e:  # noqa: BLE001 — se intenta deshacer todo aunque algo falle
                print(f"  ! No se pudo deshacer un cambio de prueba: {e}")

    total, fallas = len(res.filas), res.fallas
    print(f"\n{total - len(fallas)} de {total} revisiones pasaron.")
    for codigo, donde, que, _, motivo in fallas:
        print(f"  ✗ {codigo} {donde} {que}: {motivo}")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())

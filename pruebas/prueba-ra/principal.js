// SPEC-026, etapa 0.B: prueba técnica de AR, fuera del producto.
// Comprueba en cada teléfono lo que el plan supone: que abre la AR, que el
// plato sale a tamaño real (ar-scale fixed) y que un escaneo propio se ve bien.

const PLATOS = [
  // Control: el modelo de los ejemplos oficiales de model-viewer.
  { id: "astronauta", nombre: "Astronauta (control)", src: "https://modelviewer.dev/shared-assets/models/Astronaut.glb" },
  { id: "carrot_cake", nombre: "Torta de zanahoria" },
  { id: "strawberry_chocolate_cake", nombre: "Torta de fresa" },
  { id: "croissant", nombre: "Croissant" },
  { id: "hamburger_buns", nombre: "Pan de hamburguesa" },
];

const $ = (id) => document.getElementById(id);
const visor = $("visor");
const botonAr = $("verEnMesa");
const registro = $("registro");

let medidaBase = null; // metros, con escala 1
let urlPropia = null;

function anotar(texto) {
  const hora = new Date().toLocaleTimeString("es-CO");
  registro.textContent = `${hora}  ${texto}\n${registro.textContent}`;
  // Vite reenvía los avisos de consola a su terminal: así se ve el teléfono desde el PC.
  console.warn(`[prueba-ra] ${texto}`);
}

const cm = (metros) => (metros * 100).toFixed(1);

function mostrarMedida(factor = 1) {
  if (!medidaBase) return;
  const { x, y, z } = medidaBase;
  $("medida").textContent = `${cm(x * factor)} × ${cm(z * factor)} × ${cm(y * factor)} cm (ancho × fondo × alto)`;
  $("escala").textContent = factor === 1 ? "1 (la del archivo)" : `${factor.toFixed(4)} (ajustada)`;
}

function cargar(src, nombre) {
  medidaBase = null;
  visor.scale = "1 1 1";
  $("medida").textContent = "Cargando…";
  $("archivo").textContent = nombre;
  botonAr.disabled = true;
  visor.src = src;
  anotar(`cargar ${nombre}`);
}

function pintarPlatos(activo) {
  const caja = $("platos");
  caja.replaceChildren(
    ...PLATOS.map((p) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = p.nombre;
      b.setAttribute("aria-pressed", String(p.id === activo));
      b.addEventListener("click", () => {
        pintarPlatos(p.id);
        cargar(p.src ?? `/modelos/${p.id}.glb`, p.src ? p.nombre : `${p.nombre} (Poly Haven, CC0)`);
      });
      return b;
    }),
  );
}

// model-viewer decide la AR de forma asíncrona y sin evento: se consulta
// canActivateAR un rato después de cada carga.
async function revisarAr() {
  for (let intento = 0; intento < 20; intento += 1) {
    if (visor.canActivateAR) break;
    await new Promise((r) => setTimeout(r, 250));
  }
  const puede = Boolean(visor.canActivateAR);
  botonAr.disabled = !puede;
  $("estadoAr").innerHTML = puede
    ? '<span class="ok">Este equipo puede abrir la AR.</span> Apunta a la mesa y mueve el celular despacio.'
    : '<span class="mal">Este equipo no puede abrir la AR aquí.</span> En el PC es lo normal; en el celular revisa el diagnóstico (HTTPS, navegador, ARCore).';
  $("dCanAr").textContent = String(puede);
  return puede;
}

async function diagnostico() {
  const filas = [
    ["Dirección", location.origin],
    ["Contexto seguro (HTTPS)", String(window.isSecureContext)],
    ["WebXR (navigator.xr)", String(Boolean(navigator.xr))],
    ["immersive-ar", "…"],
    ["Quick Look (iOS)", String(document.createElement("a").relList?.supports?.("ar") ?? false)],
    ["canActivateAR", "…"],
    ["Navegador", navigator.userAgent],
  ];
  $("diagnostico").replaceChildren(
    ...filas.flatMap(([t, v]) => {
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = t;
      dd.textContent = v;
      if (t === "immersive-ar") dd.id = "dXr";
      if (t === "canActivateAR") dd.id = "dCanAr";
      return [dt, dd];
    }),
  );
  try {
    $("dXr").textContent = String((await navigator.xr?.isSessionSupported("immersive-ar")) ?? false);
  } catch (error) {
    $("dXr").textContent = `error: ${error.message}`;
  }
}

visor.addEventListener("load", () => {
  // getDimensions() se lee con escala 1: es la medida del archivo.
  medidaBase = visor.getDimensions();
  mostrarMedida(1);
  anotar(`load: ${cm(medidaBase.x)} × ${cm(medidaBase.z)} × ${cm(medidaBase.y)} cm`);
  revisarAr();
});
visor.addEventListener("error", (e) => {
  $("medida").textContent = "No se pudo abrir el modelo";
  anotar(`error: ${e.detail?.type ?? "desconocido"} ${e.detail?.sourceError?.message ?? ""}`);
});
visor.addEventListener("ar-status", (e) => anotar(`ar-status: ${e.detail.status}`));
visor.addEventListener("ar-tracking", (e) => anotar(`ar-tracking: ${e.detail.status}`));

botonAr.addEventListener("click", async () => {
  botonAr.disabled = true;
  botonAr.textContent = "Preparando…";
  try {
    await visor.activateAR();
  } catch (error) {
    anotar(`activateAR falló: ${error.message}`);
    $("estadoAr").innerHTML = `<span class="mal">No se pudo abrir la AR:</span> ${error.message}`;
  } finally {
    botonAr.textContent = "Ver en tu mesa";
    botonAr.disabled = !visor.canActivateAR;
  }
});

// Modo de AR en Android: WebXR (dentro de Chrome) o Scene Viewer (app de Google).
$("modoAr").addEventListener("change", (e) => {
  visor.setAttribute("ar-modes", e.target.value);
  anotar(`ar-modes = ${e.target.value}`);
  revisarAr();
});

$("miGlb").addEventListener("change", (e) => {
  const archivo = e.target.files?.[0];
  if (!archivo) return;
  if (urlPropia) URL.revokeObjectURL(urlPropia);
  urlPropia = URL.createObjectURL(archivo);
  pintarPlatos(null);
  cargar(urlPropia, `${archivo.name} (${(archivo.size / 1024 / 1024).toFixed(1)} MB, tuyo)`);
});

$("aplicarAncho").addEventListener("click", () => {
  const ancho = Number($("anchoReal").value);
  if (!medidaBase || !(ancho > 0)) return;
  // El ancho es el lado horizontal mayor, con la vajilla (pregunta 3 de la spec).
  const factor = ancho / 100 / Math.max(medidaBase.x, medidaBase.z);
  visor.scale = `${factor} ${factor} ${factor}`;
  mostrarMedida(factor);
  // Dato para el plan: ¿getDimensions() incluye el atributo scale?
  requestAnimationFrame(() => {
    const d = visor.getDimensions();
    anotar(`scale ${factor.toFixed(4)} → getDimensions ${cm(d.x)} × ${cm(d.z)} × ${cm(d.y)} cm`);
  });
});

$("quitarAjuste").addEventListener("click", () => {
  visor.scale = "1 1 1";
  mostrarMedida(1);
  anotar("scale 1");
});

// <model-viewer> se descarga aparte, como hará el menú (SPEC-026, carga diferida).
// ?mv=440min o ?mv=431min cargan el paquete ya compilado (con su propio three),
// para separar un fallo de la librería de uno del montaje con Vite.
const VERSIONES = {
  "440": () => import("@google/model-viewer"),
  "440min": () => import("@google/model-viewer/dist/model-viewer.min.js"),
  "431min": () => import("mv431/dist/model-viewer.min.js"),
};
const version = new URLSearchParams(location.search).get("mv") ?? "440";
await (VERSIONES[version] ?? VERSIONES["440"])();
anotar(`model-viewer: ${version}`);
await diagnostico();
anotar(`inicio · seguro=${window.isSecureContext} · xr=${Boolean(navigator.xr)} · ${navigator.userAgent}`);
try {
  anotar(`immersive-ar soportado: ${await navigator.xr?.isSessionSupported("immersive-ar")}`);
} catch (error) {
  anotar(`immersive-ar error: ${error.message}`);
}
pintarPlatos(PLATOS[1].id);
cargar(`/modelos/${PLATOS[1].id}.glb`, `${PLATOS[1].nombre} (Poly Haven, CC0)`);

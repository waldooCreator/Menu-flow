<script setup>
/**
 * Ajustes › Zonas y mesas (SPEC-027 §1 y §6).
 *
 * El local como el dueño lo piensa: por pisos o áreas («Primer piso»,
 * «Terraza», «Barra»), cada zona como un bloque con sus mesas en fichas. Lo
 * de cada mesa (su QR, el nombre, a qué zona pertenece) está a un toque, en
 * una hoja, y no en una fila llena de botones diminutos como antes.
 *
 * Reglas que vienen de atrás y se conservan:
 * - Las mesas no se borran (SPEC-008): una mesa con pedidos es historia de
 *   ventas. Se desactivan, y su QR deja de funcionar.
 * - Una zona con mesas tampoco se borra, se desactiva; vacía sí se borra.
 * - El QR no se guarda en ningún lado: es la URL `/m/<codigo>` dibujada
 *   aquí mismo (misma lógica que AdminMesas). Regenerar el código invalida
 *   el impreso anterior — por eso, y solo por eso, se confirma.
 *
 * Es solo el contenido: el marco de Ajustes pone el título, la ayuda y la
 * navegación.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import QRCode from "qrcode";
import {
  listarMesasAdmin, guardarMesa, regenerarCodigoMesa,
  listarZonas, guardarZona, borrarZona, reordenarZonas, reordenarMesas,
} from "../../../api/administracion";
import { nombreRestaurante } from "../../../lib/tema";
import { bloquearScroll, liberarScroll } from "../../../lib/bloqueoScroll";

const zonas = ref([]);
const mesas = ref([]);
const cargando = ref(true);
const errorCarga = ref(false);
const mensaje = ref(null); // { texto, error }
let temporizadorMensaje = null;

function avisar(texto, error = false) {
  clearTimeout(temporizadorMensaje);
  mensaje.value = { texto, error };
  temporizadorMensaje = setTimeout(() => (mensaje.value = null), error ? 5000 : 3500);
}

/** El primer error legible que traiga la API, o el texto de respaldo. */
function errorDe(e, respaldo) {
  const d = e?.response?.data;
  if (!d || typeof d !== "object") return respaldo;
  if (typeof d.detalle === "string") return d.detalle;
  if (typeof d.detail === "string") return d.detail;
  const primero = Object.values(d).flat().find((v) => typeof v === "string");
  return primero || respaldo;
}

async function cargar() {
  try {
    const [z, m] = await Promise.all([listarZonas(), listarMesasAdmin()]);
    zonas.value = z;
    mesas.value = m;
    errorCarga.value = false;
  } catch {
    errorCarga.value = true;
  } finally {
    cargando.value = false;
  }
}

/* --- Bloques: cada zona con sus mesas en su orden -------------------------- */

const porOrden = (a, b) => (a.orden ?? 0) - (b.orden ?? 0) || a.nombre.localeCompare(b.nombre, "es", { numeric: true });

const bloques = computed(() =>
  [...zonas.value].sort(porOrden).map((zona) => ({
    zona,
    mesas: mesas.value.filter((m) => m.zona === zona.id).sort(porOrden),
  })),
);

const totalActivas = computed(() => mesas.value.filter((m) => m.activa).length);

function cuentaMesas(n) {
  return `${n} ${n === 1 ? "mesa" : "mesas"}`;
}

/* --- Crear mesa dentro de una zona ----------------------------------------- */

const agregandoEn = ref(null); // id de la zona con el campo abierto
const nombreNueva = ref("");
const creando = ref(false);

/**
 * Sugiere el nombre que el dueño iba a escribir: si la zona ya tiene
 * «Terraza 3», propone «Terraza 4»; si está vacía, el siguiente «Mesa N» del
 * local. Solo es un punto de partida: el campo queda seleccionado.
 */
function nombreSugerido(bloque) {
  const partes = (nombre) => nombre.match(/^(.*?)(\d+)\s*$/);
  const ultima = bloque.mesas.length ? partes(bloque.mesas.at(-1).nombre) : null;
  const prefijo = ultima ? ultima[1] : "Mesa ";
  const mayor = Math.max(0, ...mesas.value
    .map((m) => partes(m.nombre))
    .filter((r) => r && r[1].trim().toLowerCase() === prefijo.trim().toLowerCase())
    .map((r) => Number(r[2])));
  return `${prefijo}${mayor + 1}`;
}

async function abrirAgregar(bloque) {
  agregandoEn.value = bloque.zona.id;
  nombreNueva.value = nombreSugerido(bloque);
  await nextTick();
  const campo = document.getElementById(`nueva-mesa-${bloque.zona.id}`);
  campo?.focus();
  campo?.select();
}

async function crearMesa(zona) {
  const nombre = nombreNueva.value.trim();
  if (!nombre || creando.value) return;
  creando.value = true;
  try {
    const nueva = await guardarMesa(null, { nombre, zona: zona.id });
    mesas.value.push(nueva);
    zona.total_mesas = (zona.total_mesas ?? 0) + 1;
    agregandoEn.value = null;
    avisar(`«${nombre}» creada en ${zona.nombre}. Tóquela para imprimir su QR.`);
  } catch (e) {
    avisar(errorDe(e, "No se pudo crear la mesa."), true);
  } finally {
    creando.value = false;
  }
}

/* --- Crear zona ------------------------------------------------------------- */

const agregandoZona = ref(false);
const nombreZona = ref("");

async function abrirNuevaZona() {
  agregandoZona.value = true;
  nombreZona.value = "";
  await nextTick();
  document.getElementById("nueva-zona")?.focus();
}

async function crearZona() {
  const nombre = nombreZona.value.trim();
  if (!nombre) return;
  try {
    const nueva = await guardarZona(null, { nombre });
    zonas.value.push(nueva);
    agregandoZona.value = false;
    avisar(`Zona «${nombre}» creada. Agréguele mesas con «+ Mesa».`);
  } catch (e) {
    avisar(errorDe(e, "No se pudo crear la zona."), true);
  }
}

/* --- La hoja: de una mesa o de una zona ---------------------------------------- */

// { tipo: "mesa" | "zona", id, modo }. Se guarda el id y no el objeto: así
// la hoja muestra siempre la versión fresca de la lista.
const hoja = ref(null);
const qr = ref(null); // { dataUrl, url } de la mesa de la hoja
const nombreEditado = ref("");
const ocupado = ref(false);

const mesaHoja = computed(() =>
  hoja.value?.tipo === "mesa" ? mesas.value.find((m) => m.id === hoja.value.id) ?? null : null,
);
const zonaHoja = computed(() =>
  hoja.value?.tipo === "zona" ? zonas.value.find((z) => z.id === hoja.value.id) ?? null : null,
);
const tituloHoja = computed(() => mesaHoja.value?.nombre ?? zonaHoja.value?.nombre ?? "");
const zonaDeMesa = computed(() => zonas.value.find((z) => z.id === mesaHoja.value?.zona) ?? null);
const mesasDeZonaHoja = computed(() => mesas.value.filter((m) => m.zona === zonaHoja.value?.id).length);
const posicionZona = computed(() => bloques.value.findIndex((b) => b.zona.id === zonaHoja.value?.id));

function abrirMesa(m) {
  hoja.value = { tipo: "mesa", id: m.id, modo: "menu" };
  qr.value = null;
}

function abrirZona(z) {
  hoja.value = { tipo: "zona", id: z.id, modo: "menu" };
}

function cerrarHoja() {
  hoja.value = null;
  qr.value = null;
}

async function irA(modo) {
  hoja.value = { ...hoja.value, modo };
  if (modo === "nombre") {
    nombreEditado.value = tituloHoja.value;
    await nextTick();
    document.getElementById("hoja-nombre")?.select();
  }
  if (modo === "qr") await dibujarQr();
}

/**
 * La URL del QR usa el ORIGEN ACTUAL del navegador: en desarrollo la IP
 * local, en producción el dominio del restaurante. Nada que configurar.
 */
async function dibujarQr() {
  const mesa = mesaHoja.value;
  if (!mesa) return;
  const url = `${location.origin}/m/${mesa.codigo}`;
  const dataUrl = await QRCode.toDataURL(url, { errorCorrectionLevel: "M", scale: 10, margin: 2 });
  qr.value = { dataUrl, url };
}

function nombreArchivo(mesa) {
  return `qr-${(nombreRestaurante() || "mesa").toLowerCase()}-${mesa.nombre.toLowerCase().replace(/\s+/g, "-")}.png`;
}

function descargarQr() {
  const enlace = document.createElement("a");
  enlace.href = qr.value.dataUrl;
  enlace.download = nombreArchivo(mesaHoja.value);
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
}

/**
 * Imprimir directo: una página aparte con el QR y el nombre de la mesa, del
 * tamaño de una tarjeta de mesa. Si el navegador bloquea la ventana, queda
 * «Descargar» como camino seguro.
 */
function imprimirQr() {
  const ventana = window.open("", "_blank");
  if (!ventana) {
    avisar("El navegador bloqueó la ventana de impresión. Use «Descargar» e imprima la imagen.", true);
    return;
  }
  const mesa = mesaHoja.value;
  ventana.document.write(`<!doctype html><html lang="es"><head><meta charset="utf-8"><title>QR</title>
<style>body{margin:0;font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;text-align:center}
img{width:9cm;height:9cm}h1{margin:.4cm 0 0;font-size:28pt}p{margin:.1cm 0 0;color:#555;font-size:12pt}</style></head>
<body><div><img alt=""><h1></h1><p></p></div></body></html>`);
  ventana.document.close();
  // Los nombres van como texto y no dentro del HTML: un nombre con «<» no
  // rompe ni inyecta nada en la página de impresión.
  const doc = ventana.document;
  doc.title = `QR ${mesa.nombre}`;
  doc.querySelector("h1").textContent = mesa.nombre;
  doc.querySelector("p").textContent = nombreRestaurante() || "";
  const img = doc.querySelector("img");
  img.onload = () => {
    ventana.focus();
    ventana.print();
  };
  img.src = qr.value.dataUrl;
}

async function guardarNombre() {
  const nombre = nombreEditado.value.trim();
  if (!nombre || ocupado.value) return;
  if (nombre === tituloHoja.value) {
    irA("menu");
    return;
  }
  ocupado.value = true;
  try {
    if (mesaHoja.value) {
      Object.assign(mesaHoja.value, await guardarMesa(mesaHoja.value.id, { nombre }));
    } else if (zonaHoja.value) {
      const zona = zonaHoja.value;
      Object.assign(zona, await guardarZona(zona.id, { nombre }));
      // Las mesas muestran el nombre de su zona: se actualiza sin recargar.
      for (const m of mesas.value) if (m.zona === zona.id) m.zona_nombre = nombre;
    }
    avisar("Nombre cambiado.");
    hoja.value = { ...hoja.value, modo: "menu" };
  } catch (e) {
    avisar(errorDe(e, "No se pudo cambiar el nombre."), true);
  } finally {
    ocupado.value = false;
  }
}

/** Va al final de la zona nueva: el backend la acomoda ahí si no se dice el puesto. */
/** Posición de la mesa abierta dentro de su zona, para «Antes» / «Después». */
const vecinas = computed(() => {
  const m = mesaHoja.value;
  if (!m) return { lista: [], i: -1 };
  const lista = mesas.value.filter((x) => x.zona === m.zona).sort(porOrden);
  return { lista, i: lista.findIndex((x) => x.id === m.id) };
});

/**
 * Cambia la mesa de lugar dentro de su zona. Se manda el orden completo de la
 * zona (no solo el par que se cruza) para que el backend deje los números de
 * orden limpios aunque vinieran repetidos de mesas viejas.
 */
async function moverEnZona(paso) {
  const { lista, i } = vecinas.value;
  const j = i + paso;
  if (i < 0 || j < 0 || j >= lista.length || ocupado.value) return;
  const nueva = [...lista];
  [nueva[i], nueva[j]] = [nueva[j], nueva[i]];
  ocupado.value = true;
  try {
    await reordenarMesas(mesaHoja.value.zona, nueva.map((x) => x.id));
    nueva.forEach((x, k) => { x.orden = k; });
  } catch (e) {
    avisar(errorDe(e, "No se pudo cambiar el orden."), true);
  } finally {
    ocupado.value = false;
  }
}

async function moverA(zona) {
  const mesa = mesaHoja.value;
  if (!mesa || ocupado.value) return;
  const origen = zonas.value.find((z) => z.id === mesa.zona);
  ocupado.value = true;
  try {
    Object.assign(mesa, await guardarMesa(mesa.id, { zona: zona.id }));
    if (origen) origen.total_mesas = Math.max(0, (origen.total_mesas ?? 1) - 1);
    zona.total_mesas = (zona.total_mesas ?? 0) + 1;
    avisar(`«${mesa.nombre}» ahora está en ${zona.nombre}.`);
    cerrarHoja();
  } catch (e) {
    avisar(errorDe(e, "No se pudo mover la mesa."), true);
  } finally {
    ocupado.value = false;
  }
}

async function regenerar() {
  const mesa = mesaHoja.value;
  if (!mesa || ocupado.value) return;
  ocupado.value = true;
  try {
    const r = await regenerarCodigoMesa(mesa.id);
    mesa.codigo = r.codigo;
    avisar(`Código nuevo para «${mesa.nombre}»: el QR impreso anterior ya no vale.`);
    // Lo siguiente que hace el dueño es imprimir el nuevo: se le deja listo.
    await irA("qr");
  } catch (e) {
    avisar(errorDe(e, "No se pudo regenerar el código."), true);
  } finally {
    ocupado.value = false;
  }
}

async function alternarMesa() {
  const mesa = mesaHoja.value;
  if (!mesa) return;
  mesa.activa = !mesa.activa;
  try {
    await guardarMesa(mesa.id, { activa: mesa.activa });
    avisar(mesa.activa ? `«${mesa.nombre}» activada.` : `«${mesa.nombre}» desactivada: su QR deja de funcionar.`);
    cerrarHoja();
  } catch (e) {
    mesa.activa = !mesa.activa;
    avisar(errorDe(e, "No se pudo cambiar."), true);
  }
}

async function alternarZona() {
  const zona = zonaHoja.value;
  if (!zona) return;
  zona.activa = !zona.activa;
  try {
    await guardarZona(zona.id, { activa: zona.activa });
    avisar(zona.activa ? `Zona «${zona.nombre}» activada.` : `Zona «${zona.nombre}» desactivada: ya no se ve en el salón.`);
    cerrarHoja();
  } catch (e) {
    zona.activa = !zona.activa;
    avisar(errorDe(e, "No se pudo cambiar."), true);
  }
}

async function confirmarBorrarZona() {
  const zona = zonaHoja.value;
  if (!zona || ocupado.value) return;
  ocupado.value = true;
  try {
    await borrarZona(zona.id);
    zonas.value = zonas.value.filter((z) => z.id !== zona.id);
    avisar(`Zona «${zona.nombre}» borrada.`);
    cerrarHoja();
  } catch (e) {
    // 409: tiene mesas. El backend explica qué hacer; se le muestra tal cual.
    avisar(errorDe(e, "No se pudo borrar la zona."), true);
    hoja.value = { ...hoja.value, modo: "menu" };
  } finally {
    ocupado.value = false;
  }
}

/** Sube o baja la zona un puesto. Se manda el orden completo, no el salto. */
async function moverZona(paso) {
  const i = posicionZona.value;
  const j = i + paso;
  if (i < 0 || j < 0 || j >= bloques.value.length || ocupado.value) return;
  const ids = bloques.value.map((b) => b.zona.id);
  [ids[i], ids[j]] = [ids[j], ids[i]];
  // Optimista: el bloque se mueve ya, que es lo que el dedo espera ver.
  const antes = zonas.value.map((z) => ({ id: z.id, orden: z.orden }));
  ids.forEach((id, k) => {
    const z = zonas.value.find((x) => x.id === id);
    if (z) z.orden = k;
  });
  ocupado.value = true;
  try {
    zonas.value = await reordenarZonas(ids);
  } catch (e) {
    for (const a of antes) {
      const z = zonas.value.find((x) => x.id === a.id);
      if (z) z.orden = a.orden;
    }
    avisar(errorDe(e, "No se pudo cambiar el orden."), true);
  } finally {
    ocupado.value = false;
  }
}

/* --- Teclado y desplazamiento -------------------------------------------------- */

function alTeclado(e) {
  if (e.key === "Escape" && hoja.value) cerrarHoja();
}

// Con la hoja abierta la página de atrás no se desplaza con el dedo.
let bloqueada = false;
watch(hoja, (h) => {
  if (h && !bloqueada) bloquearScroll();
  if (!h && bloqueada) liberarScroll();
  bloqueada = !!h;
});

onMounted(() => {
  cargar();
  document.addEventListener("keydown", alTeclado);
});
onUnmounted(() => {
  clearTimeout(temporizadorMensaje);
  document.removeEventListener("keydown", alTeclado);
  if (bloqueada) liberarScroll();
});
</script>

<template>
  <div class="flex flex-col gap-6">
    <p v-if="cargando" class="py-10 text-ajustes-texto-3">Cargando zonas y mesas…</p>

    <div v-else-if="errorCarga" class="rounded-grupo bg-white p-5 shadow-grupo">
      <p class="font-bold">No se pudieron cargar las zonas.</p>
      <p class="mt-1 text-[15px] text-ajustes-texto-2">Revise la conexión e intente de nuevo.</p>
      <button @click="cargar" class="aj-boton-suave mt-4">Reintentar</button>
    </div>

    <template v-else>
      <p class="-mt-3 text-[14px] font-semibold text-ajustes-texto-3">
        {{ zonas.length }} {{ zonas.length === 1 ? "zona" : "zonas" }} · {{ totalActivas }} {{ totalActivas === 1 ? "mesa activa" : "mesas activas" }}
      </p>

      <!-- ===== Cada zona, un bloque con sus mesas ===== -->
      <section
        v-for="b in bloques" :key="b.zona.id"
        :aria-label="b.zona.nombre"
        class="rounded-grupo p-4 shadow-grupo sm:px-5 sm:py-[1.125rem]"
        :class="b.zona.activa ? 'bg-white' : 'bg-white/60'"
      >
        <div class="mb-3.5 flex flex-wrap items-center gap-x-3 gap-y-2">
          <div class="min-w-0 flex-1 basis-40">
            <h3 class="text-[20px] leading-tight font-extrabold tracking-[-0.01em] break-words" :class="{ 'text-ajustes-texto-3': !b.zona.activa }">
              {{ b.zona.nombre }}
            </h3>
            <p class="text-[14px] font-semibold text-ajustes-texto-3">
              {{ cuentaMesas(b.mesas.length) }}
              <span v-if="!b.zona.activa"> · <span class="text-alerta">Inactiva: no se ve en el salón</span></span>
            </p>
          </div>
          <button @click="abrirAgregar(b)" class="aj-boton-suave rounded-full! px-4!">+ Mesa</button>
          <button
            @click="abrirZona(b.zona)"
            :aria-label="`Opciones de la zona ${b.zona.nombre}`"
            class="aj-pulsa grid size-11 place-items-center rounded-full bg-ajustes-chip text-panel-tinta"
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>
          </button>
        </div>

        <!-- Crear mesa aquí mismo, sin salir del bloque -->
        <form
          v-if="agregandoEn === b.zona.id"
          @submit.prevent="crearMesa(b.zona)"
          class="mb-3.5 flex flex-wrap gap-2"
        >
          <label :for="`nueva-mesa-${b.zona.id}`" class="sr-only">Nombre de la mesa nueva</label>
          <input
            :id="`nueva-mesa-${b.zona.id}`" v-model="nombreNueva"
            type="text" maxlength="40" autocomplete="off"
            class="aj-campo min-w-0 flex-1 basis-48"
            @keydown.esc.stop="agregandoEn = null"
          />
          <div class="flex flex-1 gap-2 sm:flex-none">
            <button type="button" @click="agregandoEn = null" class="aj-boton-claro flex-1 sm:flex-none">Cancelar</button>
            <button type="submit" :disabled="creando || !nombreNueva.trim()" class="aj-boton flex-1 sm:flex-none">Crear</button>
          </div>
        </form>

        <p
          v-if="!b.mesas.length && agregandoEn !== b.zona.id"
          class="rounded-[14px] border border-dashed border-ajustes-borde px-4 py-5 text-[15px] text-ajustes-texto-3"
        >
          Sin mesas todavía. Toque «+ Mesa» para crear la primera.
        </p>

        <div v-else-if="b.mesas.length" class="fichas">
          <button
            v-for="m in b.mesas" :key="m.id"
            @click="abrirMesa(m)"
            class="aj-pulsa flex min-h-[76px] min-w-0 flex-col items-start gap-1.5 rounded-[14px] border border-ajustes-borde bg-ajustes-campo px-3.5 py-3 text-left"
            :class="{ 'opacity-55': !m.activa }"
          >
            <span class="max-w-full text-[16px] leading-tight font-extrabold break-words">{{ m.nombre }}</span>
            <span v-if="m.activa" class="max-w-full truncate font-mono text-[12px] text-ajustes-texto-3">QR /m/{{ m.codigo }}</span>
            <span v-else class="text-[12px] font-bold text-alerta">Inactiva · QR apagado</span>
          </button>
        </div>
      </section>

      <!-- ===== Nueva zona ===== -->
      <form v-if="agregandoZona" @submit.prevent="crearZona" class="flex flex-wrap gap-2 rounded-grupo bg-white p-4 shadow-grupo">
        <label for="nueva-zona" class="w-full text-[15px] font-bold">Nombre de la zona nueva</label>
        <input
          id="nueva-zona" v-model="nombreZona" type="text" maxlength="40" autocomplete="off"
          placeholder="Segundo piso, Terraza, Barra…"
          class="aj-campo min-w-0 flex-1 basis-48"
          @keydown.esc.stop="agregandoZona = false"
        />
        <div class="flex flex-1 gap-2 sm:flex-none">
          <button type="button" @click="agregandoZona = false" class="aj-boton-claro flex-1 sm:flex-none">Cancelar</button>
          <button type="submit" :disabled="!nombreZona.trim()" class="aj-boton flex-1 sm:flex-none">Crear zona</button>
        </div>
      </form>
      <button v-else @click="abrirNuevaZona" class="aj-boton-punteado min-h-12! max-w-full self-start whitespace-normal! text-left">
        + Nueva zona (piso, terraza, barra…)
      </button>

      <p class="text-[13px] leading-snug text-ajustes-texto-3">
        Las mesas no se borran: una mesa con pedidos es parte del historial de ventas.
        Desactívela y su QR deja de funcionar. Una zona con mesas tampoco se borra: se desactiva.
      </p>
    </template>

    <!-- ===== Aviso breve, abajo y translúcido ===== -->
    <div role="status" class="pointer-events-none fixed inset-x-4 bottom-[calc(1rem+env(safe-area-inset-bottom))] z-[65] flex justify-center">
      <Transition name="aj-barra">
        <p
          v-if="mensaje"
          class="aj-vidrio max-w-md rounded-[18px] px-5 py-3 text-center text-[15px] leading-snug font-bold shadow-[0_10px_30px_rgba(0,0,0,.12),0_0_0_1px_rgba(0,0,0,.06)]"
          :class="mensaje.error ? 'text-alerta' : 'text-panel-marca'"
        >{{ mensaje.texto }}</p>
      </Transition>
    </div>

    <!-- ===== Hoja de una mesa o de una zona =====
         Sube desde abajo, flotando sobre el contenido; en el celular queda
         al alcance del pulgar. -->
    <Transition name="aj-dialogo">
      <div
        v-if="hoja && (mesaHoja || zonaHoja)"
        class="fixed inset-0 z-[60] flex items-end justify-center bg-[rgb(20_24_20/0.32)] p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]"
        @click.self="cerrarHoja"
      >
        <div
          role="dialog" aria-modal="true" :aria-label="tituloHoja"
          class="aj-hoja max-h-[calc(100dvh-2rem)] w-full max-w-[440px] overflow-y-auto rounded-[22px] bg-white p-5 shadow-[0_20px_60px_rgba(0,0,0,.25)] sm:p-[1.375rem]"
        >
          <div class="mb-3.5 flex items-center gap-2.5">
            <button
              v-if="hoja.modo !== 'menu'"
              @click="irA('menu')" aria-label="Volver"
              class="aj-pulsa -ml-1.5 grid size-11 flex-none place-items-center rounded-full text-panel-marca"
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
            </button>
            <div class="min-w-0 flex-1">
              <h3 class="truncate text-[22px] leading-tight font-extrabold tracking-[-0.01em]">{{ tituloHoja }}</h3>
              <p v-if="mesaHoja" class="truncate text-[13px] text-ajustes-texto-3">
                {{ zonaDeMesa?.nombre ?? mesaHoja.zona_nombre }} · <span class="font-mono">/m/{{ mesaHoja.codigo }}</span>
                <template v-if="mesaHoja.pedidos_historicos"> · {{ mesaHoja.pedidos_historicos }} {{ mesaHoja.pedidos_historicos === 1 ? "pedido" : "pedidos" }}</template>
              </p>
              <p v-else class="text-[13px] text-ajustes-texto-3">Zona · {{ cuentaMesas(mesasDeZonaHoja) }}</p>
            </div>
            <button
              @click="cerrarHoja" aria-label="Cerrar"
              class="aj-pulsa grid size-11 flex-none place-items-center rounded-full bg-ajustes-chip"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
            </button>
          </div>

          <!-- ----- Mesa: menú ----- -->
          <div v-if="mesaHoja && hoja.modo === 'menu'" class="lista">
            <button @click="irA('qr')" :disabled="!mesaHoja.activa" class="aj-pulsa fila">
              Ver e imprimir QR
              <span v-if="!mesaHoja.activa" class="ml-auto text-[13px] font-semibold">Mesa inactiva</span>
            </button>
            <button @click="irA('nombre')" class="aj-pulsa fila">Cambiar nombre</button>
            <button @click="irA('mover')" :disabled="zonas.length < 2" class="aj-pulsa fila">
              Mover a otra zona
              <span v-if="zonas.length < 2" class="ml-auto text-[13px] font-semibold">Solo hay una zona</span>
            </button>
            <div class="fila gap-2">
              <span class="flex-1">Lugar en el salón</span>
              <button
                @click="moverEnZona(-1)" :disabled="vecinas.i <= 0 || ocupado"
                class="aj-pulsa aj-boton-suave min-h-11 px-3" aria-label="Mover antes"
              >Antes</button>
              <button
                @click="moverEnZona(1)" :disabled="vecinas.i < 0 || vecinas.i >= vecinas.lista.length - 1 || ocupado"
                class="aj-pulsa aj-boton-suave min-h-11 px-3" aria-label="Mover después"
              >Después</button>
            </div>
            <button @click="irA('regenerar')" class="aj-pulsa fila">Regenerar QR…</button>
            <button
              @click="alternarMesa" class="aj-pulsa fila"
              :class="mesaHoja.activa ? 'text-alerta' : 'text-panel-marca'"
            >{{ mesaHoja.activa ? "Desactivar mesa" : "Activar mesa" }}</button>
          </div>

          <!-- ----- Mesa: QR ----- -->
          <div v-else-if="mesaHoja && hoja.modo === 'qr'" class="text-center">
            <img v-if="qr" :src="qr.dataUrl" :alt="`QR de ${mesaHoja.nombre}`" class="mx-auto my-2 w-56 max-w-full" />
            <p v-else class="py-16 text-ajustes-texto-3">Dibujando el QR…</p>
            <p v-if="qr" class="mb-4 font-mono text-[12px] break-all text-ajustes-texto-3">{{ qr.url }}</p>
            <div class="grid gap-2 sm:grid-cols-2">
              <button @click="descargarQr" :disabled="!qr" class="aj-boton">Descargar</button>
              <button @click="imprimirQr" :disabled="!qr" class="aj-boton-suave">Imprimir</button>
            </div>
          </div>

          <!-- ----- Mesa o zona: nombre ----- -->
          <form v-else-if="hoja.modo === 'nombre'" @submit.prevent="guardarNombre" class="flex flex-col gap-3">
            <label for="hoja-nombre" class="text-[15px] font-bold">
              {{ mesaHoja ? "Nombre de la mesa" : "Nombre de la zona" }}
            </label>
            <input id="hoja-nombre" v-model="nombreEditado" type="text" maxlength="40" autocomplete="off" class="aj-campo" />
            <p v-if="mesaHoja" class="text-[13px] leading-snug text-ajustes-texto-3">
              El QR impreso sigue sirviendo: cambia el nombre, no el código.
            </p>
            <button type="submit" :disabled="ocupado || !nombreEditado.trim()" class="aj-boton">Guardar</button>
          </form>

          <!-- ----- Mesa: mover ----- -->
          <div v-else-if="mesaHoja && hoja.modo === 'mover'">
            <p class="mb-3 text-[15px] text-ajustes-texto-2">Va al final de la zona que elija.</p>
            <div class="lista">
              <button
                v-for="b in bloques" :key="b.zona.id"
                @click="moverA(b.zona)"
                :disabled="b.zona.id === mesaHoja.zona || ocupado"
                class="aj-pulsa fila"
              >
                <span class="min-w-0 flex-1 truncate">{{ b.zona.nombre }}</span>
                <span class="flex-none text-[13px] font-semibold text-ajustes-texto-3">
                  {{ b.zona.id === mesaHoja.zona ? "Está aquí" : (b.zona.activa ? cuentaMesas(b.mesas.length) : "Inactiva") }}
                </span>
              </button>
            </div>
          </div>

          <!-- ----- Mesa: regenerar, con confirmación ----- -->
          <div v-else-if="mesaHoja && hoja.modo === 'regenerar'">
            <p class="mb-4 text-[15px] leading-normal">
              El QR impreso que está pegado en <b>{{ mesaHoja.nombre }}</b> deja de funcionar.
              Tendrá que imprimir y pegar el nuevo.
            </p>
            <div class="flex gap-2.5">
              <button @click="irA('menu')" class="aj-boton-claro flex-1 bg-ajustes-chip!">Cancelar</button>
              <button @click="regenerar" :disabled="ocupado" class="aj-boton flex-1 bg-alerta! hover:bg-[#8E001A]!">Regenerar QR</button>
            </div>
          </div>

          <!-- ----- Zona: menú ----- -->
          <div v-else-if="zonaHoja && hoja.modo === 'menu'" class="lista">
            <button @click="irA('nombre')" class="aj-pulsa fila">Cambiar nombre</button>
            <button @click="moverZona(-1)" :disabled="posicionZona <= 0 || ocupado" class="aj-pulsa fila">
              Subir en el salón
              <svg class="ml-auto" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 15l6-6 6 6" /></svg>
            </button>
            <button @click="moverZona(1)" :disabled="posicionZona >= bloques.length - 1 || ocupado" class="aj-pulsa fila">
              Bajar en el salón
              <svg class="ml-auto" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
            </button>
            <button
              @click="alternarZona" class="aj-pulsa fila"
              :class="zonaHoja.activa ? 'text-alerta' : 'text-panel-marca'"
            >{{ zonaHoja.activa ? "Desactivar zona" : "Activar zona" }}</button>
            <button @click="irA('borrar')" :disabled="mesasDeZonaHoja > 0" class="aj-pulsa fila text-alerta">
              Borrar zona
              <span v-if="mesasDeZonaHoja > 0" class="ml-auto text-right text-[13px] font-semibold">Tiene mesas: desactívela</span>
            </button>
          </div>

          <!-- ----- Zona: borrar, con confirmación ----- -->
          <div v-else-if="zonaHoja && hoja.modo === 'borrar'">
            <p class="mb-4 text-[15px] leading-normal">
              La zona <b>{{ zonaHoja.nombre }}</b> está vacía y se borra del todo.
            </p>
            <div class="flex gap-2.5">
              <button @click="irA('menu')" class="aj-boton-claro flex-1 bg-ajustes-chip!">Cancelar</button>
              <button @click="confirmarBorrarZona" :disabled="ocupado" class="aj-boton flex-1 bg-alerta! hover:bg-[#8E001A]!">Borrar zona</button>
            </div>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
/* Fichas de mesa: en un teléfono de 360 px van dos por fila (130 px de
   mínimo, para que «Terraza 12» quepa entero); desde tablet 150 px, y en PC
   caben tantas como el ancho permita. */
.fichas {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
  gap: 8px;
}
@media (min-width: 640px) {
  .fichas {
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 10px;
  }
}

/* Lista agrupada al estilo Ajustes: filas de 52 px con separador fino y el
   detalle alineado a la derecha. */
.lista {
  overflow: hidden;
  border-radius: 16px;
  box-shadow: 0 0 0 1px var(--color-ajustes-separador);
}
.fila {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 52px;
  padding: 12px 18px;
  border-top: 1px solid var(--color-ajustes-separador);
  background: #fff;
  font-weight: 700;
  font-size: 16px;
  text-align: left;
}
.fila:first-child {
  border-top: 0;
}
.fila:hover:not(:disabled) {
  background: #fafaf8;
}
.fila:disabled {
  color: var(--color-ajustes-apagado);
  cursor: default;
}
</style>

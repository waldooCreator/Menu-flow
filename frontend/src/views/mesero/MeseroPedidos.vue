<script setup>
/**
 * Registro de pedidos en curso y edición de los ya enviados (SPEC-011).
 *
 * Esta pantalla no existía, y la necesitaban dos cosas a la vez: editar un
 * pedido que ya está en cocina, y **llegar a un pedido cuya mesa se
 * liberó** — que desde el salón es inalcanzable, justamente porque su mesa
 * ya no lo muestra.
 *
 * Coherente con SPEC-012: no hay dueño. Cualquier mesero ve y edita
 * cualquier pedido.
 */
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { listarPedidosActivos, listarMesas, editarPedidoLote, entregarPedido } from "../../api/pedidos";
import { listarPlatos } from "../../api/menu";
import HojaInterna from "../../components/HojaInterna.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { preguntar, useGuardiaAlSalir } from "../../lib/ajustes";
import { emitir } from "../../lib/llamados";
import { formatearMoneda } from "../../lib/tema";

const route = useRoute();
const pedidos = ref([]);
const mesas = ref([]);
const platos = ref([]);
const cargando = ref(true);
const sinConexion = ref(false);
const entregando = ref(null); // id del pedido que se está marcando
const buscarPlato = ref("");
const abiertoId = ref(null);
const error = ref(null);
const panelDestino = ref(false);
const panelAgregar = ref(false);
const editandoObs = ref(null); // detalle_id
const textoObs = ref("");

const moneda = { format: formatearMoneda };

const ETIQUETA_ESTADO = {
  pendiente: "En cocina",
  en_preparacion: "Preparándose",
  listo: "Listo para llevar",
};
// El color ayuda a encontrar de reojo lo que ya se puede llevar; el texto lo dice.
const COLOR_ESTADO = {
  pendiente: "bg-ajustes-chip text-panel-tinta",
  en_preparacion: "bg-amber-100 text-amber-900",
  listo: "bg-emerald-700 text-white",
};

const platosFiltrados = computed(() => {
  const q = buscarPlato.value.trim().toLowerCase();
  return q ? platos.value.filter((p) => p.nombre.toLowerCase().includes(q)) : platos.value;
});

const abierto = computed(() => pedidos.value.find((p) => p.id === abiertoId.value) || null);

/* --- Edición por lotes ---------------------------------------------------
 * Los cambios NO se mandan al tocarlos: se acumulan aquí y se aplican todos
 * juntos al confirmar. Editar un pedido que ya está en cocina merece que el
 * mesero pueda revisar antes de que salga — distinto de mover una mesa, que
 * es reversible de un toque.
 */
const cambios = ref([]);
const aplicando = ref(false);
const confirmando = ref(false);   // modal de confirmación
let contadorNuevos = 0;

const hayCambios = computed(() => cambios.value.length > 0);

/** El pedido como QUEDARÍA si se aplicaran los cambios pendientes. */
const detallesPreview = computed(() => {
  if (!abierto.value) return [];
  const lista = abierto.value.detalles.map((d) => ({ ...d, marca: null }));
  for (const c of cambios.value) {
    if (c.tipo === "agregar") {
      lista.push({
        id: c.clave, nombre: c.plato.nombre, precio: c.plato.precio,
        cantidad: c.cantidad, observacion: c.observacion || "",
        estacion: null, marca: "nuevo",
      });
      continue;
    }
    const d = lista.find((x) => x.id === c.detalle_id);
    if (!d) continue;
    if (c.tipo === "quitar") d.marca = "quitado";
    else if (c.tipo === "cantidad") { d.cantidad = c.cantidad; d.marca = d.marca || "editado"; }
    else if (c.tipo === "observacion") { d.observacion = c.observacion; d.marca = d.marca || "editado"; }
  }
  return lista;
});

const destinoPreview = computed(() => {
  const c = [...cambios.value].reverse().find((x) => x.tipo === "destino");
  if (!c) return null;
  return c.es_domicilio ? "Domicilio" : (mesas.value.find((m) => m.codigo === c.mesa)?.nombre ?? "otra mesa");
});

/** ¿Deja el pedido como ya estaba? Subir a 3 y volver a 2 no es un cambio. */
function noCambiaNada(c) {
  const p = abierto.value;
  if (c.tipo === "destino") return c.es_domicilio ? p.es_domicilio : !p.es_domicilio && c.mesa === p.mesa_codigo;
  const d = p.detalles.find((x) => x.id === c.detalle_id);
  if (c.tipo === "cantidad") return d?.cantidad === c.cantidad;
  if (c.tipo === "observacion") return (d?.observacion || "") === c.observacion;
  return false;
}

/** Reemplaza el cambio anterior del mismo renglón y tipo, en vez de apilarlos. */
function encolar(cambio) {
  error.value = null;
  cambios.value = cambios.value.filter(
    (c) => !(c.tipo === cambio.tipo && c.detalle_id === cambio.detalle_id && c.tipo !== "agregar")
  );
  if (!noCambiaNada(cambio)) cambios.value.push(cambio);
}

/** Con cambios sin aplicar, se pregunta antes de perderlos. */
async function puedeSoltar() {
  const n = cambios.value.length;
  if (!n) return true;
  const si = await preguntar({
    titulo: `¿Descartar ${n} ${n === 1 ? "cambio" : "cambios"}?`,
    texto: "No se aplicó ninguno todavía. El pedido queda como estaba.",
    aceptar: "Descartar",
  });
  if (si) cambios.value = [];
  return si;
}

async function intentarCerrar() {
  if (await puedeSoltar()) abiertoId.value = null;
}

// También al irse de la pantalla: el menú lateral no puede llevárselos.
useGuardiaAlSalir(() => hayCambios.value, puedeSoltar);

// Otra persona lo entregó o lo anuló mientras se miraba: la hoja se va, y se
// dice por qué. Con cambios anotados la lista no se refresca, así que no pasa.
watch(abierto, (ahora, antes) => {
  if (ahora || !antes || !abiertoId.value) return;
  abiertoId.value = null;
  confirmando.value = false;
  emitir("menuflow:aviso", { texto: `El pedido #${antes.id} ya no está en curso.`, tipo: "bien" });
});

async function aplicarCambios() {
  if (aplicando.value) return;
  aplicando.value = true;
  error.value = null;
  try {
    // Las operaciones van sin la clave temporal de los agregados.
    // Primero lo que se agrega y al final lo que se quita: cambiar el único plato
    // por otro pasaba por un pedido vacío, y el servidor lo rechazaba.
    const turno = { agregar: 0, quitar: 2 };
    const quitados = new Set(cambios.value.filter((c) => c.tipo === "quitar").map((c) => c.detalle_id));
    const ops = cambios.value
      .filter((c) => c.tipo === "quitar" || !quitados.has(c.detalle_id))
      .sort((a, b) => (turno[a.tipo] ?? 1) - (turno[b.tipo] ?? 1))
      .map(({ clave, plato, ...op }) => op);
    const actualizado = await editarPedidoLote(abiertoId.value, ops);
    const i = pedidos.value.findIndex((p) => p.id === actualizado.id);
    if (i !== -1) pedidos.value[i] = actualizado;
    cambios.value = [];
    confirmando.value = false;
  } catch (e) {
    error.value = e.response?.data?.detalle
      || "Se cortó la conexión y no sabemos si llegaron. Cierre el pedido y ábralo otra vez para ver cómo quedó.";
    confirmando.value = false;
  } finally {
    aplicando.value = false;
  }
}

// Un pedido sin mesa y que no es domicilio quedó huérfano al liberar la
// mesa: es exactamente el caso que originó esta spec, así que se marca.
// Un pedido ya cobrado no está huérfano: su mesa se liberó al pagar.
const huerfano = (p) => !p.mesa_codigo && !p.es_domicilio && !p.cobrada;

/**
 * Marcar entregado desde aquí (SPEC-012: cualquier mesero entrega cualquier
 * pedido). Antes solo se podía desde la campana del mesero que lo tomó: un
 * pedido cobrado cuya mesa ya se liberó quedaba en esta lista para siempre.
 */
const puedeEntregar = (p) => p.es_domicilio || ["listo", "en_preparacion"].includes(p.estado);

async function entregar(p) {
  if (entregando.value) return;
  error.value = null;
  entregando.value = p.id;
  try {
    await entregarPedido(p.id);
    await cargar({ forzar: true });
  } catch (e) {
    error.value = e.response?.data?.detalle || `No se pudo marcar entregado el pedido #${p.id}. Revise la conexión e intente de nuevo.`;
  } finally {
    entregando.value = null;
  }
}

async function cargar({ forzar = false } = {}) {
  // El sondeo NO pisa una edición a medio redactar: si hay cambios
  // pendientes, refrescar cambiaría los renglones bajo los pies del mesero
  // y sus cambios quedarían apuntando a datos viejos.
  if (!forzar && hayCambios.value) return;
  try {
    pedidos.value = await listarPedidosActivos();
    sinConexion.value = false;
  } catch {
    sinConexion.value = true;
  } finally {
    cargando.value = false;
  }
}

function moverA(mesaCodigo) {
  encolar({ tipo: "destino", mesa: mesaCodigo, es_domicilio: false });
  panelDestino.value = false;
}

function pasarADomicilio() {
  encolar({ tipo: "destino", mesa: null, es_domicilio: true });
  panelDestino.value = false;
}

function sumar(detalle, delta) {
  const nueva = detalle.cantidad + delta;
  if (nueva < 1) return;
  if (String(detalle.id).startsWith("nuevo-")) {
    const c = cambios.value.find((x) => x.clave === detalle.id);
    if (c) c.cantidad = nueva;
    return;
  }
  encolar({ tipo: "cantidad", detalle_id: detalle.id, cantidad: nueva });
}

function quitar(detalle) {
  error.value = null;
  if (detallesPreview.value.filter((d) => d.marca !== "quitado").length <= 1) {
    error.value = "Un pedido no puede quedar vacío. Si ya no va, abra su cuenta en «Cuentas» y toque «Anular esta cuenta».";
    return;
  }
  if (String(detalle.id).startsWith("nuevo-")) {
    cambios.value = cambios.value.filter((x) => x.clave !== detalle.id);
    return;
  }
  encolar({ tipo: "quitar", detalle_id: detalle.id });
}

function deshacerQuitar(detalle) {
  cambios.value = cambios.value.filter(
    (c) => !(c.tipo === "quitar" && c.detalle_id === detalle.id)
  );
}

/** La lista se abre debajo de lo que se ve: hay que acercarla. */
async function alternarAgregar() {
  panelAgregar.value = !panelAgregar.value;
  if (!panelAgregar.value) return;
  await nextTick();
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById("lista-agregar")?.scrollIntoView({ behavior: quieto ? "auto" : "smooth", block: "start" });
}

function agregar(plato) {
  error.value = null;
  contadorNuevos += 1;
  cambios.value.push({
    tipo: "agregar", plato_id: plato.id, cantidad: 1, observacion: "",
    clave: `nuevo-${contadorNuevos}`, plato,
  });
  panelAgregar.value = false;
  buscarPlato.value = "";
}

function abrir(p) {
  error.value = null;
  panelDestino.value = false;
  panelAgregar.value = false;
  editandoObs.value = null;
  buscarPlato.value = "";
  abiertoId.value = p.id;
  cargarApoyo().catch(() => {
    error.value = "No llegaron las mesas ni los platos. Revise la conexión, cierre este pedido y ábralo otra vez.";
  });
}

function empezarObs(detalle) {
  editandoObs.value = detalle.id;
  textoObs.value = detalle.observacion || "";
}

function guardarObs(detalle) {
  if (String(detalle.id).startsWith("nuevo-")) {
    const c = cambios.value.find((x) => x.clave === detalle.id);
    if (c) c.observacion = textoObs.value.trim();
  } else {
    encolar({ tipo: "observacion", detalle_id: detalle.id, observacion: textoObs.value.trim() });
  }
  editandoObs.value = null;
}

let temporizador = null;
onMounted(async () => {
  await cargar({ forzar: true });
  // Si se llegó desde el salón con un pedido señalado, se abre solo.
  if (route.query.pedido) abiertoId.value = Number(route.query.pedido);
  // El sondeo no depende de que las mesas y los platos hayan llegado.
  temporizador = setInterval(cargar, 8000);
  cargarApoyo().catch(() => {});
});

/** Las mesas y los platos: hacen falta para editar, no para ver la lista. */
async function cargarApoyo() {
  if (mesas.value.length && platos.value.length) return;
  [mesas.value, platos.value] = await Promise.all([listarMesas(), listarPlatos()]);
}
onUnmounted(() => clearInterval(temporizador));
</script>

<template>
  <MarcoInterno titulo="Pedidos en curso" ancho="max-w-6xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <p v-if="error && !abiertoId" role="alert" class="in-aviso in-aviso--mal mb-3.5">{{ error }}</p>

    <Esqueleto v-if="cargando" que="los pedidos" :piezas="6" alto="11rem" class="sm:grid-cols-2 xl:grid-cols-3" />

    <ErrorCarga v-else-if="sinConexion && !pedidos.length" titulo="No se pudieron cargar los pedidos" @reintentar="cargar({ forzar: true })" />

    <div v-else-if="pedidos.length === 0" class="in-vacio">
      <p class="text-[17px] font-bold text-panel-tinta">No hay pedidos en curso</p>
      <p class="mt-1">Los que se envíen a cocina se ven aquí hasta que se entreguen.</p>
    </div>

    <!-- Columnas de tarjetas de distinto alto: cada una ocupa lo suyo -->
    <div v-else class="columns-1 gap-3 sm:columns-2 xl:columns-3">
      <article
        v-for="p in pedidos" :key="p.id"
        class="in-tarjeta mb-3 break-inside-avoid p-4"
        :class="{ 'bg-amber-50 ring-2 ring-amber-500': huerfano(p) }"
      >
        <div class="flex items-start justify-between gap-3">
          <h2 class="min-w-0 text-[21px] leading-tight font-extrabold tracking-[-0.015em] break-words">{{ p.destino }}</h2>
          <span class="shrink-0 rounded-full px-3 py-1 text-[14px] font-bold" :class="COLOR_ESTADO[p.estado] || COLOR_ESTADO.pendiente">
            {{ ETIQUETA_ESTADO[p.estado] || p.estado }}
          </span>
        </div>
        <p class="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[14px] text-ajustes-texto-2">
          <span>Pedido #{{ p.id }}</span>
          <span v-if="p.nombre_cliente">{{ p.nombre_cliente }}</span>
          <span class="font-bold text-panel-tinta tabular-nums">{{ moneda.format(p.total) }}</span>
          <span v-if="p.cobrada" class="rounded-full bg-emerald-100 px-2.5 py-0.5 font-bold text-emerald-900">Pagado</span>
        </p>

        <!-- El caso que originó la spec: la mesa se liberó y el pedido quedó
             sin destino. Se avisa aquí porque desde el salón es invisible. -->
        <p v-if="huerfano(p)" class="in-aviso in-aviso--ojo mt-3">
          Este pedido se quedó sin mesa. Asígnele una, o páselo a domicilio.
        </p>

        <p v-if="p.comentario" class="mt-3 rounded-xl bg-amber-100 px-3.5 py-2.5 text-[16px] leading-snug font-bold break-words text-amber-900">
          <span class="block text-[13px] font-semibold">El cliente dice</span>{{ p.comentario }}
        </p>

        <ul class="mt-3 border-t border-ajustes-separador pt-2">
          <li v-for="d in p.detalles" :key="d.id" class="py-1 text-[16px] leading-snug">
            <span class="font-bold tabular-nums">{{ d.cantidad }}×</span> {{ d.nombre }}
            <span v-if="d.observacion" class="block pl-6 text-[14px] font-semibold text-amber-800">{{ d.observacion }}</span>
          </li>
        </ul>

        <!-- Listo para llevar: entregar es lo que sigue. Antes de eso, editar. -->
        <div v-if="!p.cobrada || puedeEntregar(p)" class="mt-3 flex flex-wrap gap-2">
          <button v-if="!p.cobrada" @click="abrir(p)" class="aj-boton-suave min-h-12 flex-1">Editar</button>
          <button
            v-if="puedeEntregar(p)"
            @click="entregar(p)" :disabled="entregando === p.id"
            class="min-h-12 flex-[2]" :class="p.estado === 'listo' ? 'aj-boton' : 'aj-boton-suave'"
          >{{ entregando === p.id ? "Guardando…" : "Marcar entregado" }}</button>
        </div>
      </article>
    </div>

    <!-- ===== Panel de edición ===== -->
    <HojaInterna :abierta="!!abierto" :titulo="abierto?.destino ?? ''" gris ancho="sm:max-w-lg" @cerrar="intentarCerrar">
      <template #titulo>
        <span :class="destinoPreview ? 'text-ajustes-texto-3 line-through' : ''">{{ abierto.destino }}</span>
        <template v-if="destinoPreview"> <span class="sr-only">pasa a</span><span aria-hidden="true">→</span> {{ destinoPreview }}</template>
      </template>
      <template #detalle>Pedido #{{ abierto.id }}</template>

      <!-- Destino -->
      <button
        @click="panelDestino = !panelDestino" :aria-expanded="panelDestino"
        class="aj-boton-suave min-h-12 w-full"
      >Cambiar de mesa o a domicilio</button>

      <div v-if="panelDestino" class="in-tarjeta mt-2 p-3.5">
        <label for="mover-mesa" class="in-etiqueta">Moverlo a otra mesa</label>
        <select id="mover-mesa" class="aj-campo min-h-12" @change="$event.target.value && moverA($event.target.value)">
          <option value="">Elija la mesa…</option>
          <option v-for="m in mesas" :key="m.codigo" :value="m.codigo" :disabled="m.codigo === abierto.mesa_codigo">{{ m.nombre }}</option>
        </select>
        <button v-if="!abierto.es_domicilio" @click="pasarADomicilio" class="aj-boton-suave mt-2 min-h-12 w-full">Pasarlo a domicilio</button>
      </div>

      <!-- Platos -->
      <h3 class="in-titulo mt-5 mb-2.5">Platos</h3>
      <div
        v-for="d in detallesPreview" :key="d.id"
        class="in-tarjeta mb-2 p-3.5"
        :class="{
          'bg-[#FBEDEF]': d.marca === 'quitado',
          'bg-emerald-50': d.marca === 'nuevo',
          'bg-amber-50': d.marca === 'editado',
        }"
      >
        <p v-if="d.marca" class="mb-1 text-[13px] font-bold"
           :class="{
             'text-alerta': d.marca === 'quitado',
             'text-emerald-800': d.marca === 'nuevo',
             'text-amber-900': d.marca === 'editado',
           }">
          {{ d.marca === 'quitado' ? 'Se quitará' : d.marca === 'nuevo' ? 'Nuevo' : 'Modificado' }}
        </p>
        <div class="flex items-start justify-between gap-3">
          <strong class="min-w-0 text-[16px] leading-snug font-bold" :class="d.marca === 'quitado' ? 'text-ajustes-texto-2 line-through' : ''">{{ d.nombre }}</strong>
          <span class="shrink-0 text-[15px] tabular-nums">{{ moneda.format(d.precio * d.cantidad) }}</span>
        </div>
        <p v-if="d.estacion" class="text-[14px] text-ajustes-texto-2">{{ d.estacion }}</p>
        <p v-if="d.observacion && editandoObs !== d.id" class="mt-0.5 text-[14px] leading-snug font-semibold text-amber-800">{{ d.observacion }}</p>

        <div class="mt-2 flex flex-wrap items-center gap-1.5">
          <template v-if="d.marca !== 'quitado'">
            <div class="inline-flex items-center rounded-xl bg-black/5">
              <button
                @click="sumar(d, -1)" :disabled="d.cantidad <= 1" :aria-label="`Uno menos de ${d.nombre}`"
                class="aj-pulsa grid size-11 place-items-center rounded-xl text-[21px] font-bold text-panel-marca disabled:opacity-35"
              >−</button>
              <span class="min-w-7 text-center text-[17px] font-bold tabular-nums" aria-live="polite">{{ d.cantidad }}</span>
              <button
                @click="sumar(d, 1)" :aria-label="`Uno más de ${d.nombre}`"
                class="aj-pulsa grid size-11 place-items-center rounded-xl text-[21px] font-bold text-panel-marca"
              >+</button>
            </div>
            <button
              v-if="editandoObs !== d.id" @click="empezarObs(d)"
              :aria-label="`${d.observacion ? 'Cambiar' : 'Agregar'} nota de ${d.nombre}`"
              class="aj-pulsa min-h-11 rounded-xl px-3 text-[15px] font-bold text-panel-marca"
            >Nota</button>
            <button @click="quitar(d)" :aria-label="`Quitar ${d.nombre}`" class="aj-pulsa ml-auto min-h-11 rounded-xl px-3 text-[15px] font-bold text-alerta">Quitar</button>
          </template>
          <button v-else @click="deshacerQuitar(d)" class="aj-boton-suave ml-auto bg-white">No quitarlo</button>
        </div>

        <div v-if="editandoObs === d.id && d.marca !== 'quitado'" class="mt-2">
          <input
            v-model="textoObs" type="text" maxlength="200" :aria-label="`Nota para ${d.nombre}`"
            placeholder="Sin cebolla, término medio…" class="aj-campo" @keyup.enter="guardarObs(d)"
          />
          <div class="mt-2 flex gap-2">
            <button @click="editandoObs = null" class="aj-boton-claro flex-1">Cancelar</button>
            <button @click="guardarObs(d)" class="aj-boton flex-1">Guardar nota</button>
          </div>
        </div>
      </div>

      <button
        @click="alternarAgregar" :aria-expanded="panelAgregar"
        class="aj-boton-punteado mt-1 min-h-12 w-full"
      >{{ panelAgregar ? "Cerrar la lista de platos" : "Agregar un plato" }}</button>

      <div v-if="panelAgregar" id="lista-agregar" class="mt-2 min-h-[55dvh]">
        <input v-model="buscarPlato" type="search" placeholder="Buscar plato" aria-label="Buscar plato" class="aj-campo min-h-12 bg-white" />
        <ul class="in-tarjeta mt-2 divide-y divide-ajustes-separador overflow-hidden">
          <li v-for="pl in platosFiltrados" :key="pl.id">
            <button
              :disabled="!pl.disponible" @click="agregar(pl)"
              class="flex min-h-[52px] w-full cursor-pointer items-center justify-between gap-3 px-3.5 py-2 text-left text-[16px] leading-snug font-semibold active:bg-ajustes-chip disabled:cursor-default disabled:text-ajustes-texto-3"
            >
              <span class="min-w-0">{{ pl.nombre }}</span>
              <span class="shrink-0 text-[15px] tabular-nums">{{ pl.disponible ? moneda.format(pl.precio) : "Agotado" }}</span>
            </button>
          </li>
          <li v-if="!platosFiltrados.length" class="px-3.5 py-4 text-[15px] text-ajustes-texto-2">Ningún plato se llama así.</li>
        </ul>
      </div>

      <!-- Historial: es la auditoría de ADR-007, visible -->
      <template v-if="abierto.novedades.length">
        <h3 class="in-titulo mt-6 mb-2">Cambios de este pedido</h3>
        <ul class="in-tarjeta p-3.5">
          <li v-for="(n, i) in abierto.novedades" :key="i" class="py-1 text-[14px] leading-snug">
            <span class="font-semibold">{{ n.descripcion }}</span>
            <span class="text-ajustes-texto-2"> · {{ n.autor }}</span>
          </li>
        </ul>
      </template>

      <!-- Pie fijo: nada se manda hasta tocar "Aplicar cambios" -->
      <template #pie>
        <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">{{ error }}</p>
        <button v-if="hayCambios" @click="confirmando = true" :disabled="aplicando" class="aj-boton min-h-14 w-full text-[17px]">
          Aplicar {{ cambios.length }} {{ cambios.length === 1 ? "cambio" : "cambios" }}
        </button>
        <p v-else class="py-1.5 text-center text-[15px] text-ajustes-texto-2">Nada se envía a cocina hasta que usted aplique los cambios.</p>
      </template>
    </HojaInterna>

    <!-- Confirmación antes de mandar a cocina -->
    <HojaInterna
      :abierta="confirmando" ancho="sm:max-w-sm"
      :titulo="`¿Aplicar ${cambios.length} ${cambios.length === 1 ? 'cambio' : 'cambios'}?`"
      detalle="Cocina lo ve marcado en rojo de inmediato."
      @cerrar="confirmando = false"
    >
      <ul class="rounded-2xl bg-ajustes-lista px-4 py-2.5">
        <li v-for="(c, i) in cambios" :key="i" class="py-1.5 text-[15px] leading-snug font-semibold">
          <template v-if="c.tipo === 'destino'">
            Mover a {{ c.es_domicilio ? "domicilio" : (mesas.find((m) => m.codigo === c.mesa)?.nombre ?? "otra mesa") }}
          </template>
          <template v-else-if="c.tipo === 'agregar'">Agregar {{ c.cantidad }}× {{ c.plato.nombre }}{{ c.observacion ? `, ${c.observacion}` : "" }}</template>
          <template v-else-if="c.tipo === 'quitar'">
            Quitar {{ abierto?.detalles.find((d) => d.id === c.detalle_id)?.nombre }}
          </template>
          <template v-else-if="c.tipo === 'cantidad'">
            {{ abierto?.detalles.find((d) => d.id === c.detalle_id)?.nombre }}: ahora {{ c.cantidad }}
          </template>
          <template v-else-if="c.tipo === 'observacion'">
            {{ abierto?.detalles.find((d) => d.id === c.detalle_id)?.nombre }}:
            {{ c.observacion || "sin nota" }}
          </template>
        </li>
      </ul>
      <template #pie>
        <div class="flex gap-2">
          <button @click="confirmando = false" class="aj-boton-suave min-h-[52px] flex-1">Volver</button>
          <button @click="aplicarCambios" :disabled="aplicando" class="aj-boton min-h-[52px] flex-1">{{ aplicando ? "Aplicando…" : "Aplicar" }}</button>
        </div>
      </template>
    </HojaInterna>
  </MarcoInterno>
</template>

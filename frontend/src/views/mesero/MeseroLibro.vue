<script setup>
/**
 * El libro de caja (SPEC-014): todo lo que entró y salió de cada caja, con
 * filtros por fecha, caja y tipo.
 *
 * Existe para una pregunta concreta: **¿cuadra lo que dice el sistema con lo
 * que dice el banco?** Por eso los totales son del rango filtrado completo,
 * no de las filas que caben en pantalla — sumar la lista a mano es justo lo
 * que este libro evita.
 *
 * No hay editar ni borrar, a propósito (SPEC-014, regla 3): un error se
 * corrige con el movimiento contrario, nunca reescribiendo el original. Por
 * eso el traslado entre cajas también vive aquí — es la operación legítima
 * para mover plata sin tocar nada.
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { listarMovimientos, trasladarEntreCajas, listarCajas } from "../../api/caja";
import CampoMonto from "../../components/caja/CampoMonto.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { formatearMoneda } from "../../lib/tema";

const movimientos = ref([]);
const totales = ref({ ingresos: 0, egresos: 0, neto: 0, cantidad: 0 });
const cajas = ref([]);
const cargando = ref(true);
// Hasta que llega la primera respuesta no se sabe nada: ni «$ 0» ni «no hay».
const hayDatos = ref(false);
const error = ref(null);
const aviso = ref(null);

// Filtros. Arranca sin rango: el caso más común al abrir es "qué pasó hoy",
// y lo último es exactamente eso.
const desde = ref("");
const hasta = ref("");
const cajaFiltro = ref("");
const tipoFiltro = ref("");

// "Más filtros" (SPEC-024): buscar un movimiento concreto cuando ya hay meses
// de historia. Plegados por defecto para no llenar el teléfono de campos.
const masFiltrosAbierto = ref(false);
const montoExacto = ref("");
const montoMin = ref("");
const montoMax = ref("");
const texto = ref("");
const conceptoFiltro = ref("");
const autorFiltro = ref("");
const personas = ref([]);
const hayMas = ref(false);
const cargandoMas = ref(false);

const CONCEPTOS = [
  ["venta", "Venta"], ["anulacion", "Anulación"], ["gasto", "Gasto"], ["traslado", "Traslado"],
  ["fondo_inicial", "Fondo inicial"], ["saldo_inicial", "Saldo inicial"],
  ["retiro_cierre", "Retiro al cierre"], ["diferencia_arqueo", "Diferencia de arqueo"], ["otro", "Otro"],
];

/** Cuántos de los filtros plegados están puestos: se lee en el botón cerrado. */
const filtrosOcultos = computed(() =>
  [montoExacto, montoMin, montoMax, texto, conceptoFiltro, autorFiltro]
    .filter((f) => String(f.value).trim() !== "").length
);

// Traslado entre cajas
const panelTraslado = ref(false);
const trasOrigen = ref(null);
const trasDestino = ref(null);
const trasMonto = ref(null);
const trasDescripcion = ref("");
const trasladando = ref(false);

const moneda = { format: formatearMoneda };

const hayFiltros = computed(() =>
  !!(desde.value || hasta.value || cajaFiltro.value || tipoFiltro.value) || filtrosOcultos.value > 0
);

/** Los movimientos agrupados por día, que es como se lee un libro. */
const porDia = computed(() => {
  const mapa = new Map();
  for (const m of movimientos.value) {
    const dia = new Date(m.creado).toLocaleDateString("es-CO",
      { weekday: "long", day: "numeric", month: "long" });
    if (!mapa.has(dia)) mapa.set(dia, []);
    mapa.get(dia).push(m);
  }
  return [...mapa.entries()].map(([dia, items]) => ({ dia, items }));
});

function filtros() {
  return {
    desde: desde.value, hasta: hasta.value, caja: cajaFiltro.value, tipo: tipoFiltro.value,
    // Con valor exacto no se mandan mínimo ni máximo: el servidor tampoco los usaría.
    monto: montoExacto.value,
    monto_min: montoExacto.value ? "" : montoMin.value,
    monto_max: montoExacto.value ? "" : montoMax.value,
    q: texto.value.trim(), concepto: conceptoFiltro.value, autor: autorFiltro.value,
  };
}

// Cambiar dos filtros seguidos deja dos consultas en camino: solo cuenta la
// última, llegue en el orden que llegue.
let consulta = 0;
async function cargar() {
  const mia = ++consulta;
  error.value = null;
  try {
    const r = await listarMovimientos(filtros());
    if (mia !== consulta) return;
    hayDatos.value = true;
    movimientos.value = r.movimientos ?? [];
    totales.value = r.totales ?? { ingresos: 0, egresos: 0, neto: 0, cantidad: 0 };
    hayMas.value = r.hay_mas ?? false;
    personas.value = r.personas ?? [];
  } catch (e) {
    error.value = e.response?.data?.detalle || "Revise la conexión e intente de nuevo.";
  } finally {
    cargando.value = false;
  }
}

/** La siguiente tanda del mismo filtro, sumada al final (SPEC-024). */
async function cargarMas() {
  cargandoMas.value = true;
  try {
    const r = await listarMovimientos({ ...filtros(), desde_fila: movimientos.value.length });
    movimientos.value = [...movimientos.value, ...(r.movimientos ?? [])];
    hayMas.value = r.hay_mas ?? false;
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudieron cargar más movimientos.";
  } finally {
    cargandoMas.value = false;
  }
}

// El texto y los montos se buscan al dejar de escribir, no con cada tecla.
let espera = null;
watch([texto, montoExacto, montoMin, montoMax], () => {
  clearTimeout(espera);
  espera = setTimeout(cargar, 400);
});

function limpiarFiltros() {
  desde.value = hasta.value = cajaFiltro.value = tipoFiltro.value = "";
  montoExacto.value = montoMin.value = montoMax.value = texto.value = "";
  conceptoFiltro.value = autorFiltro.value = "";
  clearTimeout(espera);
  cargar();
}

/** Atajo: el rango de hoy, que es el que más se usa al cuadrar. */
function hoy() {
  const d = new Date();
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  desde.value = hasta.value = iso;
  cargar();
}

async function hacerTraslado() {
  if (trasladando.value) return;
  if (trasOrigen.value === trasDestino.value) {
    error.value = "El origen y el destino son la misma caja.";
    return;
  }
  error.value = null;
  trasladando.value = true;
  try {
    const r = await trasladarEntreCajas(
      trasOrigen.value, trasDestino.value, Number(trasMonto.value), trasDescripcion.value);
    aviso.value = `${r.origen.caja} queda en ${moneda.format(r.origen.saldo)} · `
      + `${r.destino.caja} en ${moneda.format(r.destino.saldo)}`;
    setTimeout(() => (aviso.value = null), 6000);
    trasMonto.value = null;
    trasDescripcion.value = "";
    panelTraslado.value = false;
    await Promise.all([cargar(), cargarCajas()]);
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo hacer el traslado.";
  } finally {
    trasladando.value = false;
  }
}

async function cargarCajas() {
  try {
    cajas.value = await listarCajas();
  } catch {
    // Sin las cajas solo falta el filtro; se vuelven a pedir con el libro.
    return;
  }
  if (trasOrigen.value === null) trasOrigen.value = cajas.value[0]?.id ?? null;
  if (trasDestino.value === null) trasDestino.value = cajas.value[1]?.id ?? null;
}

function reintentar() {
  cargando.value = true;
  return Promise.all([cargar(), cajas.value.length ? null : cargarCajas()]);
}

function hora(iso) {
  return new Date(iso).toLocaleTimeString("es-CO",
    { hour: "2-digit", minute: "2-digit" });
}

onMounted(async () => {
  // Activos enlaza aquí con `?caja=` para mostrar de dónde salió ese saldo
  // (SPEC-020). Se aplica ANTES de cargar, o se vería primero el libro
  // completo y luego un salto al filtrado.
  const desdeActivos = Number(useRoute().query.caja);
  if (desdeActivos) cajaFiltro.value = desdeActivos;

  await reintentar();
});
</script>

<template>
  <MarcoInterno titulo="Libro de caja" ancho="max-w-5xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <p v-if="error && hayDatos" role="alert" class="in-aviso in-aviso--mal mb-4">
      {{ error }}
    </p>
    <p v-if="aviso" role="status" class="in-aviso in-aviso--bien mb-4">
      {{ aviso }}
    </p>

    <!-- ===== Totales del rango ===== -->
    <!-- En telefono, tres renglones de una misma tarjeta: tres columnas dejaban
         71px para un numero de 128px (SPEC-022 A3/B2). -->
    <dl class="in-tarjeta grid divide-y divide-ajustes-separador sm:grid-cols-3 sm:divide-x sm:divide-y-0">
      <div
        v-for="t in [
          { n: 'Entró', v: totales.ingresos, c: 'text-emerald-800' },
          { n: 'Salió', v: totales.egresos, c: 'text-alerta' },
          { n: 'Neto', v: totales.neto, c: '' },
        ]"
        :key="t.n" class="flex items-baseline justify-between gap-3 px-4 py-3 sm:block sm:py-4"
      >
        <dt class="text-[15px] font-semibold text-ajustes-texto-2">{{ t.n }}</dt>
        <dd class="text-[21px] leading-tight font-extrabold tracking-[-0.02em] break-words tabular-nums sm:mt-0.5 sm:text-[26px]" :class="t.c">{{ hayDatos ? moneda.format(t.v) : "—" }}</dd>
      </div>
    </dl>

    <!-- ===== Filtros ===== -->
    <div class="in-tarjeta mt-3 p-4">
      <div class="grid grid-cols-2 items-end gap-2.5 sm:flex sm:flex-wrap">
        <div>
          <label for="desde" class="in-etiqueta">Desde</label>
          <input
            id="desde" v-model="desde" type="date" @change="cargar"
            class="aj-campo"
          />
        </div>
        <div>
          <label for="hasta" class="in-etiqueta">Hasta</label>
          <input
            id="hasta" v-model="hasta" type="date" @change="cargar"
            class="aj-campo"
          />
        </div>
        <div>
          <label for="f-caja" class="in-etiqueta">Caja</label>
          <select
            id="f-caja" v-model="cajaFiltro" @change="cargar"
            class="aj-campo"
          >
            <option value="">Todas</option>
            <option v-for="c in cajas" :key="c.id" :value="c.id">{{ c.nombre }}</option>
          </select>
        </div>
        <div>
          <label for="f-tipo" class="in-etiqueta">Tipo</label>
          <select
            id="f-tipo" v-model="tipoFiltro" @change="cargar"
            class="aj-campo"
          >
            <option value="">Todo</option>
            <option value="ingreso">Solo lo que entró</option>
            <option value="egreso">Solo lo que salió</option>
          </select>
        </div>

        <button
          @click="hoy"
          class="aj-boton-suave px-4"
        >Hoy</button>
        <button
          v-if="hayFiltros" @click="limpiarFiltros"
          class="aj-boton-claro px-3"
        >Quitar filtros</button>

        <button
          @click="masFiltrosAbierto = !masFiltrosAbierto" :aria-expanded="masFiltrosAbierto"
          class="px-4" :class="filtrosOcultos ? 'aj-boton' : 'aj-boton-suave'"
        >Más filtros<template v-if="filtrosOcultos"> ({{ filtrosOcultos }})</template></button>

        <button
          @click="panelTraslado = !panelTraslado"
          class="aj-boton-suave col-span-2 px-4 sm:ml-auto"
        >Trasladar entre cajas</button>
      </div>

      <!-- Más filtros (SPEC-024) -->
      <div v-if="masFiltrosAbierto" class="mt-4 grid grid-cols-1 gap-2.5 border-t border-marca/12 pt-4 sm:grid-cols-2 lg:grid-cols-3">
        <div class="sm:col-span-2 lg:col-span-3">
          <label for="f-texto" class="in-etiqueta">Buscar</label>
          <input
            id="f-texto" v-model="texto" type="search" maxlength="100"
            placeholder="Descripción o número de tiquete (Ef-2026-00123 o 123)"
            class="aj-campo w-full"
          />
        </div>
        <div>
          <label for="f-exacto" class="in-etiqueta">Valor exacto</label>
          <input
            id="f-exacto" v-model="montoExacto" type="number" min="0" inputmode="numeric" placeholder="100000"
            class="aj-campo w-full"
          />
        </div>
        <div>
          <label for="f-min" class="in-etiqueta">Valor desde</label>
          <input
            id="f-min" v-model="montoMin" type="number" min="0" inputmode="numeric" placeholder="0"
            :disabled="!!montoExacto"
            class="aj-campo w-full"
          />
        </div>
        <div>
          <label for="f-max" class="in-etiqueta">Valor hasta</label>
          <input
            id="f-max" v-model="montoMax" type="number" min="0" inputmode="numeric" placeholder="sin tope"
            :disabled="!!montoExacto"
            class="aj-campo w-full"
          />
        </div>
        <div>
          <label for="f-concepto" class="in-etiqueta">Concepto</label>
          <select
            id="f-concepto" v-model="conceptoFiltro" @change="cargar"
            class="aj-campo w-full"
          >
            <option value="">Todos</option>
            <option v-for="[valor, nombre] in CONCEPTOS" :key="valor" :value="valor">{{ nombre }}</option>
          </select>
        </div>
        <div>
          <label for="f-autor" class="in-etiqueta">Registró</label>
          <select
            id="f-autor" v-model="autorFiltro" @change="cargar"
            class="aj-campo w-full"
          >
            <option value="">Cualquiera</option>
            <option v-for="p in personas" :key="p.id" :value="p.id">{{ p.username }}</option>
          </select>
        </div>
        <p v-if="montoExacto" class="text-[13px] leading-snug text-ajustes-texto-2 sm:col-span-2 lg:col-span-3">
          Con valor exacto no se usan "desde" ni "hasta".
        </p>
      </div>

      <!-- Traslado: la forma legítima de mover plata sin reescribir nada -->
      <div v-if="panelTraslado" class="mt-4 border-t border-marca/12 pt-4">
        <p class="mb-3 max-w-[42rem] text-[15px] leading-snug text-ajustes-texto-2">
          Consignar el efectivo en el banco, por ejemplo. Deja
          <strong>dos movimientos</strong>: uno que sale del origen y otro que entra al
          destino, así los dos saldos quedan bien solos.
        </p>
        <div class="flex flex-wrap items-end gap-2.5">
          <div>
            <label for="t-origen" class="in-etiqueta">De</label>
            <select id="t-origen" v-model="trasOrigen" class="aj-campo">
              <option v-for="c in cajas" :key="c.id" :value="c.id">{{ c.nombre }} · {{ moneda.format(c.saldo) }}</option>
            </select>
          </div>
          <div>
            <label for="t-destino" class="in-etiqueta">A</label>
            <select id="t-destino" v-model="trasDestino" class="aj-campo">
              <option v-for="c in cajas" :key="c.id" :value="c.id">{{ c.nombre }} · {{ moneda.format(c.saldo) }}</option>
            </select>
          </div>
          <div>
            <label for="t-monto" class="in-etiqueta">Monto</label>
            <CampoMonto id="t-monto" v-model="trasMonto" class="max-w-44" />
          </div>
          <input
            v-model="trasDescripcion" type="text" maxlength="200" placeholder="Consignación del día…" aria-label="Descripción del traslado"
            class="aj-campo min-w-48 flex-1"
          />
          <button
            @click="hacerTraslado" :disabled="trasladando || !trasMonto"
            class="aj-boton"
          >{{ trasladando ? "Trasladando…" : "Trasladar" }}</button>
        </div>
      </div>
    </div>

    <!-- ===== El libro ===== -->
    <Esqueleto v-if="cargando" que="el libro" :piezas="6" alto="4rem" class="mt-6" />
    <ErrorCarga v-else-if="!hayDatos" class="mt-4" titulo="No se pudo cargar el libro" :texto="error || undefined" @reintentar="reintentar" />

    <template v-else>
      <p v-if="!movimientos.length" class="in-vacio mt-4">
        {{ hayFiltros ? "Ningún movimiento con esos filtros." : "Todavía no hay movimientos." }}
      </p>

      <section v-for="grupo in porDia" :key="grupo.dia" class="mt-6">
        <h2 class="mb-2 px-1 text-[15px] font-bold first-letter:uppercase">
          {{ grupo.dia }}
        </h2>
        <ul class="in-tarjeta overflow-hidden">
          <li
            v-for="m in grupo.items" :key="m.id"
            class="flex items-center gap-3 border-b border-marca/8 px-4 py-3 last:border-b-0"
          >
            <!-- La flecha dice de un vistazo si entró o salió -->
            <span
              class="grid size-8 shrink-0 place-items-center rounded-full text-[15px] font-bold"
              :class="m.tipo === 'ingreso' ? 'bg-emerald-50 text-emerald-700' : 'bg-alerta/10 text-alerta'"
            >{{ m.tipo === 'ingreso' ? '↓' : '↑' }}</span>

            <div class="min-w-0 flex-1">
              <p class="line-clamp-2 text-[15px] leading-snug font-semibold text-tinta">
                {{ m.descripcion || m.concepto_texto }}
                <!-- El tiquete: es lo que se busca cuando reclaman una factura (SPEC-024) -->
                <span v-if="m.tiquete" class="ml-1 rounded-full bg-marca-suave px-2 py-0.5 text-[13px] font-bold whitespace-nowrap text-marca">{{ m.tiquete }}</span>
              </p>
              <p class="line-clamp-2 text-[13px] leading-snug text-ajustes-texto-2">
                <!-- La categoría va primero: en un gasto es lo que se busca
                     al repasar el libro (SPEC-020). -->
                <span v-if="m.categoria" class="font-semibold text-ajustes-texto-2">{{ m.categoria }} · </span>
                {{ hora(m.creado) }} · {{ m.caja }} · {{ m.autor }}
                <span v-if="m.fuera_de_turno" class="font-semibold text-amber-800">· fuera de turno</span>
              </p>
            </div>

            <span
              class="shrink-0 text-[15px] font-semibold tabular-nums"
              :class="m.tipo === 'ingreso' ? 'text-emerald-700' : 'text-alerta'"
            >{{ m.tipo === 'ingreso' ? '+' : '−' }}{{ moneda.format(m.monto) }}</span>
          </li>
        </ul>
      </section>

      <div v-if="movimientos.length && totales.cantidad > movimientos.length" class="mt-4 text-center">
        <p class="text-[13px] text-ajustes-texto-2">
          Mostrando {{ movimientos.length }} de {{ totales.cantidad }}.
          Los totales de arriba son de todo el filtro.
        </p>
        <button
          v-if="hayMas" @click="cargarMas" :disabled="cargandoMas"
          class="aj-boton-suave mt-2.5"
        >{{ cargandoMas ? "Cargando…" : `Cargar ${Math.min(100, totales.cantidad - movimientos.length)} más (quedan ${totales.cantidad - movimientos.length})` }}</button>
      </div>
    </template>
  </MarcoInterno>
</template>

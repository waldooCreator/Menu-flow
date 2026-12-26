<script setup>
/**
 * Activos líquidos (SPEC-020): cuánta plata hay ahora mismo y dónde.
 *
 * El saldo de cada caja ya se sabía calcular desde SPEC-014 — lo que no
 * existía era una pantalla que los mostrara juntos y sumados. Para saber
 * cuánto tenía el negocio había que abrir el Libro caja por caja.
 *
 * El desglose entre efectivo y banco no es decoración: son dos formas
 * distintas de cuadrar. El efectivo se cuenta con la mano al cerrar el turno;
 * una cuenta de banco se concilia contra el extracto.
 */
import { computed, nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  obtenerActivos, listarCategoriasGasto, registrarMovimiento,
  trasladarEntreCajas, fijarSaldoInicial, ajustarSaldo,
} from "../../api/caja";
import { useAuthStore } from "../../stores/auth";
import HojaInterna from "../../components/HojaInterna.vue";
import CampoMonto from "../../components/caja/CampoMonto.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { formatearMoneda } from "../../lib/tema";

const router = useRouter();
const auth = useAuthStore();

const datos = ref(null);
const categorias = ref([]);
const cargando = ref(true);
const error = ref(null);
const aviso = ref(null);

// Un solo panel abierto a la vez: "ingreso" | "gasto" | "traslado" | null,
// más los del administrador, que van por caja.
const panel = ref(null);
const guardando = ref(false);

const monto = ref(null);
const descripcion = ref("");
const cajaElegida = ref(null);
const categoriaElegida = ref(null);
const trasDestino = ref(null);

const cajaAdmin = ref(null);      // la caja sobre la que se fija o ajusta
const modoAdmin = ref(null);      // "arranque" | "ajuste"
const montoAdmin = ref(null);
const motivoAdmin = ref("");

const moneda = formatearMoneda;
// Fijar el saldo de arranque y ajustar una caja: lo mismo que pide el
// backend (`admin.cobro`), no el nombre del rol (SPEC-027 §2).
const esAdmin = computed(() => auth.puede("admin.cobro"));

const cajas = computed(() => datos.value?.cajas ?? []);
const saldoDeLaCaja = computed(
  () => cajas.value.find((c) => c.id === cajaElegida.value)?.saldo ?? 0
);

/**
 * De una caja no puede salir mas de lo que tiene: un saldo negativo no
 * significa nada. El servidor lo impide igual — esto solo evita que la
 * persona escriba todo el formulario para que se lo rechacen al final.
 */
const sePasa = computed(() => {
  if (panel.value === "ingreso" || !monto.value) return false;
  return Number(monto.value) > saldoDeLaCaja.value;
});
// Cajas vacias, que todavia esperan que alguien diga con cuanto arrancaron.
const sinArranque = computed(
  () => cajas.value.filter((c) => c.puede_declarar_arranque)
);

function avisar(texto) {
  aviso.value = texto;
  setTimeout(() => (aviso.value = null), 4000);
}

async function cargar() {
  error.value = null;
  try {
    const [activos, cats] = await Promise.all([
      obtenerActivos(),
      // Si falla, se pueden seguir viendo los saldos: registrar un gasto es
      // lo único que se queda sin poder hacer.
      listarCategoriasGasto().catch(() => []),
    ]);
    datos.value = activos;
    categorias.value = cats;
    if (cajaElegida.value === null) cajaElegida.value = activos.cajas[0]?.id ?? null;
    // La categoria NO se preselecciona a proposito. Con la primera puesta por
    // defecto, quien solo escribe monto y descripcion manda el gasto a la
    // categoria que estuviera de primera — y entonces el reporte de en que se
    // va la plata dice cualquier cosa. Se probo aqui mismo: un gasto de pollo
    // quedo registrado como nomina.
  } catch (e) {
    error.value = e.response?.data?.detalle || "Revise la conexión e intente de nuevo.";
  } finally {
    cargando.value = false;
  }
}

function abrirPanel(cual) {
  panel.value = panel.value === cual ? null : cual;
  monto.value = null;
  descripcion.value = "";
  categoriaElegida.value = null;
  error.value = null;
  if (cual === "traslado") {
    trasDestino.value = cajas.value.find((c) => c.id !== cajaElegida.value)?.id ?? null;
  }
  // En el teléfono se abre por debajo de lo que se ve: hay que acercarlo.
  if (panel.value) nextTick(() => document.getElementById("a-caja")?.scrollIntoView({ block: "center" }));
}

/** Devuelve true si guardó, para que cada acción solo cierre su panel. */
async function conGuardado(accion) {
  if (guardando.value) return false;
  if (!monto.value || Number(monto.value) <= 0) {
    error.value = "Escriba un monto mayor que cero.";
    return false;
  }
  guardando.value = true;
  error.value = null;
  try {
    await accion();
    await cargar();
    panel.value = null;
    return true;
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo registrar. Revise la conexión e intente de nuevo.";
    return false;
  } finally {
    guardando.value = false;
  }
}

async function guardarIngreso() {
  const ok = await conGuardado(() => registrarMovimiento(
    cajaElegida.value, "ingreso", Number(monto.value), descripcion.value));
  if (ok) avisar("Ingreso registrado");
}

async function guardarGasto() {
  if (!categoriaElegida.value) {
    error.value = "Elija en qué categoría va este gasto.";
    return;
  }
  const ok = await conGuardado(() => registrarMovimiento(
    cajaElegida.value, "egreso", Number(monto.value), descripcion.value,
    categoriaElegida.value));
  if (ok) avisar("Gasto registrado");
}

async function guardarTraslado() {
  const ok = await conGuardado(() => trasladarEntreCajas(
    cajaElegida.value, trasDestino.value, Number(monto.value), descripcion.value));
  if (ok) avisar("Traslado registrado");
}

function abrirAdmin(caja, modo) {
  cajaAdmin.value = caja;
  modoAdmin.value = modo;
  montoAdmin.value = modo === "ajuste" ? caja.saldo : null;
  motivoAdmin.value = "";
  error.value = null;
}

async function guardarAdmin() {
  if (guardando.value) return;
  if (montoAdmin.value === null || montoAdmin.value === "") {
    error.value = modoAdmin.value === "arranque" ? "Escriba con cuánto arrancó. Si no había nada, escriba 0." : "Escriba cuánto hay de verdad.";
    return;
  }
  guardando.value = true;
  error.value = null;
  try {
    if (modoAdmin.value === "arranque") {
      await fijarSaldoInicial(cajaAdmin.value.id, Number(montoAdmin.value));
      avisar(`«${cajaAdmin.value.nombre}» arranca con ${moneda(Number(montoAdmin.value))}`);
    } else {
      const r = await ajustarSaldo(
        cajaAdmin.value.id, Number(montoAdmin.value), motivoAdmin.value);
      avisar(r.sin_cambios
        ? "El saldo ya estaba en ese número: no se registró nada"
        : `Ajuste de ${moneda(r.ajuste)} registrado en el libro`);
    }
    cajaAdmin.value = null;
    await cargar();
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo guardar. Revise la conexión e intente de nuevo.";
  } finally {
    guardando.value = false;
  }
}

/** El libro filtrado por esa caja: de ahí salió el número, y hay que poder verlo. */
function verLibro(caja) {
  router.push({ name: "mesero-libro", query: { caja: caja.id } });
}

function cuando(iso) {
  if (!iso) return "sin movimientos";
  const dias = Math.floor((Date.now() - new Date(iso)) / 86400000);
  if (dias === 0) return "hoy";
  if (dias === 1) return "ayer";
  return `hace ${dias} días`;
}

onMounted(cargar);
</script>

<template>
  <MarcoInterno titulo="Activos" ancho="max-w-5xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <p v-if="error && datos && !panel && !cajaAdmin" role="alert" class="in-aviso in-aviso--mal mb-4">
      {{ error }}
    </p>
    <p v-if="aviso" role="status" class="in-aviso in-aviso--bien mb-4">
      {{ aviso }}
    </p>

    <Esqueleto v-if="cargando" que="los saldos" :piezas="4" alto="7rem" class="sm:grid-cols-2" />
    <ErrorCarga v-else-if="!datos" titulo="No se pudieron cargar los saldos" :texto="error || undefined" @reintentar="cargando = true; cargar()" />

    <template v-else>
      <!-- ===== El total ===== -->
      <section class="in-tarjeta p-4 sm:p-6">
        <p class="text-[15px] font-semibold text-ajustes-texto-2">Hay en total</p>
        <p class="mt-0.5 text-[34px] leading-tight font-extrabold tracking-[-0.025em] break-words tabular-nums sm:text-[42px]">
          {{ moneda(datos.total) }}
        </p>
        <div class="mt-4 grid grid-cols-[repeat(auto-fit,minmax(min(100%,8em),1fr))] gap-2.5">
          <div class="rounded-xl bg-marca/5 px-3.5 py-2.5">
            <p class="text-[13px] font-semibold text-ajustes-texto-2">En efectivo</p>
            <p class="mt-0.5 text-[16px] font-semibold tabular-nums break-words text-tinta sm:text-[18px]">
              {{ moneda(datos.total_efectivo) }}
            </p>
            <p class="mt-0.5 text-[13px] text-ajustes-texto-2">se cuenta a mano</p>
          </div>
          <div class="rounded-xl bg-marca/5 px-3.5 py-2.5">
            <p class="text-[13px] font-semibold text-ajustes-texto-2">En bancos</p>
            <p class="mt-0.5 text-[16px] font-semibold tabular-nums break-words text-tinta sm:text-[18px]">
              {{ moneda(datos.total_banco) }}
            </p>
            <p class="mt-0.5 text-[13px] text-ajustes-texto-2">se concilia con el extracto</p>
          </div>
        </div>
      </section>

      <!-- Aviso de arranque: solo mientras haya cajas sin estrenar -->
      <p
        v-if="esAdmin && sinArranque.length"
        class="in-aviso in-aviso--ojo mt-3"
      >
        {{ sinArranque.length === 1 ? "Una caja no tiene" : `${sinArranque.length} cajas no tienen` }}
        registrado con cuánto arrancaron. Hasta que lo haga, el total de arriba está incompleto.
      </p>

      <!-- ===== Cada caja ===== -->
      <ul class="mt-3 grid gap-2.5 sm:grid-cols-2">
        <li
          v-for="c in cajas" :key="c.id"
          class="in-tarjeta p-4"
        >
          <div class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
            <div class="min-w-0">
              <p class="truncate text-[15px] font-semibold text-tinta">{{ c.nombre }}</p>
              <p class="text-[13px] text-ajustes-texto-2">
                {{ c.tipo === "efectivo" ? "Efectivo" : "Banco o billetera" }}
                · {{ cuando(c.ultimo_movimiento) }}
              </p>
            </div>
            <p class="shrink-0 text-[20px] leading-none font-extrabold tabular-nums text-marca tracking-[-0.02em]">
              {{ moneda(c.saldo) }}
            </p>
          </div>
          <div class="mt-3 flex flex-wrap gap-1.5">
            <button
              @click="verLibro(c)"
              class="aj-boton-suave px-4"
            >Ver movimientos</button>
            <button
              v-if="esAdmin && c.puede_declarar_arranque"
              @click="abrirAdmin(c, 'arranque')"
              class="aj-boton-suave bg-amber-100 px-4 text-amber-950 hover:bg-amber-200"
            >Con cuánto arrancó</button>
            <button
              v-if="esAdmin"
              @click="abrirAdmin(c, 'ajuste')"
              class="aj-boton-suave px-4"
            >Ajustar</button>
          </div>
        </li>
      </ul>

      <!-- ===== Las acciones del día a día ===== -->
      <div class="mt-3 flex flex-wrap gap-2">
        <button
          v-for="b in [
            { v: 'ingreso', t: 'Registrar ingreso' },
            { v: 'gasto', t: 'Registrar gasto' },
            { v: 'traslado', t: 'Trasladar' },
          ]"
          :key="b.v" @click="abrirPanel(b.v)" :aria-expanded="panel === b.v"
          class="min-h-12 flex-1 px-4" :class="panel === b.v ? 'aj-boton' : 'aj-boton-suave'"
        >{{ b.t }}</button>
      </div>

      <div v-if="panel" class="mt-2.5 rounded-2xl border border-marca/15 bg-white p-4">
        <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">
          {{ error }}
        </p>

        <div class="grid gap-3 sm:grid-cols-2">
          <div>
            <label for="a-caja" class="in-etiqueta">
              {{ panel === "traslado" ? "Sale de" : "Caja" }}
            </label>
            <select
              id="a-caja" v-model="cajaElegida"
              class="aj-campo w-full"
            >
              <option v-for="c in cajas" :key="c.id" :value="c.id">
                {{ c.nombre }} · {{ moneda(c.saldo) }}
              </option>
            </select>
          </div>

          <div v-if="panel === 'traslado'">
            <label for="a-destino" class="in-etiqueta">Entra a</label>
            <select
              id="a-destino" v-model="trasDestino"
              class="aj-campo w-full"
            >
              <option v-for="c in cajas.filter((x) => x.id !== cajaElegida)" :key="c.id" :value="c.id">
                {{ c.nombre }} · {{ moneda(c.saldo) }}
              </option>
            </select>
          </div>

          <div v-if="panel === 'gasto'">
            <label for="a-cat" class="in-etiqueta">Categoría</label>
            <select
              id="a-cat" v-model="categoriaElegida"
              class="aj-campo w-full"
              :class="categoriaElegida ? 'border-marca/20' : 'border-amber-400'"
            >
              <option :value="null">Elija una…</option>
              <option v-for="c in categorias" :key="c.id" :value="c.id">{{ c.nombre }}</option>
            </select>
          </div>

          <div>
            <label for="a-monto" class="in-etiqueta">Monto</label>
            <CampoMonto id="a-monto" v-model="monto" :invalido="sePasa" @update:model-value="error = null" />
            <p v-if="sePasa" class="mt-1.5 text-[13px] leading-snug font-semibold text-alerta">
              Esa caja solo tiene {{ moneda(saldoDeLaCaja) }}.
            </p>
          </div>

          <div class="sm:col-span-2">
            <label for="a-desc" class="in-etiqueta">
              {{ panel === "gasto" ? "En qué exactamente" : "Descripción" }}
            </label>
            <input
              id="a-desc" v-model="descripcion" type="text" maxlength="200"
              :placeholder="panel === 'gasto' ? 'Pollo del jueves, recibo de la luz…' : 'Para qué es'"
              class="aj-campo w-full"
            />
            <p v-if="panel === 'gasto'" class="mt-1.5 text-[13px] leading-snug text-ajustes-texto-2">
              La categoría dice de qué tipo es; esto dice cuál fue.
            </p>
          </div>
        </div>

        <button
          @click="panel === 'ingreso' ? guardarIngreso() : panel === 'gasto' ? guardarGasto() : guardarTraslado()"
          :disabled="guardando || sePasa"
          class="aj-boton mt-4 min-h-12 w-full"
        >{{ guardando ? "Guardando…" : { ingreso: "Registrar ingreso", gasto: "Registrar gasto", traslado: "Trasladar" }[panel] }}</button>
      </div>
    </template>

    <!-- ===== Arranque / ajuste (solo administrador) ===== -->
    <HojaInterna
      :abierta="!!cajaAdmin"
      :titulo="modoAdmin === 'arranque' ? `¿Con cuánto arrancó ${cajaAdmin?.nombre}?` : `Ajustar ${cajaAdmin?.nombre}`"
      @cerrar="cajaAdmin = null"
    >
      <p class="text-[15px] leading-snug text-ajustes-texto-2">
        <template v-if="modoAdmin === 'arranque'">
          La plata que ya tenía el día que empezaron a usar el sistema. Se
          registra <strong class="text-panel-tinta">una sola vez</strong>: después se
          corrige con un ajuste.
        </template>
        <template v-else>
          Hoy el sistema dice <strong class="text-panel-tinta">{{ moneda(cajaAdmin.saldo) }}</strong>.
          Escriba lo que hay de verdad. No se borra nada: la diferencia queda
          en el libro con su nombre y su motivo.
        </template>
      </p>

      <label for="ad-monto" class="in-etiqueta mt-4">{{ modoAdmin === "arranque" ? "Saldo de arranque" : "Saldo real" }}</label>
      <CampoMonto id="ad-monto" v-model="montoAdmin" />

      <template v-if="modoAdmin === 'ajuste'">
        <label for="ad-motivo" class="in-etiqueta mt-3.5">¿Por qué?</label>
        <input
          id="ad-motivo" v-model="motivoAdmin" type="text" maxlength="200"
          placeholder="Comisión del banco, consignación no registrada…" class="aj-campo min-h-12"
        />
      </template>

      <template #pie>
        <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">{{ error }}</p>
        <div class="flex gap-2.5">
          <button @click="cajaAdmin = null" class="aj-boton-suave min-h-[52px] flex-1">Cancelar</button>
          <button @click="guardarAdmin" :disabled="guardando" class="aj-boton min-h-[52px] flex-1">{{ guardando ? "Guardando…" : "Guardar" }}</button>
        </div>
      </template>
    </HojaInterna>
  </MarcoInterno>
</template>

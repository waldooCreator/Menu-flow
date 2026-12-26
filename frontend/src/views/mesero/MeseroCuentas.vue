<script setup>
/**
 * Cuentas por cobrar (SPEC-013).
 *
 * Es la pantalla de "qué se sirvió y todavía nadie pagó". Aquí se cobra, y
 * de aquí sale el dinero que después tiene que cuadrar con la caja.
 *
 * Regla vigente desde 2026-09-16: **cobrar significa que el cliente pagó
 * para irse**, y la mesa queda libre en el mismo paso — salvo que se marque
 * pago anticipado, que la deja ocupada (decisión del autor).
 *
 * SPEC-028: la cuenta se imprime antes de cobrar y el recibo después. Si la
 * impresora falla se avisa junto al botón, y se cobra igual.
 */
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute } from "vue-router";
import { listarCuentas, obtenerCuenta, cerrarCuenta, anularCuenta } from "../../api/cuentas";
import { listarCajas } from "../../api/caja";
import BotonImprimir from "../../components/BotonImprimir.vue";
import CampoMonto from "../../components/caja/CampoMonto.vue";
import HojaInterna from "../../components/HojaInterna.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { emitir } from "../../lib/llamados";
import { formatearMoneda } from "../../lib/tema";
import { useAuthStore } from "../../stores/auth";

// Cobrar es `caja.cobrar` (SPEC-027 §2; antes, «meseros pueden cobrar»).
// Quien solo toma pedidos ve las cuentas y puede anular, pero no cobra.
const auth = useAuthStore();
const puedeCobrar = computed(() => auth.puede("caja.cobrar"));

const cuentas = ref([]);
const mediosPago = ref([]);
const cargando = ref(true);
const sinConexion = ref(false);
const abriendo = ref(null);     // id de la cuenta que se está trayendo
const abierta = ref(null);      // cuenta con detalle
const error = ref(null);
const cobrando = ref(false);
const aplicaPropina = ref(true);
const medioElegido = ref(null);
const anulando = ref(false);
const motivo = ref("");
// Pago anticipado: el cliente paga y sigue en la mesa (SPEC-013, 2026-09-16).
const anticipado = ref(false);
const aviso = ref(null); // { texto, cuentaId } de lo último que se cobró
let quitarAviso = null;
// Vuelto (SPEC-025): solo aplica en efectivo, y es opcional.
const recibido = ref(null);

const moneda = { format: formatearMoneda };

const cajaElegida = computed(() => mediosPago.value.find((m) => m.id === medioElegido.value));
const esEfectivo = computed(() => cajaElegida.value?.tipo === "efectivo");
/** Lo que falta o sobra, calculado en el momento — el servidor recalcula igual al cobrar. */
const vuelto = computed(() => {
  if (!esEfectivo.value || recibido.value === null || !abierta.value) return null;
  return recibido.value - totalCuenta.value;
});
const totalCuenta = computed(() =>
  abierta.value ? abierta.value.subtotal + (aplicaPropina.value ? abierta.value.propina : 0)
    + abierta.value.impuesto + (abierta.value.envio || 0) : 0
);

const totalPorCobrar = computed(() =>
  cuentas.value.reduce((t, c) => t + c.total, 0)
);

/**
 * Con cuánto suele pagar la gente esta cuenta: el total subido al siguiente
 * billete. Con 118.800 los billetes sueltos no alcanzaban y no salía ninguno.
 */
const sugerencias = computed(() => {
  const total = totalCuenta.value;
  if (!(total > 0)) return [];
  const montos = [10000, 20000, 50000, 100000].map((b) => Math.ceil(total / b) * b);
  return [...new Set(montos)].filter((m) => m > total).sort((a, b) => a - b);
});

async function cargar() {
  try {
    cuentas.value = await listarCuentas("abierta");
    sinConexion.value = false;
    await revisarAbierta();
  } catch {
    // Un fallo no puede verse como «no hay cuentas»: alguien se iría sin pagar.
    sinConexion.value = true;
  } finally {
    cargando.value = false;
  }
}

/**
 * Con la cuenta en pantalla, otro mesero puede agregarle un plato o cobrarla.
 * Antes se seguía viendo el total viejo: se le decía un valor al cliente y se
 * cobraba otro.
 */
const cambio = ref(""); // qué cambió, a la vista junto al total
async function revisarAbierta() {
  const vista = abierta.value;
  if (!vista || cobrando.value) return;
  const ahora = cuentas.value.find((c) => c.id === vista.id);
  if (!ahora) {
    abierta.value = null;
    if (sinRespuesta === vista.id) {
      aviso.value = { texto: `La cuenta de ${vista.destino} sí alcanzó a quedar cobrada.`, cuentaId: vista.id };
      return;
    }
    emitir("menuflow:aviso", { texto: `Otra persona ya cerró la cuenta de ${vista.destino}.`, tipo: "bien" });
    return;
  }
  const detalle = await obtenerCuenta(vista.id);
  if (abierta.value?.id === vista.id && !cobrando.value) ponerAlDia(detalle);
}

/** Cambia el detalle por el del servidor. `true` si ya no vale lo mismo. */
function ponerAlDia(detalle) {
  const antes = totalCuenta.value;
  abierta.value = detalle;
  if (totalCuenta.value === antes) return false;
  cambio.value = `La cuenta cambió: iba en ${moneda.format(antes)}. Revísela antes de cobrar.`;
  return true;
}

// La cuenta que se mandó a cobrar y no contestó: quizá sí quedó cobrada.
let sinRespuesta = null;

async function cargarMedios() {
  if (!puedeCobrar.value || mediosPago.value.length) return;
  try {
    mediosPago.value = await listarCajas();
  } catch {
    // Se vuelve a pedir al abrir una cuenta.
  }
}

async function abrir(cuenta) {
  if (abriendo.value) return;
  error.value = null;
  motivo.value = "";
  anulando.value = false;
  aviso.value = null;
  cambio.value = "";
  abriendo.value = cuenta.id;
  try {
    const [detalle] = await Promise.all([obtenerCuenta(cuenta.id), cargarMedios()]);
    abierta.value = detalle;
  } catch (e) {
    emitir("menuflow:aviso", {
      texto: e.response?.data?.detalle || "No se pudo abrir la cuenta. Revise la conexión e intente de nuevo.", tipo: "mal",
    });
    return;
  } finally {
    abriendo.value = null;
  }
  aplicaPropina.value = abierta.value.aplica_propina;
  anticipado.value = false;
  recibido.value = null;
  medioElegido.value = mediosPago.value[0]?.id ?? null;
}

async function cobrar() {
  if (cobrando.value) return;
  if (!medioElegido.value) {
    error.value = "Elija con qué medio de pago se cobró.";
    return;
  }
  if (esEfectivo.value && vuelto.value !== null && vuelto.value < 0) {
    error.value = `Faltan ${moneda.format(-vuelto.value)}: eso no alcanza para cobrar la cuenta.`;
    return;
  }
  cobrando.value = true;
  error.value = null;
  try {
    const liberar = !anticipado.value && !!abierta.value.mesa_codigo;
    const recibidoEfectivo = esEfectivo.value ? recibido.value : null;
    const cuentaId = abierta.value.id;
    // Un último vistazo: la lista se refresca cada diez segundos, y en ese rato
    // pudo entrar otro plato. Se cobra lo que se le dijo al cliente, o se avisa.
    const fresca = await obtenerCuenta(cuentaId);
    if (fresca.estado === "abierta" && ponerAlDia(fresca)) return;
    const cerrada = await cerrarCuenta(
      cuentaId, medioElegido.value, aplicaPropina.value, liberar, recibidoEfectivo);
    abierta.value = null;
    await cargar();
    const destino = cerrada.destino;
    // El vuelto es lo primero que quien cobra necesita ver (SPEC-025).
    const vueltoTexto = cerrada.vuelto_efectivo ? ` · Vuelto: ${moneda.format(cerrada.vuelto_efectivo)}` : "";
    let texto;
    if (!cerrada.mesa_codigo) {
      texto = `${destino} cobrado: ${moneda.format(cerrada.total)} · ${cerrada.medio_pago}${vueltoTexto}`;
    } else if (liberar) {
      texto = `${destino} cobrada y libre: ${moneda.format(cerrada.total)} · ${cerrada.medio_pago}${vueltoTexto}`;
    } else {
      texto = `${destino} cobrada por anticipado: la mesa sigue ocupada. Si piden algo más, es un pedido nuevo.${vueltoTexto}`;
    }
    aviso.value = { texto, cuentaId };
    // Un minuto: da tiempo de ver si el recibo salió y pedirlo si no.
    clearTimeout(quitarAviso);
    quitarAviso = setTimeout(() => (aviso.value = null), 60000);
  } catch (e) {
    if (!e.response) sinRespuesta = abierta.value?.id ?? null;
    error.value = e.response?.data?.detalle || "Se cortó la conexión. Si alcanzó a quedar cobrada se lo decimos aquí en unos segundos; si no, cobre otra vez.";
  } finally {
    cobrando.value = false;
  }
}

async function confirmarAnulacion() {
  if (cobrando.value) return;
  error.value = null;
  if (!motivo.value.trim()) {
    error.value = "Escriba por qué se anula la cuenta.";
    return;
  }
  cobrando.value = true;
  try {
    await anularCuenta(abierta.value.id, motivo.value);
    abierta.value = null;
    await cargar();
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo anular. Revise la conexión e intente de nuevo.";
  } finally {
    cobrando.value = false;
  }
}

let temporizador = null;
let pidiendoDesde = Number(useRoute().query.cuenta) || null;
onMounted(async () => {
  temporizador = setInterval(cargar, 10000);
  await Promise.all([cargar(), cargarMedios()]);
  // Desde el Salón se viene a cobrar UNA mesa: se abre de una vez.
  const pedida = cuentas.value.find((c) => c.id === pidiendoDesde);
  if (pedida) abrir(pedida);
  else if (pidiendoDesde && !sinConexion.value) emitir("menuflow:aviso", { texto: "Esa cuenta ya no está por cobrar.", tipo: "bien" });
  pidiendoDesde = null;
});
onUnmounted(() => {
  clearInterval(temporizador);
  clearTimeout(quitarAviso);
});
</script>

<template>
  <MarcoInterno titulo="Cuentas por cobrar" ancho="max-w-6xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <div v-if="aviso" class="in-aviso in-aviso--bien mb-4 flex items-start gap-2 pr-1.5">
      <div class="min-w-0 flex-1">
        <p role="status" class="text-[17px] leading-snug font-bold">{{ aviso.texto }}</p>
        <p class="mt-1 mb-2.5 text-[14px] font-medium">Si el recibo no salió solo, imprímalo aquí.</p>
        <BotonImprimir
          papel="recibo" :id="aviso.cuentaId"
          class="aj-pulsa min-h-11 rounded-xl bg-white px-4 text-[15px] font-bold text-panel-marca"
        >Imprimir recibo</BotonImprimir>
      </div>
      <button type="button" aria-label="Quitar el aviso" @click="aviso = null" class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
      </button>
    </div>

    <Esqueleto v-if="cargando" que="las cuentas" :piezas="6" alto="4.75rem" class="sm:grid-cols-2 xl:grid-cols-3" />

    <ErrorCarga v-else-if="sinConexion && !cuentas.length" titulo="No se pudieron cargar las cuentas" @reintentar="cargar" />

    <div v-else-if="cuentas.length === 0" class="in-vacio">
      <p class="text-[17px] font-bold text-panel-tinta">No hay cuentas por cobrar</p>
      <p class="mt-1">Aparecen aquí apenas una mesa hace su primer pedido.</p>
    </div>

    <template v-else>
      <p class="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 px-1 text-[15px] text-ajustes-texto-2">
        <span>{{ cuentas.length }} {{ cuentas.length === 1 ? "cuenta abierta" : "cuentas abiertas" }}</span>
        <span>Sin cobrar <strong class="ml-1 text-[19px] font-extrabold text-panel-tinta tabular-nums">{{ moneda.format(totalPorCobrar) }}</strong></span>
      </p>

      <ul class="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
        <li v-for="c in cuentas" :key="c.id">
          <button
            @click="abrir(c)" :aria-busy="abriendo === c.id"
            class="in-tarjeta aj-pulsa flex min-h-[76px] w-full flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 py-3.5 text-left"
            :class="{ 'opacity-60': abriendo === c.id }"
          >
            <span class="min-w-0 flex-1">
              <strong class="block text-[20px] leading-tight font-extrabold tracking-[-0.015em] break-words">{{ c.destino }}</strong>
              <span class="mt-0.5 block text-[14px] text-ajustes-texto-2">Cuenta #{{ c.id }}</span>
            </span>
            <span class="flex shrink-0 items-center gap-2 text-[18px] font-bold text-panel-marca tabular-nums">
              {{ moneda.format(c.total) }}
              <svg class="size-4 text-ajustes-texto-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
            </span>
          </button>
        </li>
      </ul>
    </template>

    <!-- ===== Panel de cobro =====
         El total y el botón van en el pie, siempre a la vista: antes había que
         bajar toda la cuenta para llegar a «Cobrar», y un error salía arriba,
         donde ya nadie estaba mirando. -->
    <HojaInterna
      :abierta="!!abierta" :titulo="anulando ? `Anular la cuenta de ${abierta?.destino}` : abierta?.destino ?? ''"
      :detalle="`Cuenta #${abierta?.id}`" ancho="sm:max-w-lg"
      @cerrar="abierta = null"
    >
      <template v-if="!anulando">
        <!-- Consumo, agrupado por pedido: es como se fue pidiendo -->
        <template v-for="p in abierta.pedidos" :key="p.id">
          <ul class="mb-2">
            <li v-for="(d, i) in p.detalles" :key="i" class="flex justify-between gap-3 py-1.5 text-[16px] leading-snug">
              <span class="min-w-0">
                <span class="font-bold tabular-nums">{{ d.cantidad }}×</span> {{ d.nombre }}
                <span v-if="d.observacion" class="block text-[14px] font-semibold text-amber-800">{{ d.observacion }}</span>
              </span>
              <span class="shrink-0 tabular-nums">{{ moneda.format(d.precio * d.cantidad) }}</span>
            </li>
          </ul>
        </template>

        <div class="mt-3 border-t border-ajustes-borde pt-3 text-[16px]">
          <div class="flex justify-between py-1">
            <span class="text-ajustes-texto-2">Subtotal</span>
            <span class="tabular-nums">{{ moneda.format(abierta.subtotal) }}</span>
          </div>

          <!-- La propina es VOLUNTARIA: tiene que poder quitarse -->
          <label class="flex min-h-11 cursor-pointer items-center justify-between gap-3">
            <span class="flex items-center gap-2.5">
              <input type="checkbox" v-model="aplicaPropina" class="size-5 cursor-pointer accent-panel-marca" />
              Propina (voluntaria)
            </span>
            <span class="tabular-nums">{{ moneda.format(aplicaPropina ? abierta.propina : 0) }}</span>
          </label>

          <div v-if="abierta.impuesto > 0" class="flex justify-between py-1">
            <span class="text-ajustes-texto-2">Impuesto</span>
            <span class="tabular-nums">{{ moneda.format(abierta.impuesto) }}</span>
          </div>

          <!-- Costo de envío del domicilio (SPEC-013/025): fijo, no cambia aquí -->
          <div v-if="abierta.envio > 0" class="flex justify-between py-1">
            <span class="text-ajustes-texto-2">Envío</span>
            <span class="tabular-nums">{{ moneda.format(abierta.envio) }}</span>
          </div>
        </div>

        <!-- La cuenta en papel, para que el cliente la revise antes de pagar -->
        <BotonImprimir
          papel="cuenta" :id="abierta.id"
          :extra="{ propina: aplicaPropina ? abierta.propina : 0 }"
          class="aj-boton-suave mt-3 min-h-12 w-full"
        >Imprimir la cuenta</BotonImprimir>

        <template v-if="puedeCobrar">
          <h3 id="medio-pago" class="in-titulo mt-6 mb-2.5">¿Con qué pagó?</h3>
          <p v-if="!mediosPago.length" role="alert" class="in-aviso in-aviso--mal">
            No se pudieron cargar los medios de pago. Cierre la cuenta y vuelva a abrirla.
          </p>
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-3" role="group" aria-labelledby="medio-pago">
            <button
              v-for="m in mediosPago" :key="m.id"
              @click="medioElegido = m.id; error = null" :aria-pressed="medioElegido === m.id"
              class="aj-pulsa min-h-[52px] rounded-xl px-2 text-[16px] leading-tight font-bold"
              :class="medioElegido === m.id
                ? 'bg-panel-marca text-white'
                : 'bg-ajustes-chip text-panel-tinta'"
            >{{ m.nombre }}</button>
          </div>

          <!-- Vuelto (SPEC-025): solo en efectivo, opcional -->
          <div v-if="esEfectivo" class="mt-5">
            <label for="recibido" class="in-titulo block">¿Con cuánto pagó? <span class="text-[15px] font-medium tracking-normal text-ajustes-texto-2">(opcional)</span></label>
            <div class="mt-2.5 flex flex-wrap gap-2">
              <button @click="recibido = totalCuenta" class="aj-chip" :aria-pressed="recibido === totalCuenta">Exacto</button>
              <button
                v-for="monto in sugerencias" :key="monto"
                @click="recibido = monto" :aria-pressed="recibido === monto"
                class="aj-chip tabular-nums"
              >{{ moneda.format(monto) }}</button>
            </div>
            <CampoMonto id="recibido" v-model="recibido" placeholder="Otro valor" class="mt-2" />
            <p
              v-if="vuelto !== null" role="status"
              class="mt-2 rounded-xl px-3.5 py-2.5 text-[20px] font-extrabold tabular-nums"
              :class="vuelto < 0 ? 'bg-alerta/8 text-alerta' : 'bg-emerald-50 text-emerald-900'"
            >{{ vuelto < 0 ? `Faltan ${moneda.format(-vuelto)}` : `Vuelto: ${moneda.format(vuelto)}` }}</p>
          </div>

          <!-- Qué significa cobrar (SPEC-013, revisado 2026-09-16) -->
          <template v-if="abierta.mesa_codigo">
            <label class="mt-5 flex min-h-12 cursor-pointer items-center gap-2.5 text-[16px] font-bold">
              <input v-model="anticipado" type="checkbox" class="size-5 cursor-pointer accent-panel-marca" />
              Pago anticipado: el cliente sigue en la mesa
            </label>
            <p
              class="rounded-xl px-3.5 py-3 text-[14px] leading-snug"
              :class="anticipado ? 'bg-[#FFF1D6] text-[#6B4600]' : 'bg-ajustes-chip text-ajustes-texto-2'"
            >
              <template v-if="!anticipado">
                Cobre cuando el cliente esté pagando para irse. {{ abierta.destino }} queda libre y a la cuenta ya no se le puede agregar nada.
              </template>
              <template v-else>
                La mesa queda ocupada. Si luego piden algo más, será un pedido nuevo con otra cuenta.
              </template>
            </p>
          </template>
        </template>
        <p v-else class="mt-5 rounded-xl bg-ajustes-chip px-3.5 py-3 text-[15px] leading-snug text-ajustes-texto-2">
          <strong class="text-panel-tinta">Su rol no cobra cuentas.</strong> Pídale a quien tenga la caja que la cobre.
        </p>

        <button
          @click="anulando = true; error = null"
          class="aj-pulsa mt-4 min-h-12 w-full rounded-xl text-[15px] font-bold text-alerta"
        >Anular esta cuenta</button>
      </template>

      <!-- Anular exige motivo, siempre -->
      <template v-else>
        <p class="mb-4 text-[15px] leading-snug text-ajustes-texto-2">
          Queda registrado a su nombre y no se puede deshacer.
        </p>
        <label for="motivo-anular" class="in-etiqueta">¿Por qué se anula?</label>
        <input
          id="motivo-anular" v-model="motivo" type="text" maxlength="200" @input="error = null"
          placeholder="Se tomó dos veces, el cliente se fue…" class="aj-campo min-h-12"
          :aria-invalid="error ? 'true' : undefined"
        />
      </template>

      <template v-if="puedeCobrar || anulando" #pie>
        <p v-if="cambio && !anulando" role="status" class="in-aviso in-aviso--ojo mb-3">{{ cambio }}</p>
        <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">{{ error }}</p>
        <template v-if="!anulando">
          <div class="mb-2.5 flex items-baseline justify-between">
            <span class="text-[16px] font-semibold text-ajustes-texto-2">Total</span>
            <b class="text-[28px] leading-none font-extrabold tracking-[-0.02em] tabular-nums">{{ moneda.format(totalCuenta) }}</b>
          </div>
          <button
            @click="cobrar" :disabled="cobrando || (vuelto !== null && vuelto < 0)"
            class="aj-boton min-h-14 w-full py-2 text-[17px] leading-tight whitespace-normal"
          >{{ cobrando ? "Cobrando…" : abierta.mesa_codigo && !anticipado ? `Cobrar y liberar ${abierta.destino}` : "Cobrar y cerrar cuenta" }}</button>
        </template>
        <div v-else class="flex gap-2">
          <button @click="anulando = false; error = null" class="aj-boton-suave min-h-[52px] flex-1">Volver</button>
          <button
            @click="confirmarAnulacion" :disabled="cobrando"
            class="aj-boton-peligro min-h-[52px] flex-1"
          >{{ cobrando ? "Anulando…" : "Anular cuenta" }}</button>
        </div>
      </template>
      <template v-else #pie>
        <div class="flex items-baseline justify-between">
          <span class="text-[16px] font-semibold text-ajustes-texto-2">Total</span>
          <b class="text-[28px] leading-none font-extrabold tracking-[-0.02em] tabular-nums">{{ moneda.format(totalCuenta) }}</b>
        </div>
        <p v-if="error" role="alert" class="in-aviso in-aviso--mal mt-3">{{ error }}</p>
      </template>
    </HojaInterna>
  </MarcoInterno>
</template>

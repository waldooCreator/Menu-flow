<script setup>
/**
 * Turno de caja (SPEC-014): caja abre y cierra los turnos DE LOS MESEROS —
 * no solo el propio de quien está frente a la pantalla (revisado
 * 2026-09-03).
 *
 * Rediseño 2026-11-30: abrir y cerrar pasaron a ser asistentes por pasos
 * (components/caja/). Esta vista solo los ubica, mantiene la lista de turnos
 * abiertos al lado y conserva lo que no cambió: los avisos de turnos viejos y
 * de ventas fuera de turno, y el registro de ingresos y gastos.
 *
 * Cobrar nunca depende de esto: si no hay turno abierto se cobra igual, y la
 * venta queda marcada "fuera de turno".
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { turnoActual, listarMovimientos, registrarMovimiento } from "../../api/caja";
import CampoMonto from "../../components/caja/CampoMonto.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import AsistenteAbrirTurno from "../../components/caja/AsistenteAbrirTurno.vue";
import AsistenteCerrarTurno from "../../components/caja/AsistenteCerrarTurno.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { emitir } from "../../lib/llamados";
import { formatearMoneda } from "../../lib/tema";

const route = useRoute();
const router = useRouter();

const turno = ref(null);              // el propio, si quien mira tiene uno
const otrosTurnosAbiertos = ref([]);
const cajas = ref([]);
const usuarios = ref([]);
const cajon = ref(null);
const yoId = ref(null);
const movimientos = ref([]);
const turnosViejos = ref([]);
const cargando = ref(true);
const errorCarga = ref(null);

// El apartado vive en la dirección: recargar o compartir el enlace deja la
// pantalla donde estaba.
const apartado = computed(() => (route.query.apartado === "cerrar" ? "cerrar" : "abrir"));
function irApartado(a) {
  router.replace({ query: { ...route.query, apartado: a } });
}

// "Cerrar turno" desde la lista abre el asistente ya parado en ese turno. La
// clave lo reinicia aunque se pida dos veces el mismo.
const turnoPedido = ref(null);
const claveCierre = ref(0);
function pedirCierre(t) {
  turnoPedido.value = t.id;
  claveCierre.value += 1;
  irApartado("cerrar");
}

const abiertos = computed(() => [...(turno.value ? [turno.value] : []), ...otrosTurnosAbiertos.value]);
const cajaEfectivo = computed(() => cajas.value.find((c) => c.es_efectivo) ?? null);
const cajasBanco = computed(() => cajas.value.filter((c) => !c.es_efectivo));
const fueraDeTurno = computed(() =>
  movimientos.value.filter((m) => m.fuera_de_turno && m.concepto === "venta")
);

let cargada = false;
async function cargar() {
  errorCarga.value = null;
  try {
    const r = await turnoActual();
    turno.value = r.abierto ? r.turno : null;
    otrosTurnosAbiertos.value = r.otros_turnos_abiertos ?? [];
    cajas.value = r.cajas ?? [];
    usuarios.value = r.usuarios ?? [];
    cajon.value = r.cajon ?? null;
    yoId.value = r.yo_id ?? null;
    turnosViejos.value = r.turnos_viejos ?? [];
    // El libro cambio de forma: ahora trae { totales, movimientos }.
    movimientos.value = (await listarMovimientos()).movimientos ?? [];
    if (movCaja.value === null) movCaja.value = cajas.value[0]?.id ?? null;
    cargada = true;
  } catch (e) {
    // Lo que ya se ve se queda: al abrir o cerrar un turno se vuelve a pedir
    // todo, y un fallo ahí borraba la confirmación de que sí se había hecho.
    if (cargada) return emitir("menuflow:aviso", { texto: "Los turnos de la lista pueden no estar al día. Revise la conexión.", tipo: "mal" });
    errorCarga.value = e.response?.status === 403
      ? "Su usuario no tiene permiso para manejar la caja."
      : "Revise la conexión e intente de nuevo.";
  } finally {
    cargando.value = false;
  }
}

function horaDe(iso) {
  const f = new Date(iso);
  return new Date().toDateString() === f.toDateString()
    ? `Abierto a las ${f.toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit" })}`
    : `Abierto desde el ${f.toLocaleDateString("es-CO", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`;
}

// --- Ingresos y gastos del propio turno (sin cambios de lógica) ---
const panelMovimiento = ref(false);
const movCaja = ref(null);
const movTipo = ref("egreso");
const movMonto = ref(null);
const movDescripcion = ref("");
const errorMov = ref(null);
const avisoMov = ref(null);

const guardandoMov = ref(false);
async function guardarMovimiento() {
  if (guardandoMov.value) return;
  errorMov.value = null;
  avisoMov.value = null;
  if (!(Number(movMonto.value) > 0)) {
    errorMov.value = "Escriba un monto mayor que cero.";
    return;
  }
  guardandoMov.value = true;
  try {
    await registrarMovimiento(movCaja.value, movTipo.value, Number(movMonto.value), movDescripcion.value);
    avisoMov.value = `${movTipo.value === "ingreso" ? "Ingreso" : "Gasto"} de ${formatearMoneda(Number(movMonto.value))} registrado.`;
    movMonto.value = null;
    movDescripcion.value = "";
    panelMovimiento.value = false;
    await cargar();
  } catch (e) {
    errorMov.value = e.response?.data?.detalle || "No se pudo registrar el movimiento. Revise la conexión e intente de nuevo.";
  } finally {
    guardandoMov.value = false;
  }
}

watch(() => route.query.apartado, () => { avisoMov.value = null; });
onMounted(cargar);
</script>

<template>
  <MarcoInterno titulo="Turno de caja" ancho="max-w-6xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <!-- Esqueleto de carga -->
    <div v-if="cargando" aria-busy="true" aria-label="Cargando la caja" class="flex flex-wrap gap-6">
      <div class="h-96 min-w-0 flex-[999_1_560px] animate-pulse rounded-3xl bg-white/70"></div>
      <div class="h-64 min-w-0 flex-[1_1_320px] animate-pulse rounded-3xl bg-white/70"></div>
    </div>

    <ErrorCarga v-else-if="errorCarga" titulo="No se pudo cargar la caja" :texto="errorCarga" @reintentar="cargando = true; cargar()" />

    <template v-else>
      <!-- Turnos que alguien dejó abiertos de días anteriores: se avisa, no se bloquea -->
      <div v-if="turnosViejos.length" class="mb-5 rounded-2xl border border-amber-300 bg-amber-50 p-4">
        <p class="font-bold text-amber-900">
          {{ turnosViejos.length === 1 ? "Hay un turno" : `Hay ${turnosViejos.length} turnos` }} sin cerrar de días anteriores
        </p>
        <p class="mt-1 text-[15px] text-amber-900/80">Mientras siga abierto, esa persona no puede abrir el suyo de hoy.</p>
        <ul class="mt-3 space-y-1.5">
          <li v-for="t in turnosViejos" :key="t.id" class="flex flex-wrap items-center justify-between gap-2 text-[15px] text-amber-900">
            <span>Turno de <strong>{{ t.responsable }}</strong> · {{ horaDe(t.abierto_en).toLowerCase() }}</span>
            <button
              type="button" @click="pedirCierre(t)"
              class="aj-boton-suave bg-white px-4 text-amber-950 hover:bg-amber-100"
            >Cerrarlo</button>
          </li>
        </ul>
      </div>

      <div class="flex flex-wrap items-start gap-6">
        <!-- Asistentes -->
        <div class="min-w-0 flex-[999_1_560px] in-tarjeta p-5 sm:p-6">
          <div role="group" aria-label="¿Qué va a hacer?" class="in-segmentos mb-5">
            <button
              v-for="a in [{ id: 'abrir', n: 'Abrir turno' }, { id: 'cerrar', n: 'Cerrar turno' }]" :key="a.id"
              type="button" :aria-pressed="apartado === a.id ? 'true' : 'false'" @click="irApartado(a.id)"
              class="min-h-12"
            >{{ a.n }}</button>
          </div>

          <AsistenteAbrirTurno
            v-if="apartado === 'abrir'"
            :usuarios="usuarios" :cajon="cajon" :caja-efectivo="cajaEfectivo"
            @abierto="cargar"
          />
          <AsistenteCerrarTurno
            v-else
            :key="claveCierre"
            :turnos="abiertos" :yo-id="yoId" :cajas-banco="cajasBanco" :turno-inicial-id="turnoPedido"
            @cerrado="cargar"
          />
        </div>

        <!-- Lado: quién está cobrando ahora -->
        <aside class="flex min-w-0 flex-[1_1_320px] flex-col gap-4">
          <section aria-labelledby="t-abiertos" class="in-tarjeta p-5">
            <h2 id="t-abiertos" class="text-[22px] leading-none font-extrabold tracking-[-0.02em]">Turnos abiertos</h2>
            <p class="mt-1.5 mb-3.5 text-[15px] text-ajustes-texto-2">
              {{ abiertos.length === 0 ? "Nadie tiene turno abierto ahora."
                : abiertos.length === 1 ? "1 persona está cobrando ahora." : `${abiertos.length} personas están cobrando ahora.` }}
            </p>
            <ul v-if="abiertos.length" class="flex flex-col gap-2.5">
              <li v-for="t in abiertos" :key="t.id" class="rounded-2xl border border-tinta/12 px-4 py-3">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="truncate text-[17px] font-bold">{{ t.responsable_nombre || t.responsable }}</span>
                  <span v-if="t.responsable_id === yoId" class="shrink-0 rounded-full bg-marca-suave px-2.5 py-0.5 text-[13px] font-bold text-marca">Su turno</span>
                </div>
                <p class="text-[15px] text-ajustes-texto-2">{{ horaDe(t.abierto_en) }}</p>
                <button
                  type="button" @click="pedirCierre(t)"
                  class="aj-boton-suave mt-2.5"
                >Cerrar turno</button>
              </li>
            </ul>
          </section>

          <!-- Ingresos y gastos: solo con turno propio abierto -->
          <section v-if="turno" aria-labelledby="t-mov" class="in-tarjeta p-5">
            <h2 id="t-mov" class="text-[20px] leading-none font-extrabold tracking-[-0.02em]">Ingresos y gastos</h2>
            <p class="mt-1.5 text-[15px] text-ajustes-texto-2">Plata que entra o sale de una caja durante su turno.</p>
            <p v-if="avisoMov" role="status" class="in-aviso in-aviso--bien mt-3">{{ avisoMov }}</p>
            <button
              type="button" :aria-expanded="panelMovimiento ? 'true' : 'false'" @click="panelMovimiento = !panelMovimiento"
              class="aj-boton-suave mt-3 min-h-12 w-full"
            >{{ panelMovimiento ? "Cancelar" : "Registrar ingreso o gasto" }}</button>

            <div v-if="panelMovimiento" class="mt-3">
              <div role="group" aria-label="Tipo de movimiento" class="in-segmentos">
                <button
                  v-for="t in [{ v: 'ingreso', n: 'Entra plata' }, { v: 'egreso', n: 'Sale plata' }]" :key="t.v"
                  type="button" :aria-pressed="movTipo === t.v ? 'true' : 'false'" @click="movTipo = t.v"
                >{{ t.n }}</button>
              </div>
              <label for="mov-caja" class="in-etiqueta mt-3">Caja</label>
              <select id="mov-caja" v-model="movCaja" class="aj-campo min-h-12 w-full">
                <option v-for="c in cajas" :key="c.id" :value="c.id">{{ c.nombre }}</option>
              </select>
              <label for="mov-monto" class="in-etiqueta mt-3">Monto</label>
              <CampoMonto id="mov-monto" v-model="movMonto" :invalido="!!errorMov && !(movMonto > 0)" @update:model-value="errorMov = null" />
              <label for="mov-desc" class="in-etiqueta mt-3">¿De qué se trata?</label>
              <input
                id="mov-desc" v-model="movDescripcion" type="text" maxlength="200"
                class="aj-campo min-h-12 w-full"
              />
              <p v-if="errorMov" role="alert" class="in-aviso in-aviso--mal mt-3">{{ errorMov }}</p>
              <button type="button" @click="guardarMovimiento" :disabled="guardandoMov" class="aj-boton mt-3 min-h-12 w-full">{{ guardandoMov ? "Guardando…" : movTipo === "ingreso" ? "Registrar ingreso" : "Registrar gasto" }}</button>
            </div>
          </section>

          <!-- Ventas cobradas sin turno: se ven, no se pierden -->
          <section v-if="fueraDeTurno.length" class="rounded-2xl bg-lienzo-alt px-5 py-4">
            <p class="font-bold">
              {{ fueraDeTurno.length === 1 ? "1 venta se cobró sin turno" : `${fueraDeTurno.length} ventas se cobraron sin turno` }}
            </p>
            <p class="mt-1 text-[15px] text-ajustes-texto-2">
              Quedaron registradas, pero no están a cargo de nadie. Abra el turno antes de que la persona empiece a cobrar.
            </p>
          </section>
        </aside>
      </div>
    </template>
  </MarcoInterno>
</template>

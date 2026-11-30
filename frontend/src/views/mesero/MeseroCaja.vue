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
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import AsistenteAbrirTurno from "../../components/caja/AsistenteAbrirTurno.vue";
import AsistenteCerrarTurno from "../../components/caja/AsistenteCerrarTurno.vue";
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
  } catch (e) {
    errorCarga.value = e.response?.status === 403
      ? "Su usuario no tiene permiso para manejar la caja."
      : "No se pudo cargar la caja. Revise la conexión y recargue la página.";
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

async function guardarMovimiento() {
  errorMov.value = null;
  avisoMov.value = null;
  try {
    await registrarMovimiento(movCaja.value, movTipo.value, Number(movMonto.value), movDescripcion.value);
    avisoMov.value = `${movTipo.value === "ingreso" ? "Ingreso" : "Gasto"} de ${formatearMoneda(Number(movMonto.value))} registrado.`;
    movMonto.value = null;
    movDescripcion.value = "";
    panelMovimiento.value = false;
    await cargar();
  } catch (e) {
    errorMov.value = e.response?.data?.detalle || "No se pudo registrar el movimiento.";
  }
}

watch(() => route.query.apartado, () => { avisoMov.value = null; });
onMounted(cargar);
</script>

<template>
  <MarcoInterno titulo="Caja" ancho="max-w-6xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <!-- Esqueleto de carga -->
    <div v-if="cargando" aria-busy="true" aria-label="Cargando la caja" class="flex flex-wrap gap-6">
      <div class="h-96 min-w-0 flex-[999_1_560px] animate-pulse rounded-3xl bg-white/70"></div>
      <div class="h-64 min-w-0 flex-[1_1_320px] animate-pulse rounded-3xl bg-white/70"></div>
    </div>

    <div v-else-if="errorCarga" role="alert" class="rounded-2xl bg-alerta/10 px-5 py-4">
      <p class="font-semibold text-alerta">{{ errorCarga }}</p>
      <button type="button" @click="cargando = true; cargar()" class="mt-3 min-h-11 cursor-pointer rounded-xl bg-marca px-4 font-bold text-white">Intentar de nuevo</button>
    </div>

    <template v-else>
      <!-- Turnos que alguien dejó abiertos de días anteriores: se avisa, no se bloquea -->
      <div v-if="turnosViejos.length" class="mb-5 rounded-2xl border border-amber-300 bg-amber-50 p-4">
        <p class="font-bold text-amber-900">
          {{ turnosViejos.length === 1 ? "Hay un turno" : `Hay ${turnosViejos.length} turnos` }} sin cerrar de días anteriores
        </p>
        <p class="mt-1 text-[14px] text-amber-900/80">Mientras siga abierto, esa persona no puede abrir el suyo de hoy.</p>
        <ul class="mt-3 space-y-1.5">
          <li v-for="t in turnosViejos" :key="t.id" class="flex flex-wrap items-center justify-between gap-2 text-[14px] text-amber-900">
            <span>Turno de <strong>{{ t.responsable }}</strong> · {{ horaDe(t.abierto_en).toLowerCase() }}</span>
            <button
              type="button" @click="pedirCierre(t)"
              class="min-h-11 cursor-pointer rounded-full border border-amber-400 px-4 text-[13px] font-bold text-amber-900 hover:bg-amber-100"
            >Cerrarlo</button>
          </li>
        </ul>
      </div>

      <div class="flex flex-wrap items-start gap-6">
        <!-- Asistentes -->
        <div class="min-w-0 flex-[999_1_560px] rounded-3xl bg-white p-5 shadow-sm sm:p-6">
          <div role="group" aria-label="¿Qué va a hacer?" class="mb-5 grid grid-cols-2 gap-1.5 rounded-2xl bg-lienzo-alt/70 p-1.5">
            <button
              v-for="a in [{ id: 'abrir', n: 'Abrir turno' }, { id: 'cerrar', n: 'Cerrar turno' }]" :key="a.id"
              type="button" :aria-pressed="apartado === a.id ? 'true' : 'false'" @click="irApartado(a.id)"
              class="min-h-12 cursor-pointer rounded-xl text-[15px] font-bold transition-colors"
              :class="apartado === a.id ? 'bg-white text-marca shadow-sm' : 'text-tinta/65 hover:text-tinta'"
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
          <section aria-labelledby="t-abiertos" class="rounded-3xl bg-white p-5 shadow-sm">
            <h2 id="t-abiertos" class="font-display text-[22px] leading-none">Turnos abiertos</h2>
            <p class="mt-1.5 mb-3.5 text-[14px] text-tinta/65">
              {{ abiertos.length === 0 ? "Nadie tiene turno abierto ahora."
                : abiertos.length === 1 ? "1 persona está cobrando ahora." : `${abiertos.length} personas están cobrando ahora.` }}
            </p>
            <ul v-if="abiertos.length" class="flex flex-col gap-2.5">
              <li v-for="t in abiertos" :key="t.id" class="rounded-2xl border border-tinta/12 px-4 py-3">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="truncate text-[17px] font-bold">{{ t.responsable_nombre || t.responsable }}</span>
                  <span v-if="t.responsable_id === yoId" class="shrink-0 rounded-full bg-marca-suave px-2.5 py-0.5 text-[12px] font-bold text-marca">Su turno</span>
                </div>
                <p class="text-[14px] text-tinta/65">{{ horaDe(t.abierto_en) }}</p>
                <button
                  type="button" @click="pedirCierre(t)"
                  class="mt-2.5 min-h-11 cursor-pointer rounded-xl border border-marca/30 px-4 text-[14px] font-semibold text-marca hover:border-marca"
                >Cerrar turno</button>
              </li>
            </ul>
          </section>

          <!-- Ingresos y gastos: solo con turno propio abierto -->
          <section v-if="turno" aria-labelledby="t-mov" class="rounded-3xl bg-white p-5 shadow-sm">
            <h2 id="t-mov" class="font-display text-[20px] leading-none">Ingresos y gastos</h2>
            <p class="mt-1.5 text-[14px] text-tinta/65">Plata que entra o sale de una caja durante su turno.</p>
            <p v-if="avisoMov" role="status" class="mt-3 rounded-xl bg-emerald-50 px-3.5 py-2.5 font-semibold text-emerald-800">{{ avisoMov }}</p>
            <button
              type="button" :aria-expanded="panelMovimiento ? 'true' : 'false'" @click="panelMovimiento = !panelMovimiento"
              class="mt-3 min-h-12 w-full cursor-pointer rounded-2xl border-2 border-marca font-bold text-marca"
            >{{ panelMovimiento ? "Cancelar" : "Registrar ingreso o gasto" }}</button>

            <div v-if="panelMovimiento" class="mt-3">
              <div role="group" aria-label="Tipo de movimiento" class="grid grid-cols-2 gap-2">
                <button
                  v-for="t in [{ v: 'ingreso', n: 'Entra plata' }, { v: 'egreso', n: 'Sale plata' }]" :key="t.v"
                  type="button" :aria-pressed="movTipo === t.v ? 'true' : 'false'" @click="movTipo = t.v"
                  class="min-h-12 cursor-pointer rounded-xl border-2 font-semibold"
                  :class="movTipo === t.v ? 'border-marca bg-marca text-white' : 'border-marca/20 text-marca'"
                >{{ t.n }}</button>
              </div>
              <label for="mov-caja" class="mt-3 mb-1.5 block text-[14px] font-semibold">Caja</label>
              <select id="mov-caja" v-model="movCaja" class="min-h-12 w-full cursor-pointer rounded-xl border border-marca/25 bg-white px-3">
                <option v-for="c in cajas" :key="c.id" :value="c.id">{{ c.nombre }}</option>
              </select>
              <label for="mov-monto" class="mt-3 mb-1.5 block text-[14px] font-semibold">Monto</label>
              <input
                id="mov-monto" v-model="movMonto" type="number" min="1" inputmode="numeric"
                class="min-h-12 w-full rounded-xl border border-marca/25 bg-white px-3.5 outline-none focus:border-marca"
              />
              <label for="mov-desc" class="mt-3 mb-1.5 block text-[14px] font-semibold">¿De qué se trata?</label>
              <input
                id="mov-desc" v-model="movDescripcion" type="text" maxlength="200"
                class="min-h-12 w-full rounded-xl border border-marca/25 bg-white px-3.5 outline-none focus:border-marca"
              />
              <p v-if="errorMov" role="alert" class="mt-3 rounded-xl bg-alerta/10 px-3.5 py-2.5 font-semibold text-alerta">{{ errorMov }}</p>
              <button type="button" @click="guardarMovimiento" class="mt-3 min-h-12 w-full cursor-pointer rounded-xl bg-marca font-bold text-white">Registrar</button>
            </div>
          </section>

          <!-- Ventas cobradas sin turno: se ven, no se pierden -->
          <section v-if="fueraDeTurno.length" class="rounded-2xl bg-lienzo-alt px-5 py-4">
            <p class="font-bold">
              {{ fueraDeTurno.length === 1 ? "1 venta se cobró sin turno" : `${fueraDeTurno.length} ventas se cobraron sin turno` }}
            </p>
            <p class="mt-1 text-[14px] text-tinta/75">
              Quedaron registradas, pero no están a cargo de nadie. Abra el turno antes de que la persona empiece a cobrar.
            </p>
          </section>
        </aside>
      </div>
    </template>
  </MarcoInterno>
</template>

<script setup>
/**
 * Abrir turno en tres pasos (rediseño 2026-11-30, SPEC-014 y SPEC-020):
 * persona → efectivo → revisar.
 *
 * - Nadie viene elegido de entrada: abrirle el turno a quien no era es el
 *   error más fácil de cometer y el más caro de notar (SPEC-014: "nunca se
 *   asume").
 * - Solo se pregunta por EFECTIVO, y solo lo que se AGREGA al cajón. La base
 *   que quedó del cierre anterior ya está en el libro (SPEC-020); escribirla
 *   otra vez la sumaría dos veces. Nequi, Daviplata y el datáfono no se
 *   cuentan ni se reinician: no llevan fondo.
 */
import { computed, nextTick, ref } from "vue";
import { abrirTurno } from "../../api/caja";
import { formatearMoneda } from "../../lib/tema";
import CampoMonto from "./CampoMonto.vue";
import PasosAsistente from "./PasosAsistente.vue";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();

const props = defineProps({
  usuarios: { type: Array, required: true },     // [{id, nombre, rol, con_turno, es_yo}]
  cajon: { type: Object, default: null },        // {saldo, ultima_base}
  cajaEfectivo: { type: Object, default: null }, // la caja que se cuenta a mano
});
const emit = defineEmits(["abierto"]);

const PASOS = ["Persona", "Efectivo", "Revisar"];
const paso = ref(1);
const busqueda = ref("");
const personaId = ref(null);
const agrega = ref(null);   // null = sin responder, false = no, true = sí
const monto = ref(null);
const verNota = ref(false);
const nota = ref("");
const error = ref("");
const abriendo = ref(false);
const exito = ref(null);
const titulo = ref(null);

const persona = computed(() => props.usuarios.find((u) => u.id === personaId.value) ?? null);
const nombreCorto = computed(() => persona.value?.nombre.split(" ")[0] ?? "");
const saldoCajon = computed(() => props.cajon?.saldo ?? 0);
const montoAgregado = computed(() => (agrega.value ? monto.value || 0 : 0));
const cajonQueda = computed(() => saldoCajon.value + montoAgregado.value);

// Quien ya tiene turno va al final y deshabilitado: el servidor lo rechazaría.
const personas = computed(() => {
  const q = busqueda.value.trim().toLowerCase();
  return props.usuarios
    .filter((u) => !q || u.nombre.toLowerCase().includes(q) || u.username?.toLowerCase().includes(q))
    .sort((a, b) => Number(a.con_turno) - Number(b.con_turno));
});

const origenCajon = computed(() => {
  const b = props.cajon?.ultima_base;
  if (saldoCajon.value <= 0) return "Al cerrar la última vez se sacó todo el efectivo.";
  if (!b) return "Es lo que dice el libro de caja.";
  const fecha = new Date(b.cerrado_en).toLocaleDateString("es-CO", { weekday: "long", day: "numeric", month: "long" });
  return `Incluye la base de ${formatearMoneda(b.monto)} que dejó ${b.por} al cerrar el ${fecha}.`;
});

const resumenEfectivo = computed(() =>
  agrega.value
    ? `Agrega ${formatearMoneda(montoAgregado.value)} · el cajón queda en ${formatearMoneda(cajonQueda.value)}`
    : `Arranca con lo que hay: ${formatearMoneda(saldoCajon.value)}`
);

function rolVisible(u) {
  const rol = u.rol === "cajero" ? "Cajero" : "Mesero";
  return u.es_yo ? `${rol} · usted` : rol;
}

async function irA(n) {
  paso.value = n;
  error.value = "";
  await nextTick();
  titulo.value?.focus();
}

function elegir(u) {
  if (u.con_turno) return;
  personaId.value = u.id;
  irA(2);
}

function validar() {
  if (paso.value === 1 && !persona.value) return "Elija a la persona a la que le abre el turno.";
  if (paso.value === 2 && agrega.value === null) return "Responda si mete más efectivo al cajón.";
  if (paso.value === 2 && agrega.value && !(monto.value > 0))
    return "Escriba cuánto efectivo agrega, o elija «No».";
  return "";
}

async function continuar() {
  error.value = validar();
  if (error.value) return;
  if (paso.value < 3) return irA(paso.value + 1);

  abriendo.value = true;
  try {
    const fondos = montoAgregado.value > 0 && props.cajaEfectivo
      ? { [props.cajaEfectivo.id]: montoAgregado.value }
      : {};
    const turno = await abrirTurno(persona.value.id, fondos, nota.value.trim());
    const hora = new Date(turno.abierto_en).toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit" });
    exito.value = {
      titulo: `Turno de ${nombreCorto.value} abierto`,
      detalle: `Desde las ${hora}, lo que ${nombreCorto.value} cobre queda a su cargo. En el cajón hay ${formatearMoneda(cajonQueda.value)}.`,
    };
    emit("abierto", turno);
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo abrir el turno. Revise la conexión e intente de nuevo.";
  } finally {
    abriendo.value = false;
  }
}

function reiniciar() {
  exito.value = null;
  paso.value = 1; busqueda.value = ""; personaId.value = null;
  agrega.value = null; monto.value = null; verNota.value = false; nota.value = ""; error.value = "";
}
</script>

<template>
  <section aria-labelledby="t-abrir">
    <h2 id="t-abrir" class="font-display text-[26px] leading-none text-tinta">Abrir turno</h2>

    <!-- Sin nadie a quién abrirle: una sola salida -->
    <div v-if="!usuarios.length" class="mt-5 rounded-2xl border-2 border-dashed border-marca/25 px-5 py-7 text-center">
      <p class="text-[18px] font-bold">Todavía no hay meseros ni cajeros</p>
      <p class="mt-1 text-tinta/65">Para abrir un turno, primero cree a la persona que va a trabajar.</p>
      <RouterLink
        v-if="auth.puede('admin.personal')"
        to="/admin/usuarios"
        class="mt-4 inline-flex min-h-12 items-center rounded-2xl bg-marca px-5 font-bold text-white"
      >Crear persona del equipo</RouterLink>
    </div>

    <div v-else-if="exito" role="status" class="mt-5 rounded-2xl border border-emerald-300 bg-emerald-50 p-6 text-emerald-900">
      <div class="flex items-start gap-3.5">
        <svg class="size-8 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10" /><path d="m8 12.5 2.6 2.6L16 9.5" /></svg>
        <div>
          <p class="text-[19px] font-extrabold">{{ exito.titulo }}</p>
          <p class="mt-1.5 text-emerald-800">{{ exito.detalle }}</p>
        </div>
      </div>
      <button
        type="button" @click="reiniciar"
        class="mt-5 min-h-12 cursor-pointer rounded-2xl bg-marca px-5 font-bold text-white"
      >Abrir otro turno</button>
    </div>

    <div v-else class="mt-5">
      <PasosAsistente :pasos="PASOS" :actual="paso" etiqueta="Pasos para abrir el turno" />

      <!-- Paso 1: la persona -->
      <fieldset v-if="paso === 1" class="min-w-0">
        <legend ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">¿A quién le abre el turno?</legend>
        <p class="mt-1 mb-4 text-tinta/65">El dinero que esta persona cobre queda a su cargo hasta que cierre.</p>
        <label v-if="usuarios.length > 5" for="buscar-persona" class="mb-1.5 block text-[14px] font-semibold">Buscar persona</label>
        <input
          v-if="usuarios.length > 5"
          id="buscar-persona" v-model="busqueda" type="search" autocomplete="off" placeholder="Escriba un nombre"
          class="mb-3.5 min-h-12 w-full rounded-2xl border border-marca/30 bg-white px-3.5 outline-none focus:border-marca"
        />
        <div class="flex flex-col gap-2.5">
          <label
            v-for="u in personas" :key="u.id"
            class="flex min-h-16 items-center gap-3.5 rounded-2xl px-4 py-3"
            :class="u.con_turno ? 'cursor-not-allowed border border-dashed border-tinta/20 bg-lienzo/60 opacity-75'
              : personaId === u.id ? 'cursor-pointer border-2 border-marca bg-marca-suave/40'
              : 'cursor-pointer border border-tinta/15 bg-white hover:border-marca/50'"
          >
            <input
              type="radio" name="persona" :value="u.id" :checked="personaId === u.id" :disabled="u.con_turno"
              @change="elegir(u)" class="size-5.5 shrink-0 accent-[var(--color-marca)]"
            />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate text-[17px] font-bold">{{ u.nombre }}</span>
              <span class="text-[14px] text-tinta/65">{{ rolVisible(u) }}</span>
            </span>
            <span v-if="u.con_turno" class="shrink-0 rounded-full bg-amber-100 px-2.5 py-1 text-[12px] font-bold text-amber-900">
              Ya tiene turno
            </span>
          </label>
          <p v-if="!personas.length" class="text-tinta/65">Nadie se llama así. Revise cómo lo escribió.</p>
        </div>
      </fieldset>

      <!-- Paso 2: el efectivo -->
      <fieldset v-else-if="paso === 2" class="min-w-0">
        <legend ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">Efectivo para empezar</legend>
        <div class="mt-2 mb-4 rounded-2xl bg-lienzo-alt px-4.5 py-4">
          <p class="text-[14px] font-semibold text-tinta/75">En el cajón hay ahora</p>
          <p class="text-[30px] font-extrabold tabular-nums">{{ formatearMoneda(saldoCajon) }}</p>
          <p class="text-[14px] text-tinta/70">{{ origenCajon }}</p>
        </div>
        <p class="mb-3 font-semibold">
          {{ saldoCajon > 0 ? `¿Va a meter más efectivo al cajón para ${nombreCorto}?` : "El cajón está vacío. ¿Le pone efectivo para dar vueltos?" }}
        </p>
        <div class="flex flex-col gap-2.5">
          <label
            class="flex min-h-16 cursor-pointer items-center gap-3.5 rounded-2xl px-4 py-3"
            :class="agrega === false ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white'"
          >
            <input type="radio" name="agrega" :checked="agrega === false" @change="agrega = false; error = ''" class="size-5.5 shrink-0 accent-[var(--color-marca)]" />
            <span>
              <span class="block font-bold">{{ saldoCajon > 0 ? "No, arranca con lo que hay" : "No, arranca sin efectivo" }}</span>
              <span class="block text-[14px] text-tinta/65">No se anota ningún movimiento.</span>
            </span>
          </label>
          <label
            class="flex min-h-16 cursor-pointer items-center gap-3.5 rounded-2xl px-4 py-3"
            :class="agrega === true ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white'"
          >
            <input type="radio" name="agrega" :checked="agrega === true" @change="agrega = true; error = ''" class="size-5.5 shrink-0 accent-[var(--color-marca)]" />
            <span>
              <span class="block font-bold">Sí, meto más efectivo al cajón</span>
              <span class="block text-[14px] text-tinta/65">Escriba solo lo que agrega, no lo que ya había.</span>
            </span>
          </label>
        </div>
        <div v-if="agrega" class="mt-4">
          <label for="monto-agrega" class="mb-1.5 block text-[14px] font-semibold">¿Cuánto agrega?</label>
          <CampoMonto
            id="monto-agrega" v-model="monto" describe="monto-agrega-ayuda"
            :invalido="!!error && !(monto > 0)" @update:model-value="error = ''"
          />
          <p id="monto-agrega-ayuda" class="mt-2 text-[14px] text-tinta/65">
            {{ monto > 0 ? `El cajón quedará en ${formatearMoneda(cajonQueda)}.` : "Por ejemplo: 20.000 si mete dos billetes de 10.000." }}
          </p>
        </div>
        <div class="mt-4">
          <button
            v-if="!verNota" type="button" @click="verNota = true"
            class="min-h-11 cursor-pointer px-1 font-semibold text-marca"
          >+ Agregar una nota (opcional)</button>
          <template v-else>
            <label for="nota-apertura" class="mb-1.5 block text-[14px] font-semibold">Nota (opcional)</label>
            <input
              id="nota-apertura" v-model="nota" type="text" maxlength="200" placeholder="Por ejemplo: cubre el turno de otra persona"
              class="min-h-12 w-full rounded-2xl border border-marca/30 bg-white px-3.5 outline-none focus:border-marca"
            />
          </template>
        </div>
      </fieldset>

      <!-- Paso 3: revisar -->
      <div v-else>
        <h3 ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">Revise antes de abrir</h3>
        <p class="mt-1 mb-4 text-tinta/65">Si algo no está bien, cámbielo aquí mismo.</p>
        <dl class="overflow-hidden rounded-2xl border border-tinta/12">
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 px-4.5 py-3">
            <dt class="w-36 font-semibold text-tinta/65">Turno para</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold">{{ persona?.nombre }} ({{ rolVisible(persona).replace(" · usted", "") }})</dd>
            <button type="button" @click="irA(1)" aria-label="Cambiar la persona" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
            <dt class="w-36 font-semibold text-tinta/65">Efectivo</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold">{{ resumenEfectivo }}</dd>
            <button type="button" @click="irA(2)" aria-label="Cambiar el efectivo" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
            <dt class="w-36 font-semibold text-tinta/65">Nota</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold break-words">{{ nota.trim() || "Sin nota" }}</dd>
            <button type="button" @click="verNota = true; irA(2)" aria-label="Cambiar la nota" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
        </dl>
      </div>

      <p v-if="error" role="alert" class="mt-4 rounded-xl bg-alerta/10 px-3.5 py-3 font-semibold text-alerta">{{ error }}</p>

      <div class="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-tinta/8 pt-4.5">
        <button
          v-if="paso > 1" type="button" @click="irA(paso - 1)"
          class="min-h-12 cursor-pointer rounded-2xl border border-marca/30 bg-white px-4.5 font-semibold text-marca"
        >← Atrás</button>
        <span v-else class="text-[14px] text-tinta/65">Al elegir a la persona pasa solo al siguiente paso.</span>
        <button
          type="button" @click="continuar" :disabled="abriendo"
          class="ml-auto min-h-13 cursor-pointer rounded-2xl bg-marca px-6 text-[17px] font-extrabold text-white transition-transform active:scale-[0.98] disabled:opacity-50"
        >{{ abriendo ? "Abriendo…" : paso === 3 ? `Abrir turno de ${nombreCorto}` : "Continuar" }}</button>
      </div>
    </div>
  </section>
</template>

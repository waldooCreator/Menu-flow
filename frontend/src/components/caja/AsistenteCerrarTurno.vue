<script setup>
/**
 * Cerrar turno en cuatro pasos (rediseño 2026-11-30, SPEC-014 y SPEC-020):
 * turno → cajón → contar → revisar.
 *
 * - El cajón del día solo se ofrece cerrar con el ÚLTIMO turno abierto:
 *   vaciarlo antes les descuadra el turno a los que siguen vendiendo.
 * - Lo que se cuenta depende de eso: sin cerrar el cajón, lo que entrega la
 *   persona (`esperado_efectivo`); cerrándolo, todo el cajón, base de ayer
 *   incluida (`esperado_en_cajon`). Es el mismo número contra el que el
 *   servidor registra la diferencia.
 * - Conteo a ciegas: lo que "debería haber" se muestra después de contar,
 *   para que nadie ajuste el número hasta que cuadre.
 * - El motivo solo se pide cuando hace falta (diferencia, o turno ajeno):
 *   pedirlo siempre entrena a escribir cualquier cosa para pasar.
 */
import { computed, nextTick, ref, watch } from "vue";
import { cerrarTurno } from "../../api/caja";
import { formatearMoneda } from "../../lib/tema";
import BotonImprimir from "../BotonImprimir.vue";
import CampoMonto from "./CampoMonto.vue";
import PasosAsistente from "./PasosAsistente.vue";

const props = defineProps({
  turnos: { type: Array, required: true },       // abiertos, con su cuadre
  yoId: { type: Number, default: null },
  cajasBanco: { type: Array, default: () => [] },
  turnoInicialId: { type: Number, default: null }, // desde "Cerrar turno" de la lista
});
const emit = defineEmits(["cerrado"]);

const PASOS = ["Turno", "Cajón", "Contar", "Revisar"];
const DENOMINACIONES = [
  ["Billetes de 100.000", 100000], ["Billetes de 50.000", 50000], ["Billetes de 20.000", 20000],
  ["Billetes de 10.000", 10000], ["Billetes de 5.000", 5000], ["Billetes de 2.000", 2000],
];

const paso = ref(1);
const turnoId = ref(null);
const cajon = ref(null);       // null | "no" | "si"
const contado = ref(null);
const base = ref(null);
const destino = ref(null);     // "guarda" | id de caja de banco
const motivo = ref("");
const verBilletes = ref(false);
const billetes = ref({});
const monedas = ref(null);
const error = ref("");
const cerrando = ref(false);
const exito = ref(null);
const titulo = ref(null);

const turno = computed(() => props.turnos.find((t) => t.id === turnoId.value) ?? null);
const nombreCorto = computed(() => (turno.value?.responsable_nombre ?? turno.value?.responsable ?? "").split(" ")[0]);
const esUltimo = computed(() => !!turno.value && props.turnos.length === 1);
const quedan = computed(() => props.turnos.length - 1);
const cierraCajon = computed(() => esUltimo.value && cajon.value === "si");
const ajeno = computed(() => !!turno.value && turno.value.responsable_id !== props.yoId);
const esperado = computed(() => {
  const c = turno.value?.cuadre;
  if (!c) return 0;
  return cierraCajon.value ? c.esperado_en_cajon : c.esperado_efectivo;
});
const diferencia = computed(() => (contado.value ?? 0) - esperado.value);
const sale = computed(() => Math.max(0, (contado.value ?? 0) - (base.value ?? 0)));
const pideMotivo = computed(() => diferencia.value !== 0 || ajeno.value);
const sumaBilletes = computed(() =>
  DENOMINACIONES.reduce((t, [, v]) => t + v * (Number(billetes.value[v]) || 0), 0) + (monedas.value || 0)
);
const destinoNombre = computed(() => {
  if (destino.value === "guarda") return "se guarda o se lo lleva el administrador";
  const c = props.cajasBanco.find((x) => x.id === destino.value);
  return c ? `se consigna en ${c.nombre}` : "";
});

const resultado = computed(() => {
  const d = diferencia.value;
  if (d === 0) return { etiqueta: "Resultado", texto: "Cuadró exacto", clase: "border-emerald-300 bg-emerald-50 text-emerald-900" };
  if (d < 0) return { etiqueta: "Hay un faltante", texto: `Faltan ${formatearMoneda(-d)}`, clase: "border-alerta/30 bg-alerta/8 text-alerta" };
  return { etiqueta: "Hay un sobrante", texto: `Sobran ${formatearMoneda(d)}`, clase: "border-amber-300 bg-amber-50 text-amber-900" };
});

function horaDe(iso) {
  const f = new Date(iso);
  const hoy = new Date().toDateString() === f.toDateString();
  return hoy
    ? `Abierto a las ${f.toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit" })}`
    : `Abierto desde el ${f.toLocaleDateString("es-CO", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`;
}

async function irA(n) {
  paso.value = n;
  error.value = "";
  await nextTick();
  titulo.value?.focus();
}

function limpiar() {
  cajon.value = null; contado.value = null; base.value = null; destino.value = null;
  motivo.value = ""; verBilletes.value = false; billetes.value = {}; monedas.value = null; error.value = "";
}

function elegir(t) {
  if (turnoId.value !== t.id) limpiar();
  turnoId.value = t.id;
  irA(2);
}

watch(() => props.turnoInicialId, (id) => {
  const t = props.turnos.find((x) => x.id === id);
  if (t) { exito.value = null; elegir(t); }
}, { immediate: true });

function usarSuma() {
  contado.value = sumaBilletes.value;
  verBilletes.value = false;
  error.value = "";
}

function validar() {
  if (paso.value === 1 && !turno.value) return "Elija el turno que va a cerrar.";
  if (paso.value === 2 && esUltimo.value && !cajon.value) return "Responda si también cierra el cajón del día.";
  if (paso.value === 3) {
    if (contado.value === null) return "Escriba cuánto efectivo contó. Si no hay nada, escriba 0.";
    if (cierraCajon.value) {
      if (base.value === null) return "Escriba cuánto deja de base. Si no deja nada, escriba 0.";
      if (base.value > contado.value) return `No puede dejar de base más de lo que contó (${formatearMoneda(contado.value)}).`;
      if (sale.value > 0 && !destino.value) return `Elija qué pasa con los ${formatearMoneda(sale.value)} que salen del cajón.`;
    }
  }
  if (paso.value === 4 && pideMotivo.value && motivo.value.trim().length < 4) {
    return diferencia.value === 0
      ? `Escriba por qué cierra usted el turno de ${nombreCorto.value}.`
      : "Escriba qué pasó con la diferencia.";
  }
  return "";
}

async function continuar() {
  error.value = validar();
  if (error.value) return;
  if (paso.value === 2 && !esUltimo.value) cajon.value = "no";
  if (paso.value < 4) return irA(paso.value + 1);

  cerrando.value = true;
  try {
    const nota = motivo.value.trim();
    await cerrarTurno(
      turno.value.id, contado.value, nota,
      cierraCajon.value
        ? { base: base.value, destino: destino.value === "guarda" ? null : destino.value, motivo: nota }
        : null,
    );
    exito.value = {
      turnoId: turno.value.id,
      titulo: `Turno de ${nombreCorto.value} cerrado · ${resultado.value.texto.toLowerCase()}`,
      lineas: cierraCajon.value
        ? [`En el cajón quedan ${formatearMoneda(base.value)} de base para mañana.`,
           sale.value > 0 ? `Salen ${formatearMoneda(sale.value)}: ${destinoNombre.value}.` : ""].filter(Boolean)
        : [`Lo que entregó ${nombreCorto.value} quedó en el cajón.`],
      faltante: diferencia.value < 0,
    };
    turnoId.value = null;
    limpiar();
    paso.value = 1;
    emit("cerrado");
  } catch (e) {
    error.value = e.response?.data?.detalle || "No se pudo cerrar el turno. Revise la conexión e intente de nuevo.";
  } finally {
    cerrando.value = false;
  }
}
</script>

<template>
  <section aria-labelledby="t-cerrar">
    <h2 id="t-cerrar" class="font-display text-[26px] leading-none text-tinta">Cerrar turno</h2>

    <div
      v-if="exito" role="status" class="mt-5 rounded-2xl border p-6"
      :class="exito.faltante ? 'border-alerta/30 bg-alerta/8 text-tinta' : 'border-emerald-300 bg-emerald-50 text-emerald-900'"
    >
      <p class="text-[20px] font-extrabold">{{ exito.titulo }}</p>
      <p v-for="l in exito.lineas" :key="l" class="mt-1.5">{{ l }}</p>
      <!-- El papel del cierre (SPEC-028): el turno ya quedó cerrado, salga o no. -->
      <BotonImprimir
        papel="cierre_turno" :id="exito.turnoId"
        class="mt-5 min-h-12 rounded-2xl border border-marca/30 bg-white px-5 font-bold text-marca"
      >Imprimir el cierre</BotonImprimir>
      <button
        v-if="turnos.length" type="button" @click="exito = null"
        class="mt-3 min-h-12 cursor-pointer rounded-2xl bg-marca px-5 font-bold text-white"
      >Cerrar otro turno</button>
    </div>

    <div v-else-if="!turnos.length" class="mt-5 rounded-2xl border-2 border-dashed border-marca/25 px-5 py-7 text-center">
      <p class="text-[18px] font-bold">No hay turnos abiertos</p>
      <p class="mt-1 text-tinta/65">Cuando alguien empiece a cobrar, ábrale el turno desde «Abrir turno».</p>
    </div>

    <div v-else class="mt-5">
      <PasosAsistente :pasos="PASOS" :actual="paso" etiqueta="Pasos para cerrar el turno" />

      <!-- Paso 1: el turno -->
      <fieldset v-if="paso === 1" class="min-w-0">
        <legend ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">¿Qué turno va a cerrar?</legend>
        <p class="mt-1 mb-4 text-tinta/65">Lo normal es que cada persona cierre el suyo al terminar.</p>
        <div class="flex flex-col gap-2.5">
          <label
            v-for="t in turnos" :key="t.id"
            class="flex min-h-16 cursor-pointer items-center gap-3.5 rounded-2xl px-4 py-3"
            :class="turnoId === t.id ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white hover:border-marca/50'"
          >
            <input type="radio" name="turno" :checked="turnoId === t.id" @change="elegir(t)" class="size-5.5 shrink-0 accent-[var(--color-marca)]" />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate text-[17px] font-bold">{{ t.responsable_nombre || t.responsable }}</span>
              <span class="text-[14px] text-tinta/65">{{ horaDe(t.abierto_en) }}</span>
            </span>
            <span v-if="t.responsable_id === yoId" class="shrink-0 rounded-full bg-marca-suave px-2.5 py-1 text-[12px] font-bold text-marca">Su turno</span>
          </label>
        </div>
      </fieldset>

      <!-- Paso 2: el cajón -->
      <fieldset v-else-if="paso === 2" class="min-w-0">
        <legend ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">¿Cierra también el cajón del día?</legend>
        <div v-if="!esUltimo" class="mt-2 rounded-2xl bg-marca-suave/50 px-4.5 py-4">
          <p class="font-bold">{{ quedan === 1 ? "Todavía queda 1 turno abierto" : `Todavía quedan ${quedan} turnos abiertos` }}</p>
          <p class="mt-1 text-tinta/75">El efectivo se queda en el cajón para ellos. El cajón se cierra con el último turno del día.</p>
        </div>
        <template v-else>
          <p class="mt-1 mb-3 text-tinta/65">
            Este es el último turno abierto. Cerrar el cajón es contar todo el efectivo, dejar la base para mañana y sacar el resto.
          </p>
          <div class="flex flex-col gap-2.5">
            <label
              class="flex min-h-16 cursor-pointer items-center gap-3.5 rounded-2xl px-4 py-3"
              :class="cajon === 'no' ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white'"
            >
              <input type="radio" name="cajon" :checked="cajon === 'no'" @change="cajon = 'no'; error = ''" class="size-5.5 shrink-0 accent-[var(--color-marca)]" />
              <span>
                <span class="block font-bold">No, solo cierro el turno</span>
                <span class="block text-[14px] text-tinta/65">Va a llegar otra persona y el efectivo se queda donde está.</span>
              </span>
            </label>
            <label
              class="flex min-h-16 cursor-pointer items-center gap-3.5 rounded-2xl px-4 py-3"
              :class="cajon === 'si' ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white'"
            >
              <input type="radio" name="cajon" :checked="cajon === 'si'" @change="cajon = 'si'; error = ''" class="size-5.5 shrink-0 accent-[var(--color-marca)]" />
              <span>
                <span class="block font-bold">Sí, terminamos por hoy</span>
                <span class="block text-[14px] text-tinta/65">Cuenta todo el cajón y decide cuánto queda de base.</span>
              </span>
            </label>
          </div>
        </template>
      </fieldset>

      <!-- Paso 3: contar -->
      <div v-else-if="paso === 3">
        <h3 ref="titulo" tabindex="-1" class="text-[21px] font-extrabold outline-none">
          {{ cierraCajon ? "Cuente todo el efectivo del cajón" : `¿Cuánto efectivo entrega ${nombreCorto}?` }}
        </h3>
        <p class="mt-1 mb-4 text-tinta/65">
          {{ cierraCajon
            ? "Billetes y monedas, incluida la base que quedó del cierre anterior."
            : `Cuente lo que ${nombreCorto} cobró en efectivo y lo que le dieron al abrir. Nequi, Daviplata y datáfono no se cuentan: llegan directo al banco.` }}
        </p>
        <label for="contado" class="mb-1.5 block text-[14px] font-semibold">Efectivo contado</label>
        <CampoMonto id="contado" v-model="contado" :invalido="!!error && contado === null" @update:model-value="error = ''" />

        <div class="mt-3">
          <button
            type="button" :aria-expanded="verBilletes ? 'true' : 'false'" @click="verBilletes = !verBilletes"
            class="min-h-11 cursor-pointer px-1 font-semibold text-marca"
          >{{ verBilletes ? "− Ocultar el conteo por billetes" : "+ Contar por billetes (opcional)" }}</button>
          <div v-if="verBilletes" class="mt-2 rounded-2xl border border-tinta/8 bg-lienzo/60 p-4">
            <div class="grid grid-cols-[repeat(auto-fill,minmax(160px,1fr))] gap-2.5">
              <label
                v-for="[nombre, valor] in DENOMINACIONES" :key="valor"
                class="flex items-center justify-between gap-2 rounded-xl border border-tinta/10 bg-white px-3 py-2"
              >
                <span class="text-[14px] font-semibold">{{ nombre }}</span>
                <input
                  v-model="billetes[valor]" type="text" inputmode="numeric" placeholder="0"
                  :aria-label="`Cantidad de ${nombre.toLowerCase()}`"
                  @input="billetes[valor] = $event.target.value.replace(/\D/g, '').slice(0, 5)"
                  class="w-16 rounded-lg border border-marca/30 px-2 text-right font-semibold tabular-nums outline-none focus:border-marca"
                />
              </label>
            </div>
            <label for="monedas" class="mt-3 mb-1.5 block text-[14px] font-semibold">Monedas (el total)</label>
            <CampoMonto id="monedas" v-model="monedas" />
            <div class="mt-3 flex flex-wrap items-center justify-between gap-2.5">
              <span class="font-bold tabular-nums">Suma: {{ formatearMoneda(sumaBilletes) }}</span>
              <button type="button" @click="usarSuma" class="min-h-11 cursor-pointer rounded-xl bg-marca px-4 font-bold text-white">Usar esta suma</button>
            </div>
          </div>
        </div>

        <div v-if="cierraCajon" class="mt-5 border-t border-tinta/8 pt-4.5">
          <label for="base" class="block font-semibold">¿Cuánto deja de base para mañana?</label>
          <p id="base-ayuda" class="mt-0.5 mb-2 text-[14px] text-tinta/65">Es el efectivo que se queda en el cajón para dar vueltos.</p>
          <CampoMonto
            id="base" v-model="base" describe="base-ayuda"
            :invalido="!!error && (base === null || base > (contado ?? 0))" @update:model-value="error = ''"
          />
          <fieldset v-if="base !== null && sale > 0" class="mt-4 min-w-0">
            <legend class="mb-2 font-semibold">¿Qué pasa con los {{ formatearMoneda(sale) }} que salen del cajón?</legend>
            <div class="flex flex-col gap-2">
              <label
                v-for="d in [{ id: 'guarda', nombre: 'Se guarda o se lo lleva el administrador' }, ...cajasBanco.map((c) => ({ id: c.id, nombre: `Se consigna en ${c.nombre}` }))]"
                :key="d.id"
                class="flex min-h-13 cursor-pointer items-center gap-3 rounded-2xl px-4 py-2.5"
                :class="destino === d.id ? 'border-2 border-marca bg-marca-suave/40' : 'border border-tinta/15 bg-white'"
              >
                <input type="radio" name="destino" :checked="destino === d.id" @change="destino = d.id; error = ''" class="size-5 shrink-0 accent-[var(--color-marca)]" />
                <span class="font-semibold">{{ d.nombre }}</span>
              </label>
            </div>
          </fieldset>
        </div>
      </div>

      <!-- Paso 4: resultado y revisión -->
      <div v-else>
        <div ref="titulo" tabindex="-1" class="rounded-2xl border px-5 py-4.5 outline-none" :class="resultado.clase">
          <p class="text-[14px] font-bold">{{ resultado.etiqueta }}</p>
          <p class="text-[30px] font-extrabold tabular-nums">{{ resultado.texto }}</p>
          <div class="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-[15px] text-tinta">
            <span>Debería haber: <strong class="tabular-nums">{{ formatearMoneda(esperado) }}</strong></span>
            <span>Contó: <strong class="tabular-nums">{{ formatearMoneda(contado) }}</strong></span>
          </div>
        </div>

        <div v-if="pideMotivo" class="mt-4">
          <label for="motivo" class="block font-semibold">
            {{ diferencia !== 0 ? "¿Qué pasó con la diferencia?" : `¿Por qué cierra usted el turno de ${nombreCorto}?` }}
          </label>
          <p id="motivo-ayuda" class="mt-0.5 mb-2 text-[14px] text-tinta/65">
            {{ diferencia !== 0
              ? "Queda anotado en el turno. No se corrige el número: se explica."
              : `Queda anotado que usted lo cerró y no ${nombreCorto}.` }}
          </p>
          <textarea
            id="motivo" v-model="motivo" rows="2" maxlength="200" aria-describedby="motivo-ayuda"
            :aria-invalid="!!error ? 'true' : undefined" @input="error = ''"
            class="w-full resize-y rounded-2xl border-2 bg-white px-3.5 py-3 outline-none focus:border-marca"
            :class="error ? 'border-alerta' : 'border-marca/25'"
          ></textarea>
        </div>

        <h3 class="mt-5 mb-2 text-[18px] font-extrabold">Revise antes de cerrar</h3>
        <dl class="overflow-hidden rounded-2xl border border-tinta/12">
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 px-4.5 py-3">
            <dt class="w-40 font-semibold text-tinta/65">Turno</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold">{{ turno?.responsable_nombre || turno?.responsable }}</dd>
            <button type="button" @click="irA(1)" aria-label="Cambiar el turno" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
            <dt class="w-40 font-semibold text-tinta/65">Cajón del día</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold">{{ cierraCajon ? "Se cierra hoy" : "Sigue abierto" }}</dd>
            <button type="button" @click="irA(2)" aria-label="Cambiar si se cierra el cajón" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
            <dt class="w-40 font-semibold text-tinta/65">Efectivo contado</dt>
            <dd class="min-w-0 flex-1 basis-48 font-bold tabular-nums">{{ formatearMoneda(contado) }}</dd>
            <button type="button" @click="irA(3)" aria-label="Cambiar el efectivo contado" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
          </div>
          <template v-if="cierraCajon">
            <div class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
              <dt class="w-40 font-semibold text-tinta/65">Base para mañana</dt>
              <dd class="min-w-0 flex-1 basis-48 font-bold tabular-nums">{{ formatearMoneda(base) }}</dd>
              <button type="button" @click="irA(3)" aria-label="Cambiar la base" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
            </div>
            <div v-if="sale > 0" class="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-tinta/8 px-4.5 py-3">
              <dt class="w-40 font-semibold text-tinta/65">Sale del cajón</dt>
              <dd class="min-w-0 flex-1 basis-48 font-bold">{{ formatearMoneda(sale) }} · {{ destinoNombre }}</dd>
              <button type="button" @click="irA(3)" aria-label="Cambiar a dónde va el efectivo" class="min-h-11 cursor-pointer px-2 font-semibold text-marca underline">Cambiar</button>
            </div>
          </template>
        </dl>
      </div>

      <p v-if="error" role="alert" class="mt-4 rounded-xl bg-alerta/10 px-3.5 py-3 font-semibold text-alerta">{{ error }}</p>

      <div class="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-tinta/8 pt-4.5">
        <button
          v-if="paso > 1" type="button" @click="irA(paso - 1)"
          class="min-h-12 cursor-pointer rounded-2xl border border-marca/30 bg-white px-4.5 font-semibold text-marca"
        >← Atrás</button>
        <button
          type="button" @click="continuar" :disabled="cerrando"
          class="ml-auto min-h-13 cursor-pointer rounded-2xl bg-marca px-6 text-[17px] font-extrabold text-white transition-transform active:scale-[0.98] disabled:opacity-50"
        >{{ cerrando ? "Cerrando…" : paso === 3 ? "Ver si cuadra" : paso === 4 ? `Cerrar turno de ${nombreCorto}` : "Continuar" }}</button>
      </div>
    </div>
  </section>
</template>

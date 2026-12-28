<script setup>
/**
 * Barra inferior del cliente (SPEC-027 §3 y §4, SPEC-028 B y C): dónde está
 * y, si está en una mesa, cómo llamar al mesero.
 *
 * - Entró por el QR de una mesa: «Mesa 7», debajo «Primer piso», y el botón
 *   «Llamar al mesero», que abre una hoja con «Llamar al mesero» y «Pedir la cuenta».
 *   Después del toque la barra dice en qué va: «Avisamos a su mesero» (o «al
 *   personal», si no hay mesero con turno) y, cuando responde, «Su mesero va
 *   en camino». Al atenderla vuelve a ofrecer llamar.
 * - Con el pedido directo encendido (SPEC-028 §C) dice además si la mesa ya
 *   puede pedir sola o si hay que llamar al mesero para eso.
 * - Sin pase de una mesa (SPEC-029): dice que escanee el QR y abre la hoja que
 *   lo explica y ofrece domicilio.
 * - Entró por el enlace general: «Domicilio», sin botón — no hay mesero a
 *   quien llamar.
 *
 * Fija, translúcida y siempre visible: el menú pasa por debajo. La página
 * reserva su alto abajo para que no tape nada. Por estar siempre, es quien
 * enciende y apaga la consulta del estado de la mesa (`stores/mesaViva`).
 */
import { computed, onMounted, onUnmounted, useTemplateRef, watch } from "vue";
import { useCarritoStore } from "../stores/carrito";
import { useMesaVivaStore } from "../stores/mesaViva";
import { useHojaEnDireccion } from "../lib/hojaEnDireccion";
import HojaInferior from "./HojaInferior.vue";

defineEmits(["sinPase"]); // «¿Cómo pido?»: la hoja que manda a escanear (SPEC-029)

const carrito = useCarritoStore();
const vivo = useMesaVivaStore();

const esMesa = computed(() => !!carrito.mesaCodigo);
const lugar = computed(() =>
  [carrito.mesaNombre, carrito.mesaZona].filter(Boolean).join(" · "),
);

const { abierta: hojaAbierta, abrir, cerrar: cerrarHoja } = useHojaEnDireccion("mesero");
const fase = computed(() => vivo.fase);

/** Debajo del nombre de la mesa: lo que está pasando ahora; si no, la zona.
 *  En un renglón con el nombre, en un teléfono angosto se cortaba. */
const subtitulo = computed(() => {
  if (fase.value !== "nada") return vivo.textoFase;
  if (!vivo.directo.activo) return carrito.mesaZona ?? "";
  return vivo.directo.habilitado ? "Ya puede pedir desde aquí" : "Llámelo para pedir";
});

const textoMotivo = computed(() => {
  const cuenta = vivo.llamado?.motivo === "cuenta";
  if (fase.value === "en_camino") return cuenta ? "Le lleva la cuenta a su mesa." : "Ya sabe que lo necesita.";
  return cuenta ? "Le traen la cuenta en un momento." : "Alguien viene a su mesa en un momento.";
});

const paraQueLlamar = computed(() =>
  vivo.directo.activo && !vivo.directo.habilitado
    ? "Para que le habilite el pedido o lo que necesite"
    : "Para pedir algo más o lo que necesite",
);

watch(() => carrito.mesaCodigo, () => vivo.cambiarDeMesa());

// El mesero ya atendió: la hoja que decía «va en camino» no tiene más que decir.
watch(fase, (ahora) => {
  if (ahora === "nada") cerrarHoja();
});

/* --- Hoja -------------------------------------------------------------------------- */

function abrirHoja() {
  vivo.errorLlamado = "";
  abrir();
}

/* --- Cuánto mide ---------------------------------------------------------------------
   «Ver pedido» y los avisos flotan justo encima. Su alto cambia: el área segura
   del iPhone, dos renglones, o la letra del teléfono al doble. */
const barra = useTemplateRef("barra");
const medidor = new ResizeObserver(() => {
  document.documentElement.style.setProperty("--alto-barra", `${barra.value.offsetHeight}px`);
});

onMounted(() => {
  vivo.encender();
  medidor.observe(barra.value);
});
onUnmounted(() => {
  vivo.apagar();
  medidor.disconnect();
  document.documentElement.style.removeProperty("--alto-barra");
});
</script>

<template>
  <!-- ===== La barra ===== -->
  <div
    ref="barra"
    class="vidrio fixed inset-x-0 bottom-0 z-40 border-t border-tinta/10 shadow-[0_-6px_24px_rgba(0,0,0,.08)]"
    :aria-label="esMesa || vivo.sinPase ? 'Su mesa' : 'Pedido a domicilio'"
    role="region"
  >
    <div class="mx-auto flex min-h-16 max-w-[1360px] flex-wrap items-center gap-x-3 gap-y-2 px-4 pt-2 pb-[calc(0.5rem+env(safe-area-inset-bottom))] sm:px-6">
      <span class="hidden min-[340px]:grid size-10 flex-none place-items-center rounded-full bg-marca text-lienzo" aria-hidden="true">
        <!-- Mesa -->
        <svg v-if="esMesa || vivo.sinPase" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 9h18M5 9v10M19 9v10M8 9V6h8v3" />
        </svg>
        <!-- Moto: domicilio -->
        <svg v-else width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="5.5" cy="17" r="2.5" /><circle cx="18.5" cy="17" r="2.5" />
          <path d="M8 17h7l3-6h-4l-2-4H9M15 11l-3 6M18 11l-1-4h-2" />
        </svg>
      </span>

      <!-- Con la letra al doble no caben los dos: el botón pasa al renglón de abajo,
           entero, en vez de dejar sin nombre a la mesa. -->
      <p class="min-w-0 grow-[999] basis-21 leading-tight text-marca">
        <template v-if="esMesa">
          <strong class="line-clamp-2 text-[1rem] leading-tight font-semibold break-words text-tinta">{{ carrito.mesaNombre }}</strong>
          <!-- Dos renglones si hace falta: en 360 px el botón deja poco ancho,
               y «Llame al mesero para…» cortado no dice nada. -->
          <span v-if="subtitulo" role="status" class="line-clamp-2 text-[0.8125rem] leading-tight text-(--texto-2)">{{ subtitulo }}</span>
        </template>
        <template v-else-if="vivo.sinPase">
          <strong class="block text-[1rem] leading-tight font-semibold text-tinta">Solo está viendo la carta</strong>
          <span class="block text-[0.8125rem] leading-tight text-(--texto-2)">Escanee el QR de su mesa para pedir</span>
        </template>
        <template v-else>
          <strong class="block text-[1rem] font-semibold text-tinta">Domicilio</strong>
          <span class="block text-[0.8125rem] text-(--texto-2)">Se lo llevamos a su puerta</span>
        </template>
      </p>

      <button
        v-if="esMesa"
        @click="abrirHoja"
        aria-haspopup="dialog"
        class="pulsa inline-flex min-h-11 grow cursor-pointer items-center justify-center gap-2 rounded-full px-4 text-[0.9375rem] font-semibold"
        :class="fase === 'nada' ? 'bg-marca text-lienzo' : 'bg-lienzo text-marca ring-1 ring-marca/25'"
      >
        <template v-if="fase === 'pendiente'">
          <span class="punto-vivo size-2.5 rounded-full bg-acento ring-1 ring-marca/40" aria-hidden="true"></span>
          Avisado
        </template>
        <template v-else-if="fase === 'en_camino'">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5L20 7" /></svg>
          En camino
        </template>
        <template v-else>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
          Llamar al mesero
        </template>
      </button>
      <button
        v-else-if="vivo.sinPase"
        type="button" @click="$emit('sinPase')" aria-haspopup="dialog"
        class="pulsa inline-flex min-h-11 grow cursor-pointer items-center justify-center rounded-full bg-marca px-4 text-[0.9375rem] font-semibold text-lienzo"
      >Cómo pedir</button>
    </div>
  </div>

  <!-- ===== Hoja: llamar o pedir la cuenta ===== -->
  <Transition name="panel">
    <HojaInferior v-if="hojaAbierta && esMesa" titulo-id="hoja-mesero-titulo" ancho="460px" :paso="fase" @cerrar="cerrarHoja">
      <div class="px-5 pt-3 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:px-7 sm:pt-6">
      <!-- Ya avisado: en qué va -->
      <div v-if="fase !== 'nada'" class="py-2 text-center">
        <div role="status">
          <span
            class="mx-auto mb-4 grid size-16 place-items-center rounded-full"
            :class="fase === 'en_camino' ? 'bg-marca text-lienzo' : 'bg-acento text-(--sobre-acento)'"
            aria-hidden="true"
          >
            <svg v-if="fase === 'en_camino'" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
            <svg v-else class="campana" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
          </span>
          <h2 id="hoja-mesero-titulo" class="font-display text-[1.875rem] leading-tight font-light">{{ vivo.textoFase }}</h2>
          <p class="mx-auto mt-2 max-w-80 text-[1rem] leading-snug text-(--texto-2)">{{ textoMotivo }}</p>
        </div>
        <button
          @click="cerrarHoja"
          class="pulsa mt-6 min-h-13 w-full cursor-pointer rounded-full bg-marca text-[1rem] font-semibold text-lienzo"
        >Entendido</button>

        <!-- El mesero puede olvidar marcar «Ya los atendí»: la mesa no puede
             quedarse sin cómo volver a llamar ni pedir la cuenta. -->
        <div v-if="fase === 'en_camino'" class="mt-3 grid grid-cols-2 gap-2">
          <button
            @click="vivo.llamar('atencion')" :disabled="!!vivo.llamando"
            class="pulsa min-h-12 cursor-pointer rounded-full px-2 text-[0.9375rem] font-semibold text-marca ring-1 ring-marca/60 disabled:opacity-60"
          >{{ vivo.llamando === "atencion" ? "Avisando…" : "Volver a llamar" }}</button>
          <button
            @click="vivo.llamar('cuenta')" :disabled="!!vivo.llamando"
            class="pulsa min-h-12 cursor-pointer rounded-full px-2 text-[0.9375rem] font-semibold text-marca ring-1 ring-marca/60 disabled:opacity-60"
          >{{ vivo.llamando === "cuenta" ? "Avisando…" : "Pedir la cuenta" }}</button>
        </div>
        <p v-if="vivo.errorLlamado" class="mt-3 text-[0.9375rem] leading-snug font-semibold text-tinta" role="alert">{{ vivo.errorLlamado }}</p>
      </div>

      <!-- Todavía no: las dos opciones -->
      <div v-else>
        <h2 id="hoja-mesero-titulo" class="font-display text-[1.875rem] leading-tight font-light">¿Qué necesita?</h2>
        <p class="mt-1 mb-4 text-[0.9375rem] text-(--texto-2)">{{ lugar }}</p>

        <div class="grid gap-2.5">
          <button
            @click="vivo.llamar('atencion')" :disabled="!!vivo.llamando"
            class="pulsa flex min-h-16 w-full cursor-pointer items-center gap-3.5 rounded-[18px] bg-marca px-5 py-2.5 text-left text-lienzo disabled:opacity-60"
          >
            <svg class="flex-none" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
            <span class="flex-1">
              <span class="block text-[1rem] font-semibold">{{ vivo.llamando === "atencion" ? "Avisando…" : "Llamar al mesero" }}</span>
              <span class="block text-[0.875rem]">{{ paraQueLlamar }}</span>
            </span>
          </button>
          <button
            @click="vivo.llamar('cuenta')" :disabled="!!vivo.llamando"
            class="pulsa flex min-h-16 w-full cursor-pointer items-center gap-3.5 rounded-[18px] border-2 border-marca px-5 py-2.5 text-left text-marca disabled:opacity-60"
          >
            <svg class="flex-none" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
            <span class="flex-1">
              <span class="block text-[1rem] font-semibold">{{ vivo.llamando === "cuenta" ? "Avisando…" : "Pedir la cuenta" }}</span>
              <span class="block text-[0.875rem] text-(--texto-2)">Se la traen a la mesa</span>
            </span>
          </button>
        </div>

        <p v-if="vivo.errorLlamado" class="mt-4 rounded-2xl bg-alerta/10 px-4 py-3 text-[0.9375rem] leading-snug font-semibold text-alerta" role="alert">
          {{ vivo.errorLlamado }}
        </p>

        <button
          @click="cerrarHoja"
          class="mt-3 min-h-11 w-full cursor-pointer text-[0.9375rem] font-semibold text-(--texto-2)"
        >Cancelar</button>
      </div>
      </div>
    </HojaInferior>
  </Transition>
</template>

<style scoped>
/* Material translúcido (SPEC-027 §7): el menú pasa por debajo y se adivina. */
.vidrio {
  background: color-mix(in srgb, var(--color-lienzo) 86%, transparent);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
}

.pulsa {
  transition: transform 100ms ease-out, background-color 200ms, opacity 150ms;
}
.pulsa:active:not(:disabled) {
  transform: scale(0.97);
}

/* «Avisado»: un punto que respira dice que el aviso sigue en camino. */
.punto-vivo {
  animation: respira 1.4s ease-in-out infinite;
}
@keyframes respira {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.8); }
}
.campana {
  animation: campanea 1.8s ease-in-out infinite;
  transform-origin: 50% 10%;
}
@keyframes campanea {
  0%, 60%, 100% { transform: rotate(0); }
  10%, 30% { transform: rotate(12deg); }
  20%, 40% { transform: rotate(-12deg); }
}

@media (prefers-reduced-motion: reduce) {
  .punto-vivo,
  .campana {
    animation: none;
  }
}

@media (prefers-reduced-transparency: reduce) {
  .vidrio {
    background: var(--color-lienzo);
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }
}
</style>

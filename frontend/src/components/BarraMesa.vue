<script setup>
/**
 * Barra inferior del cliente (SPEC-027 §3 y §4, SPEC-028 B y C): dónde está
 * y, si está en una mesa, cómo llamar al mesero.
 *
 * - Entró por el QR de una mesa: «Mesa 7 · Primer piso» y el botón «Llamar
 *   al mesero», que abre una hoja con «Llamar al mesero» y «Pedir la cuenta».
 *   Después del toque la barra dice en qué va: «Avisamos a su mesero» (o «al
 *   personal», si no hay mesero con turno) y, cuando responde, «Su mesero va
 *   en camino». Al atenderla vuelve a ofrecer llamar.
 * - Con el pedido directo encendido (SPEC-028 §C) dice además si la mesa ya
 *   puede pedir sola o si hay que llamar al mesero para eso.
 * - Entró por el enlace general: «Domicilio», sin botón — no hay mesero a
 *   quien llamar.
 *
 * Fija, translúcida y siempre visible: el menú pasa por debajo. La página
 * reserva su alto abajo para que no tape nada. Por estar siempre, es quien
 * enciende y apaga la consulta del estado de la mesa (`stores/mesaViva`).
 */
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useCarritoStore } from "../stores/carrito";
import { useMesaVivaStore } from "../stores/mesaViva";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";

const carrito = useCarritoStore();
const vivo = useMesaVivaStore();

const esMesa = computed(() => !!carrito.mesaCodigo);
const lugar = computed(() =>
  [carrito.mesaNombre, carrito.mesaZona].filter(Boolean).join(" · "),
);

const hojaAbierta = ref(false);
const fase = computed(() => vivo.fase);

/** Debajo del nombre de la mesa: lo que está pasando ahora, si pasa algo. */
const subtitulo = computed(() => {
  if (fase.value !== "nada") return vivo.textoFase;
  if (!vivo.directo.activo) return "";
  return vivo.directo.habilitado ? "Ya puede pedir desde aquí" : "Llame al mesero para pedir";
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
  if (ahora === "nada" && hojaAbierta.value) cerrarHoja();
});

/* --- Hoja -------------------------------------------------------------------------- */

function abrirHoja() {
  vivo.errorLlamado = "";
  hojaAbierta.value = true;
}

function cerrarHoja() {
  hojaAbierta.value = false;
}

watch(hojaAbierta, (abierta) => (abierta ? bloquearScroll() : liberarScroll()));

function alTeclado(e) {
  if (e.key === "Escape" && hojaAbierta.value) cerrarHoja();
}

onMounted(() => {
  vivo.encender();
  document.addEventListener("keydown", alTeclado);
});

onUnmounted(() => {
  vivo.apagar();
  document.removeEventListener("keydown", alTeclado);
  if (hojaAbierta.value) liberarScroll();
});
</script>

<template>
  <!-- ===== La barra ===== -->
  <div
    class="vidrio fixed inset-x-0 bottom-0 z-40 border-t border-white/60 shadow-[0_-6px_24px_rgba(0,0,0,.08)]"
    :aria-label="esMesa ? 'Su mesa' : 'Pedido a domicilio'"
    role="region"
  >
    <div class="mx-auto flex min-h-16 max-w-[1185px] items-center gap-3 px-4 pt-2.5 pb-[calc(0.625rem+env(safe-area-inset-bottom))] sm:px-6">
      <span class="grid size-10 flex-none place-items-center rounded-full bg-marca text-lienzo" aria-hidden="true">
        <!-- Mesa -->
        <svg v-if="esMesa" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 9h18M5 9v10M19 9v10M8 9V6h8v3" />
        </svg>
        <!-- Moto: domicilio -->
        <svg v-else width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="5.5" cy="17" r="2.5" /><circle cx="18.5" cy="17" r="2.5" />
          <path d="M8 17h7l3-6h-4l-2-4H9M15 11l-3 6M18 11l-1-4h-2" />
        </svg>
      </span>

      <p class="min-w-0 flex-1 leading-tight text-marca">
        <template v-if="esMesa">
          <strong class="block truncate text-[15px] font-semibold">{{ lugar }}</strong>
          <!-- Dos renglones si hace falta: en 360 px el botón deja poco ancho,
               y «Llame al mesero para…» cortado no dice nada. -->
          <span v-if="subtitulo" role="status" class="line-clamp-2 text-[12.5px] leading-tight text-marca/80">{{ subtitulo }}</span>
        </template>
        <template v-else>
          <strong class="block truncate text-[15px] font-semibold">Domicilio</strong>
          <span class="block truncate text-[12.5px] text-marca/60">Te lo llevamos a tu puerta</span>
        </template>
      </p>

      <button
        v-if="esMesa"
        @click="abrirHoja"
        aria-haspopup="dialog"
        class="pulsa inline-flex min-h-11 flex-none cursor-pointer items-center gap-2 rounded-full px-4 text-[13px] font-semibold tracking-[0.04em]"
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
    </div>
  </div>

  <!-- ===== Hoja: llamar o pedir la cuenta ===== -->
  <Transition name="velo">
    <div v-if="hojaAbierta" class="fixed inset-0 z-50 bg-tinta/45" @click="cerrarHoja"></div>
  </Transition>
  <Transition name="hoja">
    <div
      v-if="hojaAbierta"
      role="dialog" aria-modal="true" aria-labelledby="hoja-mesero-titulo"
      class="fixed inset-x-0 bottom-0 z-50 mx-auto w-full max-w-[520px] rounded-t-[26px] bg-lienzo px-5 pt-2.5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] text-marca shadow-[0_-10px_40px_rgba(0,0,0,.2)]"
    >
      <div class="mx-auto mb-4 h-[5px] w-10 rounded-full bg-marca/20" aria-hidden="true"></div>

      <!-- Ya avisado: en qué va -->
      <div v-if="fase !== 'nada'" class="py-2 text-center">
        <div role="status">
          <span
            class="mx-auto mb-4 grid size-16 place-items-center rounded-full"
            :class="fase === 'en_camino' ? 'bg-marca text-lienzo' : 'bg-acento text-tinta'"
            aria-hidden="true"
          >
            <svg v-if="fase === 'en_camino'" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
            <svg v-else class="campana" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
          </span>
          <h2 id="hoja-mesero-titulo" class="font-display text-[30px] leading-tight font-light">{{ vivo.textoFase }}</h2>
          <p class="mx-auto mt-2 max-w-80 text-[15px] leading-snug text-marca/75">{{ textoMotivo }}</p>
        </div>
        <button
          @click="cerrarHoja"
          class="pulsa mt-6 min-h-13 w-full cursor-pointer rounded-full bg-marca text-[13px] font-semibold tracking-[0.06em] text-lienzo uppercase"
        >Listo</button>

        <!-- El mesero puede olvidar marcar «Ya los atendí»: la mesa no puede
             quedarse sin cómo volver a llamar ni pedir la cuenta. -->
        <div v-if="fase === 'en_camino'" class="mt-3 grid grid-cols-2 gap-2">
          <button
            @click="vivo.llamar('atencion')" :disabled="!!vivo.llamando"
            class="pulsa min-h-12 cursor-pointer rounded-full px-2 text-[14px] font-semibold ring-1 ring-marca/30 disabled:opacity-60"
          >{{ vivo.llamando === "atencion" ? "Avisando…" : "Volver a llamar" }}</button>
          <button
            @click="vivo.llamar('cuenta')" :disabled="!!vivo.llamando"
            class="pulsa min-h-12 cursor-pointer rounded-full px-2 text-[14px] font-semibold ring-1 ring-marca/30 disabled:opacity-60"
          >{{ vivo.llamando === "cuenta" ? "Avisando…" : "Pedir la cuenta" }}</button>
        </div>
        <p v-if="vivo.errorLlamado" class="mt-3 text-[14px] leading-snug font-semibold text-marca" role="alert">{{ vivo.errorLlamado }}</p>
      </div>

      <!-- Todavía no: las dos opciones -->
      <div v-else>
        <h2 id="hoja-mesero-titulo" class="font-display text-[30px] leading-tight font-light">¿Qué necesita?</h2>
        <p class="mt-1 mb-5 text-[14px] text-marca/70">{{ lugar }}</p>

        <div class="grid gap-2.5">
          <button
            @click="vivo.llamar('atencion')" :disabled="!!vivo.llamando"
            class="pulsa flex min-h-16 w-full cursor-pointer items-center gap-3.5 rounded-[18px] bg-marca px-5 py-2.5 text-left text-lienzo disabled:opacity-60"
          >
            <svg class="flex-none" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
            <span class="flex-1">
              <span class="block text-[16px] font-semibold">{{ vivo.llamando === "atencion" ? "Avisando…" : "Llamar al mesero" }}</span>
              <span class="block text-[13px] opacity-80">{{ paraQueLlamar }}</span>
            </span>
          </button>
          <button
            @click="vivo.llamar('cuenta')" :disabled="!!vivo.llamando"
            class="pulsa flex min-h-16 w-full cursor-pointer items-center gap-3.5 rounded-[18px] border-2 border-marca px-5 py-2.5 text-left disabled:opacity-60"
          >
            <svg class="flex-none" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
            <span class="flex-1">
              <span class="block text-[16px] font-semibold">{{ vivo.llamando === "cuenta" ? "Avisando…" : "Pedir la cuenta" }}</span>
              <span class="block text-[13px] opacity-75">Se la traen a la mesa</span>
            </span>
          </button>
        </div>

        <p v-if="vivo.errorLlamado" class="mt-4 rounded-2xl bg-alerta/8 px-4 py-3 text-[14px] leading-snug font-semibold text-alerta" role="alert">
          {{ vivo.errorLlamado }}
        </p>

        <button
          @click="cerrarHoja"
          class="mt-3 min-h-11 w-full cursor-pointer text-[14px] font-semibold text-marca/60"
        >Cancelar</button>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
/* Material translúcido (SPEC-027 §7): el menú pasa por debajo y se adivina. */
.vidrio {
  background: color-mix(in srgb, var(--color-lienzo) 78%, transparent);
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

/* La hoja sube con resorte amortiguado y se va por el mismo camino. */
.hoja-enter-active {
  transition:
    transform 420ms var(--ease-resorte, linear(0, 0.009, 0.035 2.1%, 0.141 4.4%, 0.723 12.9%, 0.938 16.7%, 1.017 20.5%, 1.043 24.6%, 1.035 29.3%, 1.007 41.5%, 0.998 51.8%, 1)),
    opacity 200ms ease-out;
}
.hoja-leave-active {
  transition: transform 240ms ease-in, opacity 200ms ease-in;
}
.hoja-enter-from,
.hoja-leave-to {
  transform: translateY(48px);
  opacity: 0;
}
.velo-enter-active,
.velo-leave-active {
  transition: opacity 200ms ease;
}
.velo-enter-from,
.velo-leave-to {
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .hoja-enter-from,
  .hoja-leave-to {
    transform: none;
  }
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

<script setup>
/**
 * La barra de «Guardar cambios» (SPEC-027 §6): una sola por sección,
 * translúcida, pegada al borde de abajo mientras se recorre la sección.
 * Aparece solo cuando hay algo que guardar y dice cuántos cambios son: un
 * botón «Guardar» siempre visible no dice si falta guardar algo.
 *
 * Después de guardar se queda un momento con «Cambios guardados»; si algo
 * falló, lo dice aquí y el detalle queda al lado de cada campo.
 */
import { computed, ref, watch } from "vue";
import { textoCambios } from "../../lib/ajustes";

const props = defineProps({
  cantidad: { type: Number, default: 0 },
  guardando: { type: Boolean, default: false },
  resultado: { type: Object, default: null }, // { guardados, fallidos }
  // Lo que sigue a «Cambios guardados.»: cada sección dice cuándo se nota.
  textoGuardado: { type: String, default: "El sitio del cliente los muestra en menos de un minuto." },
});
const emit = defineEmits(["guardar", "descartar"]);

const visible = computed(() => props.cantidad > 0 || !!props.resultado);
const texto = computed(() => {
  const r = props.resultado;
  if (props.guardando) return "Guardando…";
  if (r?.fallidos) {
    const ok = r.guardados ? `Se guardaron ${r.guardados}. ` : "";
    return `${ok}${r.fallidos === 1 ? "1 cambio no se pudo guardar" : `${r.fallidos} cambios no se pudieron guardar`}: revise los campos marcados.`;
  }
  return textoCambios(props.cantidad);
});

/**
 * La barra aparece al primer cambio, y en el celular lo hace justo encima del
 * campo que se está tocando. La página sube lo que haga falta para que ese
 * campo, con su ayuda o su advertencia, siga a la vista.
 */
const barra = ref(null);
watch(visible, (si) => {
  if (!si) return;
  requestAnimationFrame(() => {
    const fila = document.activeElement?.closest?.("[data-fila]");
    if (!fila || !barra.value) return;
    const tapado = fila.getBoundingClientRect().bottom - barra.value.getBoundingClientRect().top + 12;
    if (tapado <= 0) return;
    const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollBy({ top: tapado, behavior: quieto ? "auto" : "smooth" });
  });
}, { flush: "post" });
</script>

<template>
  <!-- La región de estado existe siempre, aunque esté vacía: así el lector
       de pantalla anuncia «3 cambios sin guardar» y «Cambios guardados». -->
  <div ref="barra" role="status" aria-live="polite" class="sticky bottom-[max(1rem,env(safe-area-inset-bottom))] z-30 mt-8">
    <Transition name="aj-barra">
      <div
        v-if="visible"
        class="aj-vidrio flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[18px] py-3 pr-3 pl-4 shadow-flotante sm:pl-5"
      >
        <template v-if="cantidad > 0">
          <span class="flex min-w-0 flex-1 basis-32 items-center gap-2.5 text-[15px] leading-snug font-bold">
            <span
              aria-hidden="true" class="size-2 shrink-0 rounded-full"
              :class="resultado?.fallidos ? 'bg-alerta' : 'bg-ajustes-pendiente'"
            />
            <span :class="{ 'text-alerta': resultado?.fallidos }">{{ texto }}</span>
          </span>
          <!-- Algo más de la sección que sirva justo antes de guardar. -->
          <slot />
          <div class="ml-auto flex gap-2 max-sm:w-full max-sm:*:flex-1">
            <button type="button" class="aj-boton-claro px-4" :disabled="guardando" @click="emit('descartar')">Descartar</button>
            <button type="button" class="aj-boton" :disabled="guardando" :aria-busy="guardando ? 'true' : undefined" @click="emit('guardar')">
              {{ guardando ? "Guardando…" : "Guardar cambios" }}
            </button>
          </div>
        </template>
        <p v-else class="flex min-h-11 items-center gap-2.5 text-[15px] font-bold text-panel-marca">
          <svg class="size-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5L20 7" /></svg>
          <span>Cambios guardados. <span class="font-semibold text-ajustes-texto-2">{{ textoGuardado }}</span></span>
        </p>
      </div>
    </Transition>
  </div>
</template>

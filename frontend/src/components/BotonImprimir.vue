<script setup>
/**
 * Botón que manda un papel a su impresora (SPEC-028 §A) y cuenta ahí mismo
 * cómo le fue: «Enviado a la impresora» o por qué no salió.
 *
 * Nunca lanza el error hacia afuera: que la impresora falle no puede frenar
 * un cobro, un cierre ni una comanda. Las clases que reciba van al botón,
 * para que se vea como los de la pantalla donde está.
 */
import { onBeforeUnmount, ref, watch } from "vue";
import { imprimir } from "../api/impresion";
import { errorDe } from "../lib/impresoras";

defineOptions({ inheritAttrs: false });
const props = defineProps({
  papel: { type: String, required: true }, // comanda, cuenta, recibo, domicilio, cierre_turno
  id: { type: Number, required: true },
  // Lo que cambió en pantalla y el servidor aún no sabe (p. ej. la propina).
  extra: { type: Object, default: undefined },
});

const enviando = ref(false);
const aviso = ref(null); // { texto, error }
let espera = null;

async function mandar() {
  if (enviando.value) return;
  clearTimeout(espera);
  enviando.value = true;
  aviso.value = null;
  const { papel, id } = props;
  try {
    await imprimir(papel, id, props.extra);
    if (id === props.id) aviso.value = { texto: "Enviado a la impresora." };
  } catch (e) {
    if (id === props.id) aviso.value = { texto: errorDe(e, "No se pudo imprimir. Revise la impresora e intente de nuevo."), error: true };
  } finally {
    enviando.value = false;
    espera = setTimeout(() => (aviso.value = null), aviso.value?.error ? 9000 : 4000);
  }
}

// Si el mismo botón pasa a otra cuenta, el aviso de la anterior sobra.
watch(() => props.id, () => (aviso.value = null));
onBeforeUnmount(() => clearTimeout(espera));
</script>

<template>
  <div class="min-w-0">
    <button
      type="button" v-bind="$attrs" :disabled="enviando"
      class="inline-flex cursor-pointer items-center justify-center gap-2 disabled:opacity-60"
      @click.stop="mandar"
    >
      <svg class="size-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 8V3h10v5M7 17H4v-6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v6h-3M7 14h10v7H7z" /></svg>
      <span>{{ enviando ? "Enviando…" : "" }}<slot v-if="!enviando">Imprimir</slot></span>
    </button>
    <!-- La región existe siempre para que el lector de pantalla la anuncie. -->
    <div role="status">
      <p
        v-if="aviso" class="mt-1 text-[13px] leading-snug font-semibold"
        :class="aviso.error ? 'text-alerta' : 'text-emerald-800'"
      >{{ aviso.texto }}</p>
    </div>
  </div>
</template>

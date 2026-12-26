<script setup>
/**
 * Monto en pesos con separador de miles mientras se escribe. Con cifras de
 * seis o siete dígitos, un `type=number` sin puntos hace fácil escribir un
 * cero de más. El modelo es un número, o `null` si el campo está vacío:
 * "no escribió nada" y "escribió 0" son respuestas distintas al contar.
 */
import { computed } from "vue";
import { localeRestaurante } from "../../lib/tema";

const modelo = defineModel({ type: Number, default: null });
defineProps({
  id: { type: String, required: true },
  invalido: { type: Boolean, default: false },
  describe: { type: String, default: undefined },
});

const texto = computed(() =>
  modelo.value === null ? "" : modelo.value.toLocaleString(localeRestaurante())
);

function alEscribir(e) {
  const digitos = e.target.value.replace(/\D/g, "").slice(0, 9);
  modelo.value = digitos === "" ? null : Number(digitos);
  // Se reescribe el campo aquí mismo: si el número no cambió (p. ej. se tecleó
  // una letra), Vue no repinta y la letra se quedaría a la vista.
  e.target.value = texto.value;
}
</script>

<template>
  <div
    class="flex min-h-13 max-w-80 items-center gap-2 rounded-2xl border-2 bg-white px-3.5 focus-within:border-marca"
    :class="invalido ? 'border-alerta' : 'border-marca/25'"
  >
    <span aria-hidden="true" class="font-bold text-ajustes-texto-2">$</span>
    <input
      :id="id" :value="texto" @input="alEscribir"
      type="text" inputmode="numeric" autocomplete="off" placeholder="0"
      :aria-invalid="invalido ? 'true' : undefined" :aria-describedby="describe"
      class="min-w-0 flex-1 bg-transparent text-[20px] font-bold text-tinta tabular-nums outline-none"
    />
  </div>
</template>

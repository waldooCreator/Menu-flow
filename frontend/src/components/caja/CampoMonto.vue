<script setup>
/**
 * Todo monto que se escribe en el personal y en Ajustes, con separador de
 * miles mientras se escribe. Con cifras de seis o siete dígitos, un
 * `type=number` sin puntos hace fácil escribir un cero de más. El modelo es un número, o `null` si el campo está vacío:
 * "no escribió nada" y "escribió 0" son respuestas distintas al contar.
 */
import { computed } from "vue";
import { formatearMoneda, localeRestaurante } from "../../lib/tema";

const modelo = defineModel({ type: Number, default: null });
defineProps({
  id: { type: String, required: true },
  invalido: { type: Boolean, default: false },
  describe: { type: String, default: undefined },
  placeholder: { type: String, default: "0" },
});

/** «$» o el que use la moneda del restaurante. */
const simbolo = computed(() => formatearMoneda(0).replace(/[\d\s.,]/g, ""));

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
  <div class="aj-campo flex min-h-12 items-center gap-2">
    <span aria-hidden="true" class="font-semibold text-ajustes-texto-2">{{ simbolo }}</span>
    <input
      :id="id" :value="texto" @input="alEscribir"
      type="text" inputmode="numeric" autocomplete="off" :placeholder="placeholder"
      :aria-invalid="invalido ? 'true' : undefined" :aria-describedby="describe"
      class="min-w-0 flex-1 bg-transparent text-[18px] font-bold tabular-nums outline-none placeholder:font-medium"
    />
  </div>
</template>

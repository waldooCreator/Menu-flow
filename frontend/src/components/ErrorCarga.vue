<script setup>
/**
 * «No se pudo cargar…», igual en todo el personal y en Ajustes: qué falló, qué
 * revisar y un botón. Antes cada pantalla lo decía a su manera (recuadro rojo,
 * tarjeta blanca, texto suelto) y con cuatro nombres para el mismo botón.
 *
 * Cuando vuelve la conexión lo intenta solo, sin esperar a que lo toquen.
 */
import { watch } from "vue";
import { conexion } from "../api/cliente";

defineProps({
  titulo: { type: String, required: true },
  texto: { type: String, default: "Revise la conexión e intente de nuevo." },
});
const emit = defineEmits(["reintentar"]);
watch(conexion, (hay) => hay && emit("reintentar"));
</script>

<template>
  <div role="alert" class="in-vacio">
    <p class="text-[17px] font-bold text-panel-tinta">{{ titulo }}</p>
    <p class="mt-1">{{ texto }}</p>
    <button type="button" class="aj-boton mt-4" @click="emit('reintentar')">Intentar de nuevo</button>
  </div>
</template>

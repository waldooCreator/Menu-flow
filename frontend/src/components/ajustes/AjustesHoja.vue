<script setup>
/**
 * La hoja de Ajustes: la misma de las pantallas del personal (HojaInterna),
 * dibujada fuera de la sección.
 *
 * Va con Teleport por necesidad y no por orden: la sección abierta entra con
 * una animación de `transform`, y eso vuelve a la sección el marco de todo lo
 * que flote adentro. Una hoja puesta ahí no se pega a la pantalla sino al
 * final de la sección: con muchas mesas, quedaba donde nadie la veía.
 *
 * Quien la usa decide qué hacer con `cerrar`, por ejemplo preguntar antes de
 * perder lo escrito.
 */
import HojaInterna from "../HojaInterna.vue";

defineProps({
  abierta: { type: Boolean, required: true },
  titulo: { type: String, required: true },
  detalle: { type: String, default: "" },
  ancho: { type: String, default: "sm:max-w-md" },
  gris: { type: Boolean, default: false },
});
const emit = defineEmits(["cerrar"]);
</script>

<template>
  <Teleport to="body">
    <div class="aj-raiz font-ajustes text-panel-tinta antialiased">
      <HojaInterna v-bind="$props" @cerrar="emit('cerrar')">
        <template v-for="(_, nombre) in $slots" #[nombre]><slot :name="nombre" /></template>
      </HojaInterna>
    </div>
  </Teleport>
</template>

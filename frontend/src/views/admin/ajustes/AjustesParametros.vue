<script setup>
/**
 * Una sección de Ajustes hecha solo de parámetros del sitio: Horario y
 * contacto, Identidad, Portada y galería, Textos, Realidad aumentada y
 * Operación. Cuál es lo dice la ruta (`meta.seccion`); Identidad y Portada
 * llevan además la vista previa en vivo (`meta.vistaPrevia`).
 */
import { useRoute } from "vue-router";
import AjustesFormulario from "../../../components/ajustes/AjustesFormulario.vue";

const route = useRoute();
</script>

<template>
  <AjustesFormulario :seccion="route.meta.seccion" :vista-previa="!!route.meta.vistaPrevia" />
</template>

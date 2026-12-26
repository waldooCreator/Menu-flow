<script setup>
/**
 * Miniatura del sitio del cliente que cambia mientras se edita (SPEC-027 §6:
 * «Apariencia con vista previa en vivo»). Lee del borrador, no del
 * servidor: así se prueba un color antes de guardarlo, que es justamente
 * cuando sirve verlo.
 *
 * No es la página real en pequeño: es un resumen con lo que más cambia al
 * tocar Identidad y Portada — portada, barra, un título, dos platos y el
 * botón principal.
 */
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { seLee } from "../../lib/ajustes";
import { formatearMoneda } from "../../lib/tema";

const props = defineProps({
  // (clave) → valor actual con el borrador encima.
  valor: { type: Function, required: true },
  avisos: { type: Number, default: 0 }, // colores que no se leen bien
  sinTitulo: { type: Boolean, default: false }, // en una hoja ya lo lleva ella
});

/** Letra que se lea sobre un color, como la escoge la página del cliente. */
const letraSobre = (fondo, opciones) => [...opciones, "#000000", "#FFFFFF"].find((c) => seLee(c, fondo));

/** Un color inválido a medio escribir no debe dejar la miniatura en blanco. */
function color(clave, respaldo) {
  const v = props.valor(clave);
  return v && CSS.supports("color", v) ? v : respaldo;
}
const familia = (clave, respaldo) => {
  const v = String(props.valor(clave) || "").replace(/["\\]/g, "").trim();
  return v ? `"${v}", ${respaldo}` : respaldo;
};

const colores = computed(() => ({
  fondo: color("color-bg", "#F4F3E7"),
  fondoAlt: color("color-bg-alt", "#EBE9DA"),
  tinta: color("color-ink", "#0E150E"),
  marca: color("color-primario", "#00473C"),
  marcaSuave: color("color-primario-suave", "#D8E5D6"),
  acento: color("color-acento", "#E6FF55"),
}));
const t = computed(() => ({
  ...colores.value,
  sobreAcento: letraSobre(colores.value.acento, [colores.value.tinta, colores.value.fondo]),
  titulos: familia("fuente-titulos", "Georgia, serif"),
  cuerpo: familia("fuente-cuerpo", "system-ui, sans-serif"),
  nombre: props.valor("nombre-restaurante") || "Su restaurante",
  heroTitulo: props.valor("hero-titulo") || props.valor("nombre-restaurante") || "Bienvenido",
  heroSubtitulo: props.valor("hero-subtitulo"),
  heroBoton: props.valor("hero-texto-boton") || "Ver el menú",
  heroImagen: props.valor("hero-imagen-fondo"),
  promociones: props.valor("titulo-promociones") || "Promociones",
  insignia: props.valor("texto-insignia-promo") || "Promo",
  agregar: props.valor("texto-agregar-al-pedido") || "Agregar al pedido",
}));

/**
 * Las tipografías vienen de Google Fonts y se cargan aquí, con medio
 * segundo de espera: mientras se escribe «Playfair Display» no tiene
 * sentido pedir «Pla», «Play», «Playf»…
 */
const familias = computed(() => [props.valor("fuente-titulos"), props.valor("fuente-cuerpo")].filter(Boolean).join("|"));
let espera = null;
const cargadas = ref(new Set());
watch(familias, (lista) => {
  clearTimeout(espera);
  espera = setTimeout(() => {
    for (const f of lista.split("|").filter(Boolean)) {
      if (cargadas.value.has(f)) continue;
      cargadas.value.add(f);
      const nombre = encodeURIComponent(f).replace(/%20/g, "+");
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = `https://fonts.googleapis.com/css2?family=${nombre}&display=swap`;
      link.dataset.tipografiaVistaPrevia = "1";
      document.head.appendChild(link);
    }
  }, 500);
}, { immediate: true });
onBeforeUnmount(() => {
  clearTimeout(espera);
  document.querySelectorAll("[data-tipografia-vista-previa]").forEach((n) => n.remove());
});
</script>

<template>
  <section aria-label="Vista previa del sitio">
    <h3 v-if="!sinTitulo" class="mb-2.5 px-1 text-[18px] leading-tight font-extrabold tracking-[-0.01em]">Vista previa</h3>
    <p v-if="avisos" role="status" class="mb-3 rounded-control bg-[#FFF1D6] px-3.5 py-3 text-[14px] leading-snug font-semibold text-[#6B4600]">
      {{ avisos === 1 ? "Hay un color que no se lee bien." : `Hay ${avisos} colores que no se leen bien.` }}
      Al lado de cada uno le decimos qué hacer.
    </p>
    <div
      class="overflow-hidden rounded-[22px] shadow-[0_12px_40px_rgb(0_0_0/0.12),0_0_0_1px_rgb(0_0_0/0.06)] transition-colors duration-300"
      :style="{ background: t.fondo, color: t.tinta, fontFamily: t.cuerpo }"
      aria-hidden="true"
    >
      <!-- Barra superior -->
      <div class="flex items-center justify-between gap-3 px-4 py-3" :style="{ background: t.fondo }">
        <span class="truncate text-[17px] font-bold" :style="{ color: t.marca, fontFamily: t.titulos }">{{ t.nombre }}</span>
        <span class="size-6 shrink-0 rounded-full" :style="{ background: t.marcaSuave }" />
      </div>

      <!-- Portada -->
      <div
        class="relative flex min-h-44 flex-col items-start justify-end gap-2 bg-cover bg-center px-5 py-5 text-white transition-colors duration-300"
        :style="{ backgroundColor: t.marca, backgroundImage: t.heroImagen ? `linear-gradient(to top, rgb(0 0 0 / .55), rgb(0 0 0 / .1)), url(${JSON.stringify(t.heroImagen)})` : undefined }"
      >
        <p class="text-[26px] leading-none break-words" :style="{ fontFamily: t.titulos }">{{ t.heroTitulo }}</p>
        <p v-if="t.heroSubtitulo" class="line-clamp-2 text-[13px] leading-snug opacity-90">{{ t.heroSubtitulo }}</p>
        <span class="mt-1 rounded-full px-3.5 py-2 text-[13px] font-bold" :style="{ background: t.acento, color: t.sobreAcento }">{{ t.heroBoton }}</span>
      </div>

      <!-- Un pedazo del menú -->
      <div class="flex flex-col gap-2.5 p-4">
        <p class="text-[18px]" :style="{ color: t.marca, fontFamily: t.titulos }">{{ t.promociones }}</p>
        <div v-for="(plato, i) in [['Plato de la casa', 28000], ['Postre del día', 9500]]" :key="plato[0]"
          class="flex items-center gap-3 rounded-[14px] p-3" :style="{ background: t.fondoAlt }"
        >
          <span class="size-10 shrink-0 rounded-[10px]" :style="{ background: t.marcaSuave }" />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[14px] font-bold">{{ plato[0] }}</span>
            <span class="text-[13px] font-bold" :style="{ color: t.marca }">{{ formatearMoneda(plato[1]) }}</span>
          </span>
          <span v-if="i === 0" class="rounded-full px-2 py-0.5 text-[13px] font-bold" :style="{ background: t.acento, color: t.sobreAcento }">{{ t.insignia }}</span>
        </div>
        <span class="mt-1 block rounded-[14px] py-3 text-center text-[14px] font-bold" :style="{ background: t.marca, color: t.fondo }">{{ t.agregar }}</span>
      </div>
    </div>
  </section>
</template>

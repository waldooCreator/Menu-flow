<script setup>
/**
 * Ajustes (SPEC-027 §6): reemplaza a «Administración» y sus siete pestañas.
 * Al estilo de Ajustes de Apple:
 *
 * - PC y tablet: la columna de secciones a la izquierda, siempre a la
 *   vista, y la sección abierta a la derecha usando el ancho.
 * - Celular: la lista de secciones es la primera pantalla; cada sección se
 *   abre encima con «‹ Ajustes» para volver.
 *
 * Cada sección es una ruta hija (`/admin/<seccion>`): el navegador recuerda
 * dónde se estaba, el botón Atrás del celular vuelve a la lista y se puede
 * enlazar directo a una sección.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import MarcoInterno from "../../../components/MarcoInterno.vue";
import AjustesDialogo from "../../../components/ajustes/AjustesDialogo.vue";
import {
  SECCIONES, cambiosPorSeccion, gruposAjustesDe, textoCambios,
} from "../../../lib/ajustes";
import { useAuthStore } from "../../../stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

// Solo las secciones que el rol permite (SPEC-027 §2).
const grupos = computed(() => gruposAjustesDe(auth.permisos));
const primeraSeccion = computed(() => grupos.value[0]?.secciones[0] ?? null);

const seccion = computed(() => SECCIONES[route.meta.seccion] ?? null);
const enLista = computed(() => !seccion.value);

/**
 * `/admin` abre la primera sección en PC y la lista en el celular: en PC la
 * lista ya está a la izquierda, y un panel derecho vacío sería una pantalla
 * en blanco. Se reevalúa si la ventana cambia de tamaño (tablet que gira).
 */
const pc = window.matchMedia("(min-width: 48rem)");
function abrirPrimeraEnPc() {
  if (enLista.value && pc.matches && primeraSeccion.value) {
    router.replace({ name: primeraSeccion.value.ruta });
  }
}
watch(() => route.name, abrirPrimeraEnPc, { immediate: true });
pc.addEventListener("change", abrirPrimeraEnPc);
onBeforeUnmount(() => pc.removeEventListener("change", abrirPrimeraEnPc));

/**
 * La columna de secciones se pega bajo la cabecera del marco. Su alto
 * cambia con la letra del restaurante y el ancho de la pantalla, así que
 * se mide en vez de suponerlo.
 */
const raiz = ref(null);
const altoCabecera = ref(69);
let observador = null;
onMounted(() => {
  const cabecera = raiz.value?.closest("main")?.previousElementSibling;
  if (!cabecera) return;
  const medir = () => (altoCabecera.value = cabecera.offsetHeight || altoCabecera.value);
  medir();
  observador = new ResizeObserver(medir);
  observador.observe(cabecera);
});
onBeforeUnmount(() => observador?.disconnect());

// En el celular la lista vuelve desde la izquierda solo cuando se regresa
// de una sección; al entrar a Ajustes aparece quieta.
const regresando = ref(false);
watch(enLista, (ahora, antes) => {
  regresando.value = ahora && antes === false;
});
</script>

<template>
  <MarcoInterno titulo="Ajustes" completo>
    <div
      ref="raiz"
      class="aj-raiz flex min-h-[calc(100dvh-var(--aj-cabecera))] overflow-x-clip bg-ajustes-fondo font-ajustes text-panel-tinta antialiased"
      :style="{ '--aj-cabecera': `${altoCabecera}px` }"
    >
      <!-- ===== Columna de secciones ===== -->
      <nav
        aria-label="Secciones de ajustes"
        class="w-full shrink-0 px-4 pt-7 pb-10 md:sticky md:top-[var(--aj-cabecera)] md:block md:h-[calc(100dvh-var(--aj-cabecera))] md:w-[16.5rem] md:self-start md:overflow-y-auto md:border-r md:border-ajustes-borde md:bg-ajustes-lista md:px-3 xl:w-[19rem] xl:px-4"
        :class="[enLista ? 'block' : 'hidden', { 'aj-regresa': regresando }]"
      >
        <h1 class="mx-2.5 mb-5 text-[34px] leading-[1.05] font-extrabold tracking-[-0.02em]">Ajustes</h1>

        <div class="flex flex-col gap-6">
          <section v-for="g in grupos" :key="g.nombre" :aria-label="g.nombre">
            <h2 class="mx-2.5 mb-1.5 text-[12px] font-bold tracking-[0.06em] text-ajustes-texto-3 uppercase">{{ g.nombre }}</h2>
            <!-- En el celular cada grupo es una tarjeta con separadores,
                 como Ajustes del iPhone; en PC, filas sueltas. -->
            <ul class="flex flex-col max-md:divide-y max-md:divide-ajustes-separador max-md:overflow-hidden max-md:rounded-grupo max-md:bg-white max-md:shadow-grupo md:gap-0.5">
              <li v-for="s in g.secciones" :key="s.id">
                <RouterLink
                  :to="{ name: s.ruta }"
                  :aria-current="seccion?.id === s.id ? 'page' : undefined"
                  class="aj-pulsa flex items-center gap-3 px-3 text-[16px] font-semibold max-md:min-h-[3.25rem] md:min-h-11 md:rounded-[10px] md:px-2.5 md:py-1.5 md:text-[15px]"
                  :class="seccion?.id === s.id ? 'bg-panel-marca text-white' : 'hover:bg-black/[0.04]'"
                >
                  <span
                    class="grid size-[30px] shrink-0 place-items-center rounded-lg"
                    :style="seccion?.id === s.id
                      ? { background: 'rgb(255 255 255 / 0.18)', color: '#fff' }
                      : { background: s.tono[0], color: s.tono[1] }"
                    aria-hidden="true"
                  >
                    <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path :d="s.icono" /></svg>
                  </span>
                  <span class="min-w-0 flex-1 truncate">{{ s.nombre }}</span>
                  <span
                    v-if="cambiosPorSeccion[s.id]"
                    class="size-2 shrink-0 rounded-full"
                    :class="seccion?.id === s.id ? 'bg-white' : 'bg-ajustes-pendiente'"
                    :title="textoCambios(cambiosPorSeccion[s.id])"
                  ><span class="sr-only">{{ textoCambios(cambiosPorSeccion[s.id]) }}</span></span>
                  <svg class="size-4 shrink-0 text-ajustes-texto-3 md:hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
                </RouterLink>
              </li>
            </ul>
          </section>
        </div>
      </nav>

      <!-- ===== Sección abierta ===== -->
      <div
        class="min-w-0 flex-1 px-4 pt-4 pb-10 sm:px-[clamp(1rem,4vw,3.5rem)] md:pt-7"
        :class="enLista ? 'hidden md:block' : 'block'"
      >
        <div v-if="seccion" :key="seccion.id" class="aj-entra aj-entra--celular max-w-[1180px]">
          <RouterLink
            :to="{ name: 'admin-configuracion' }"
            class="aj-pulsa -ml-1 mb-1 inline-flex min-h-11 items-center gap-1 pr-2 text-[16px] font-bold text-panel-marca md:hidden"
          >
            <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6" /></svg>
            Ajustes
          </RouterLink>
          <h2 class="text-[clamp(1.75rem,3.2vw,2.5rem)] leading-[1.05] font-extrabold tracking-[-0.02em]">{{ seccion.nombre }}</h2>
          <p class="mt-2 mb-7 max-w-[40rem] text-[16px] leading-normal text-ajustes-texto-2">{{ seccion.resumen }}</p>

          <RouterView v-slot="{ Component }">
            <component :is="Component" :key="route.name" />
          </RouterView>
        </div>
      </div>

      <AjustesDialogo />
    </div>
  </MarcoInterno>
</template>

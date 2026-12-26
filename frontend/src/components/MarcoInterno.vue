<script setup>
/**
 * Marco compartido y navegación del personal (SPEC-021).
 *
 * El título de la pantalla va EN la barra de arriba y no debajo: en el
 * teléfono, un título grande más la barra se comían un cuarto de la pantalla
 * antes de la primera mesa. Así además se sabe siempre dónde se está, aunque
 * se haya bajado. El nombre del restaurante pasa a la barra lateral.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch, watchEffect } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { conexion } from "../api/cliente";
import { obtenerConfiguracionPublica } from "../api/configuracion";
import { aplicarTemaCliente, nombreRestaurante, ponerPantalla } from "../lib/tema";
import { cuidarDobleToque } from "../lib/unSoloToque";
import { gruposVisibles } from "../lib/navegacion";
import AjustesDialogo from "./ajustes/AjustesDialogo.vue";
import BarraLateral from "./BarraLateral.vue";
import AvisoLlamados from "./AvisoLlamados.vue";

const props = defineProps({
  titulo: { type: String, required: true },
  ancho: { type: String, default: "max-w-3xl" },
  // Ajustes (SPEC-027) usa todo el ancho y pone su propio título en su
  // columna de secciones: sin margen, sin ancho máximo y sin el <h1>.
  completo: { type: Boolean, default: false },
});

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const nombre = computed(nombreRestaurante);
const menuMovilAbierto = ref(false);

const grupos = computed(() => gruposVisibles(auth.permisos));

/* --- Barra plegada -------------------------------------------------------- */

/**
 * Entre 1024 y 1280 px la barra abierta más la columna de Ajustes dejan menos
 * de la mitad de la pantalla para la sección: ahí arranca plegada. Si la
 * persona la abre se respeta y se recuerda aparte, sin cambiarle cómo la tiene
 * en las demás pantallas.
 */
const angosta = window.matchMedia("(max-width: 79.99rem)");
const esAngosta = ref(angosta.matches);
const alCambiarAncho = (e) => (esAngosta.value = e.matches);
angosta.addEventListener("change", alCambiarAncho);

// Con una sola pantalla (la tablet de cocina) el menú no lleva a ningún lado:
// arranca plegado y ese ancho es para las comandas.
const unaSola = gruposVisibles(auth.permisos).flatMap((g) => g.destinos).length === 1;

const PLEGADA = { normal: "terra_nav_plegada", ajustes: "terra_nav_plegada_ajustes" };
const elegida = ref({
  normal: (localStorage.getItem(PLEGADA.normal) ?? (unaSola ? "1" : "0")) === "1",
  ajustes: localStorage.getItem(PLEGADA.ajustes) !== "0",
});
const cual = computed(() => (props.completo && esAngosta.value ? "ajustes" : "normal"));
const barraPlegada = computed(() => elegida.value[cual.value]);

function alternarBarra() {
  const plegada = !barraPlegada.value;
  elegida.value[cual.value] = plegada;
  localStorage.setItem(PLEGADA[cual.value], plegada ? "1" : "0");
}

/* --- Sesión --------------------------------------------------------------- */

function salir() {
  // El menú se cierra ya: si hay cambios sin guardar sale la pregunta, y quien
  // contesta «Seguir editando» quiere ver lo que estaba editando.
  menuMovilAbierto.value = false;
  auth.cerrarSesion();
  router.push({ name: "admin-login" });
}

// Se venció mientras la pantalla estaba abierta: antes cada botón contestaba
// «revise la conexión» y nadie entendía por qué. Se lleva a entrar, y de ahí
// vuelve a donde estaba.
watch(() => auth.vencida, (si) => {
  if (si) router.push({ name: "admin-login", query: { volver: route.fullPath } });
});

/* --- Conexión --------------------------------------------------------------- */

// «Se vuelve a intentar solo» también en las pantallas que no consultan nada
// por su cuenta: mientras no haya red se toca al servidor cada cinco segundos.
let latido = null;
watch(conexion, (hay) => {
  clearInterval(latido);
  if (!hay) latido = setInterval(() => obtenerConfiguracionPublica().catch(() => {}), 5000);
}, { immediate: true });

/* --- Al entrar ------------------------------------------------------------ */

watchEffect(() => ponerPantalla(props.titulo));

// Por separado: que falle uno no deja al otro sin ponerse al día. Y si no se
// puede ninguno, siguen valiendo los que ya se tenían.
onMounted(() => {
  obtenerConfiguracionPublica().then(aplicarTemaCliente).catch(() => {});
  auth.refrescarPerfil().catch(() => {});
});

const soltarDobleToque = cuidarDobleToque();
onBeforeUnmount(() => {
  soltarDobleToque();
  clearInterval(latido);
  angosta.removeEventListener("change", alCambiarAncho);
  ponerPantalla("");
});
</script>

<template>
  <div class="marco-interno min-h-screen bg-lienzo font-sans text-tinta antialiased" :data-sin-red="conexion ? undefined : ''">
    <a href="#contenido" class="saltar" @click.prevent="$refs.contenido.focus()">Saltar al contenido</a>
    <BarraLateral
      :grupos="grupos"
      :nombre="nombre"
      :persona="auth.nombre"
      :usuario="auth.usuario ?? ''"
      :plegada="barraPlegada"
      :movil-abierta="menuMovilAbierto"
      @alternar-plegada="alternarBarra"
      @cerrar-movil="menuMovilAbierto = false"
      @salir="salir"
    />

    <!-- El hueco de la barra lateral lo deja esta caja, no el contenido: así
         el contenido se centra en lo que de verdad queda libre. -->
    <div class="min-w-0 transition-[padding] duration-200 ease-out" :class="barraPlegada ? 'lg:pl-[72px]' : 'lg:pl-[264px]'">
      <!-- En PC, Ajustes no tiene nada que poner aquí (su título va en su
           columna y el menú ya está al lado): la barra queda en un respiro. -->
      <header
        class="in-vidrio sticky top-0 z-40"
        :class="completo && conexion ? 'shadow-[0_1px_0_rgb(0_0_0/0.07)] lg:h-2.5 lg:overflow-hidden lg:shadow-none' : 'shadow-[0_1px_0_rgb(0_0_0/0.07)]'"
      >
        <div class="flex h-(--marco-barra) items-center justify-between gap-2 pr-3 pl-1.5 sm:pr-5 sm:pl-3 lg:pl-6">
          <div class="flex min-w-0 items-center gap-1">
            <button
              @click="menuMovilAbierto = true"
              aria-label="Abrir menú de navegación"
              class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-xl hover:bg-black/5 lg:hidden"
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
            </button>
            <span v-if="completo" class="truncate text-[18px] leading-tight font-extrabold tracking-[-0.015em] lg:invisible">{{ nombre || "Ajustes" }}</span>
            <h1 v-else class="truncate text-[21px] leading-tight font-extrabold tracking-[-0.02em] sm:text-[24px]">{{ titulo }}</h1>
          </div>

          <div class="flex min-w-0 shrink-0 items-center gap-2">
            <slot name="acciones" />
          </div>
        </div>
        <!-- En todas las pantallas y siempre a la vista: sin red, una lista
             quieta parece que todo está en calma. La región existe siempre
             para que el lector de pantalla lo anuncie. -->
        <div role="status">
          <p v-if="!conexion" class="flex h-(--marco-franja) items-center justify-center gap-2 truncate bg-alerta px-4 text-[15px] font-bold text-white">
            <svg class="size-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M2 8.500a15 15 0 0 1 20 0M5.500 12.500a10 10 0 0 1 13 0M9 16.200a5 5 0 0 1 6 0M12 20h.01M4 3l16 18" /></svg>
            <span class="truncate">Sin conexión. Se vuelve a intentar solo.</span>
          </p>
        </div>
      </header>

      <main v-if="completo" id="contenido" ref="contenido" tabindex="-1" class="min-w-0 outline-none"><slot /></main>
      <main v-else id="contenido" ref="contenido" tabindex="-1" class="mx-auto min-w-0 px-4 outline-none pt-[calc(1rem+var(--avisos-llamado,0px))] pb-10 transition-[padding] duration-200 ease-out sm:px-5 sm:pt-[calc(1.25rem+var(--avisos-llamado,0px))] lg:px-6" :class="ancho"><slot /></main>
    </div>

    <!-- Llamados de las mesas (SPEC-027 §4): aquí y no en cada vista, para
         que el mesero se entere esté en la pantalla que esté. Solo pregunta
         si el rol tiene el permiso. -->
    <AvisoLlamados />
    <AjustesDialogo />
  </div>
</template>

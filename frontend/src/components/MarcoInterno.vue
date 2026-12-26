<script setup>
/**
 * Marco compartido y navegación del personal (SPEC-021).
 *
 * El título de la pantalla va EN la barra de arriba y no debajo: en el
 * teléfono, un título grande más la barra se comían un cuarto de la pantalla
 * antes de la primera mesa. Así además se sabe siempre dónde se está, aunque
 * se haya bajado. El nombre del restaurante pasa a la barra lateral.
 */
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { obtenerPerfil } from "../api/auth";
import { obtenerConfiguracionPublica } from "../api/configuracion";
import { aplicarTemaCliente, nombreRestaurante } from "../lib/tema";
import { gruposVisibles } from "../lib/navegacion";
import BarraLateral from "./BarraLateral.vue";
import AvisoLlamados from "./AvisoLlamados.vue";

defineProps({
  titulo: { type: String, required: true },
  ancho: { type: String, default: "max-w-3xl" },
  // Ajustes (SPEC-027) usa todo el ancho y pone su propio título en su
  // columna de secciones: sin margen, sin ancho máximo y sin el <h1>.
  completo: { type: Boolean, default: false },
});

const auth = useAuthStore();
const router = useRouter();
// Arranca con el que ya se sabe: el marco se monta en cada pantalla y si no,
// el nombre parpadearía en cada cambio.
const nombre = ref(nombreRestaurante());
const barraPlegada = ref(localStorage.getItem("terra_nav_plegada") === "1");
const menuMovilAbierto = ref(false);

const grupos = computed(() => gruposVisibles(auth.permisos));

onMounted(async () => {
  try {
    const [configuracion, perfil] = await Promise.all([
      obtenerConfiguracionPublica(), obtenerPerfil(),
    ]);
    aplicarTemaCliente(configuracion);
    nombre.value = configuracion["nombre-restaurante"] || "";
    auth.guardarPerfil(perfil);
  } catch {
    // Los valores por defecto cubren una API temporalmente no disponible.
  }
});

function alternarBarra() {
  barraPlegada.value = !barraPlegada.value;
  localStorage.setItem("terra_nav_plegada", barraPlegada.value ? "1" : "0");
}

function salir() {
  auth.cerrarSesion();
  router.push({ name: "admin-login" });
}
</script>

<template>
  <div class="marco-interno min-h-screen bg-lienzo font-sans text-tinta antialiased">
    <BarraLateral
      :grupos="grupos"
      :nombre="nombre"
      :usuario="auth.usuario"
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
        :class="completo ? 'shadow-[0_1px_0_rgb(0_0_0/0.07)] lg:h-2.5 lg:overflow-hidden lg:shadow-none' : 'shadow-[0_1px_0_rgb(0_0_0/0.07)]'"
      >
        <div class="flex h-(--marco-cabecera) items-center justify-between gap-2 pr-3 pl-1.5 sm:pr-5 sm:pl-3 lg:pl-6">
          <div class="flex min-w-0 items-center gap-1">
            <button
              @click="menuMovilAbierto = true"
              aria-label="Abrir menú de navegación"
              class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-xl hover:bg-black/5 lg:hidden"
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
            </button>
            <span v-if="completo" class="truncate text-[18px] leading-tight font-extrabold tracking-[-0.015em] lg:invisible">{{ nombre }}</span>
            <h1 v-else class="truncate text-[21px] leading-tight font-extrabold tracking-[-0.02em] sm:text-[24px]">{{ titulo }}</h1>
          </div>

          <div class="flex min-w-0 shrink-0 items-center gap-2">
            <slot name="acciones" />
          </div>
        </div>
      </header>

      <main v-if="completo" class="min-w-0"><slot /></main>
      <main v-else class="mx-auto min-w-0 px-4 pt-[calc(1rem+var(--avisos-llamado,0px))] pb-10 transition-[padding] duration-200 ease-out sm:px-5 sm:pt-[calc(1.25rem+var(--avisos-llamado,0px))] lg:px-6" :class="ancho"><slot /></main>
    </div>

    <!-- Llamados de las mesas (SPEC-027 §4): aquí y no en cada vista, para
         que el mesero se entere esté en la pantalla que esté. Solo pregunta
         si el rol tiene el permiso. -->
    <AvisoLlamados />
  </div>
</template>

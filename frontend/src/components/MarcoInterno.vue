<script setup>
/** Marco compartido y navegación del personal (SPEC-021). */
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { obtenerPerfil } from "../api/auth";
import { obtenerConfiguracionPublica } from "../api/configuracion";
import { aplicarTemaCliente } from "../lib/tema";
import { gruposVisibles } from "../lib/navegacion";
import { inicioDe } from "../router";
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
const nombre = ref("");
const barraPlegada = ref(localStorage.getItem("terra_nav_plegada") === "1");
const menuMovilAbierto = ref(false);

const grupos = computed(() => gruposVisibles(auth.permisos));

/**
 * El grupo que arranca abierto: el de la pantalla de entrada de cada quien
 * (SPEC-027 §2), así lo primero que ve en la barra es lo que más usa.
 */
const grupoPrincipal = computed(() => {
  const inicio = inicioDe(auth.permisos);
  return grupos.value.find((g) => g.destinos.some((d) => d.ruta === inicio))?.id
    ?? grupos.value[0]?.id ?? "servicio";
});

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
  <div class="min-h-screen bg-lienzo font-sans text-tinta">
    <BarraLateral
      :grupos="grupos"
      :plegada="barraPlegada"
      :movil-abierta="menuMovilAbierto"
      :grupo-principal="grupoPrincipal"
      @alternar-plegada="alternarBarra"
      @cerrar-movil="menuMovilAbierto = false"
    />

    <header
      class="sticky top-0 z-40 border-b border-marca/15 bg-lienzo/95 backdrop-blur lg:ml-[72px]"
      :class="{ 'lg:ml-[280px]': !barraPlegada }"
    >
      <div class="mx-auto flex min-h-16 items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <div class="flex min-w-0 items-center gap-2.5">
          <button
            @click="menuMovilAbierto = true"
            aria-label="Abrir menú de navegación"
            class="grid size-11 shrink-0 cursor-pointer place-items-center rounded-xl text-marca hover:bg-marca/6 focus-visible:ring-2 focus-visible:ring-marca lg:hidden"
          >☰</button>
          <span class="truncate font-display text-[18px] text-marca sm:text-[22px]">{{ nombre || "…" }}</span>
        </div>

        <div class="flex min-w-0 shrink-0 items-center gap-2.5">
          <slot name="acciones" />
          <span v-if="auth.usuario" class="hidden max-w-32 truncate text-[12px] font-semibold text-marca/60 uppercase sm:inline">
            {{ auth.usuario }}
          </span>
          <button
            @click="salir"
            class="min-h-11 cursor-pointer rounded-full border border-marca/15 px-3.5 text-[11px] font-semibold tracking-[0.06em] text-marca uppercase transition-colors hover:border-alerta hover:text-alerta focus-visible:ring-2 focus-visible:ring-marca"
          >Salir</button>
        </div>
      </div>
    </header>

    <main
      v-if="completo"
      class="min-w-0 lg:ml-[72px]"
      :class="{ 'lg:ml-[280px]': !barraPlegada }"
    >
      <slot />
    </main>
    <main
      v-else
      class="mx-auto min-w-0 px-5 py-8 lg:ml-[72px]"
      :class="[ancho, { 'lg:ml-[280px]': !barraPlegada }]"
    >
      <h1 class="mb-7 font-display text-4xl font-light text-marca">{{ titulo }}</h1>
      <slot />
    </main>

    <!-- Llamados de las mesas (SPEC-027 §4): aquí y no en cada vista, para
         que el mesero se entere esté en la pantalla que esté. Quien no tiene
         el permiso recibe 403 una vez y el aviso deja de preguntar. -->
    <AvisoLlamados />
  </div>
</template>

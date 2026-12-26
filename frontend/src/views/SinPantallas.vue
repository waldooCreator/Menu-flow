<script setup>
/**
 * Un rol sin ninguna pantalla (SPEC-027 §2): el administrador creó un rol a
 * la medida y todavía no le encendió nada, o se lo apagó todo. En vez de
 * rebotar entre redirecciones, se dice qué pasa y qué hacer.
 *
 * «Ya me lo cambiaron» vuelve a pedir el perfil: si el administrador ya le
 * dio permisos, entra sin cerrar sesión.
 */
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { inicioDe, SIN_PANTALLAS } from "../router";

const auth = useAuthStore();
const router = useRouter();
const revisando = ref(false);
const aviso = ref("");

async function revisar() {
  revisando.value = true;
  aviso.value = "";
  try {
    await auth.refrescarPerfil();
    const inicio = inicioDe(auth.permisos);
    if (inicio !== SIN_PANTALLAS) {
      router.replace({ name: inicio });
      return;
    }
    aviso.value = "Su rol sigue sin pantallas. Pídale al administrador que le encienda al menos una.";
  } catch {
    if (!auth.autenticado) return void router.push({ name: "admin-login" });
    aviso.value = "No se pudo revisar. Revise la conexión e intente de nuevo.";
  } finally {
    revisando.value = false;
  }
}

function salir() {
  auth.cerrarSesion();
  router.push({ name: "admin-login" });
}
</script>

<template>
  <main class="aj-raiz grid min-h-dvh place-items-center bg-ajustes-fondo px-4 py-10 font-ajustes text-panel-tinta antialiased">
    <div class="flex w-full max-w-[26rem] flex-col items-center rounded-grupo bg-white px-6 py-10 text-center shadow-grupo">
      <span class="grid size-16 place-items-center rounded-[18px] bg-[#FDE9E4] text-[#B4401F]" aria-hidden="true">
        <svg class="size-8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6zM12 9v4M12 16h.01" /></svg>
      </span>
      <h1 class="mt-5 text-[22px] leading-tight font-extrabold tracking-[-0.02em]">Su rol no tiene pantallas asignadas</h1>
      <p class="mt-2 text-[15px] leading-normal text-ajustes-texto-2">
        Hable con el administrador para que le encienda lo que necesita en
        <strong>Ajustes › Roles y permisos</strong>.
      </p>
      <p v-if="auth.usuario" class="mt-3 text-[13px] font-semibold text-ajustes-texto-3">
        Entró como {{ auth.usuario }}<template v-if="auth.rolNombre"> · rol {{ auth.rolNombre }}</template>
      </p>
      <p v-if="aviso" role="status" class="mt-4 text-[14px] font-semibold text-alerta">{{ aviso }}</p>
      <div class="mt-6 flex w-full flex-col gap-2">
        <button type="button" class="aj-boton min-h-12" :disabled="revisando" @click="revisar">
          {{ revisando ? "Revisando…" : "Ya me lo cambiaron" }}
        </button>
        <button type="button" class="aj-boton-claro min-h-12" @click="salir">Cerrar sesión</button>
      </div>
    </div>
  </main>
</template>

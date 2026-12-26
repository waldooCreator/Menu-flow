<script setup>
/**
 * La entrada del equipo. Lleva el nombre del restaurante con su letra, pero
 * los colores son los fijos de las pantallas internas (`.aj-raiz`): con una
 * marca amarilla, el botón «Entrar» quedaría en blanco sobre amarillo.
 */
import { computed, ref, onBeforeUnmount, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { iniciarSesion, obtenerPerfil } from "../../api/auth";
import { obtenerConfiguracionPublica } from "../../api/configuracion";
import { aplicarTemaCliente, nombreRestaurante, ponerPantalla } from "../../lib/tema";
import { useAuthStore } from "../../stores/auth";
import { inicioDe } from "../../router";

const usuario = ref("");
const clave = ref("");
const error = ref(null);
const enviando = ref(false);
const verClave = ref(false);
const nombre = ref(nombreRestaurante());

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
// La sesión se venció en medio de algo: al entrar se vuelve ahí mismo.
const volver = computed(() => (/^\/(?!\/)/.test(route.query.volver ?? "") ? route.query.volver : null));

onMounted(async () => {
  ponerPantalla("Entrar");
  try {
    const cfg = await obtenerConfiguracionPublica();
    aplicarTemaCliente(cfg);
    nombre.value = cfg["nombre-restaurante"] || "";
  } catch {
    // Los valores por defecto de :root cubren si la API no responde.
  }
});

onBeforeUnmount(() => ponerPantalla(""));

async function enviar() {
  if (enviando.value) return;
  error.value = null;
  enviando.value = true;
  try {
    auth.guardarToken(await iniciarSesion(usuario.value.trim(), clave.value));
    const perfil = await obtenerPerfil();
    auth.guardarPerfil(perfil);
    // Cada quien entra a la primera pantalla que su rol permite (SPEC-027).
    // `replace`: «Atrás» no debe devolver al formulario de entrar.
    router.replace(volver.value ?? { name: inicioDe(auth.permisos) });
  } catch (e) {
    auth.cerrarSesion();
    // Sin respuesta no es culpa de la clave: decir «incorrectos» pondría a la
    // persona a escribirla diez veces con el internet caído.
    const estado = e.response?.status;
    if (!estado) error.value = "No hay conexión con el servidor. Revise el internet e intente de nuevo.";
    else if (estado === 429) error.value = "Demasiados intentos. Espere un minuto y vuelva a intentar.";
    else if (estado >= 500) error.value = "El servidor tuvo un problema. Intente de nuevo en un momento.";
    else error.value = "El usuario o la contraseña no coinciden. Si la olvidó, pídale una nueva al administrador.";
  } finally {
    enviando.value = false;
  }
}
</script>

<template>
  <main class="aj-raiz grid min-h-dvh place-items-center bg-ajustes-fondo px-4 py-8 font-ajustes text-panel-tinta antialiased">
    <form
      @submit.prevent="enviar"
      class="flex w-full max-w-[25rem] flex-col gap-4 rounded-[22px] bg-white p-6 shadow-grupo sm:p-8"
    >
      <div class="mb-2 text-center">
        <h1 class="nombre min-h-10 text-[32px] leading-tight font-bold break-words">{{ nombre }}</h1>
        <p class="mt-1 text-[16px] text-ajustes-texto-2">Acceso del equipo</p>
      </div>

      <p v-if="auth.vencida && !error" role="status" class="in-aviso bg-ajustes-chip text-center">Su sesión se venció. Entre de nuevo y sigue donde iba.</p>

      <div>
        <label for="login-usuario" class="in-etiqueta">Usuario</label>
        <input
          id="login-usuario" v-model="usuario" type="text" autocomplete="username" required
          autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="next"
          :aria-invalid="error ? 'true' : undefined" :aria-describedby="error ? 'login-error' : undefined"
          class="aj-campo min-h-12" @input="error = null"
        />
      </div>

      <div>
        <label for="login-clave" class="in-etiqueta">Contraseña</label>
        <div class="relative">
          <input
            id="login-clave" v-model="clave" :type="verClave ? 'text' : 'password'" autocomplete="current-password" required
            autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="go"
            :aria-invalid="error ? 'true' : undefined" :aria-describedby="error ? 'login-error' : undefined"
            class="aj-campo min-h-12 pr-20" @input="error = null"
          />
          <button
            type="button" class="aj-pulsa absolute inset-y-0 right-1 my-auto rounded-[10px] px-3 text-[15px] font-bold text-panel-marca"
            :aria-label="verClave ? 'Ocultar la contraseña' : 'Ver la contraseña'" @click="verClave = !verClave"
          >{{ verClave ? "Ocultar" : "Ver" }}</button>
        </div>
      </div>

      <p v-if="error" id="login-error" role="alert" class="in-aviso in-aviso--mal">{{ error }}</p>

      <button type="submit" :disabled="enviando" class="aj-boton mt-1 min-h-13 text-[17px]">{{ enviando ? "Entrando…" : "Entrar" }}</button>
    </form>
  </main>
</template>

<style scoped>
/* Lo único con la letra del restaurante: su nombre. */
.nombre {
  font-family: var(--f-display), var(--font-ajustes);
}
</style>

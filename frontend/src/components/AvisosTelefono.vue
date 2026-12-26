<script setup>
/**
 * Tarjeta «Avisos en este teléfono» (SPEC-027, sección 5).
 *
 * Deja que cada persona del personal active, pruebe o apague los avisos de
 * llamados de mesa EN ESTE APARATO. Explica lo que el navegador no explica:
 * en iPhone hay que instalar la app primero, y un permiso negado solo se
 * devuelve desde los ajustes del navegador.
 *
 * Toda la lógica del navegador vive en `src/lib/push.js`; aquí solo se
 * decide qué mostrar y se reacciona a los toques.
 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import * as avisos from "../lib/push";

const info = ref(null); // resultado de avisos.estado()
const ocupado = ref(false);
const mensaje = ref(null); // { tipo: "bien" | "mal", texto }

const fase = computed(() => {
  const e = info.value;
  if (!e) return "cargando";
  if (e.ios && !e.instalada) return "ios-sin-instalar";
  if (!e.soportado) return "no-soportado";
  if (e.servidorActivo === false) return "sin-llaves";
  if (e.permiso === "denied") return "denegado";
  if (e.suscrito) return "activado";
  if (e.servidorActivo === null) return "sin-conexion";
  return "listo";
});

const etiquetaEstado = computed(
  () =>
    ({
      cargando: "Revisando…",
      "ios-sin-instalar": "Falta instalar",
      "no-soportado": "No disponible",
      "sin-llaves": "Sin configurar",
      denegado: "Bloqueados",
      activado: "Activos",
      "sin-conexion": "Sin conexión",
      listo: "Apagados",
    })[fase.value],
);

const estadoBueno = computed(() => fase.value === "activado");

// Instrucciones para devolver el permiso, según dónde se esté.
const pasosPermiso = computed(() => {
  const e = info.value;
  if (e?.ios) {
    return ["Abra Ajustes del iPhone.", "Toque «Notificaciones» y busque «MenúFlow».", "Encienda «Permitir notificaciones»."];
  }
  if (e?.instalada) {
    return [
      "Mantenga presionado el icono de MenúFlow y toque «Información de la app».",
      "Entre a «Notificaciones» y enciéndalas.",
      "Vuelva aquí y toque «Revisar de nuevo».",
    ];
  }
  return [
    "Toque el candado o el icono a la izquierda de la dirección de la página.",
    "Busque «Notificaciones» y elija «Permitir».",
    "Recargue la página.",
  ];
});

async function refrescar() {
  try {
    info.value = await avisos.estado();
  } catch {
    info.value = {
      soportado: avisos.soportado(),
      ios: avisos.esIOS(),
      instalada: avisos.instalada(),
      permiso: avisos.permiso(),
      servidorActivo: null,
      suscrito: false,
    };
  }
}

function textoDeError(e) {
  if (e instanceof avisos.ErrorAvisos) {
    if (e.motivo === "denegado") return "No se dio el permiso. Puede devolverlo desde los ajustes, como se explica arriba.";
    return e.message;
  }
  if (e?.response) return "El servidor no respondió bien. Intente de nuevo en un momento.";
  return "No se pudo completar. Revise la conexión e intente de nuevo.";
}

async function conOcupado(tarea) {
  if (ocupado.value) return;
  ocupado.value = true;
  mensaje.value = null;
  try {
    await tarea();
  } catch (e) {
    mensaje.value = { tipo: "mal", texto: textoDeError(e) };
  } finally {
    ocupado.value = false;
    await refrescar();
  }
}

// Sin `await` antes de `activar()`: el permiso tiene que pedirse dentro del toque.
function activar() {
  return conOcupado(async () => {
    await avisos.activar();
    mensaje.value = { tipo: "bien", texto: "Listo. Le llegarán los llamados de las mesas en este teléfono." };
  });
}

function probar() {
  return conOcupado(async () => {
    const r = await avisos.probar();
    mensaje.value =
      r.enviadas > 0
        ? { tipo: "bien", texto: "Aviso enviado. Debe llegarle en unos segundos." }
        : {
            tipo: "mal",
            texto: "El aviso no salió. Toque «Desactivar» y luego «Activar avisos» otra vez.",
          };
  });
}

function desactivar() {
  return conOcupado(async () => {
    await avisos.desactivar();
    mensaje.value = { tipo: "bien", texto: "Avisos apagados en este teléfono." };
  });
}

// Al volver de los ajustes del teléfono, el permiso pudo haber cambiado.
function alVolver() {
  if (document.visibilityState === "visible") refrescar();
}

onMounted(() => {
  refrescar();
  document.addEventListener("visibilitychange", alVolver);
});
onBeforeUnmount(() => document.removeEventListener("visibilitychange", alVolver));
</script>

<template>
  <section class="avisos rounded-2xl bg-white p-4 text-panel-tinta shadow-[0_1px_2px_rgb(0_0_0/0.06)] sm:p-5" aria-labelledby="avisos-titulo">
    <header class="flex items-center gap-3">
      <span class="grid size-10 shrink-0 place-items-center rounded-xl bg-panel-marca/10 text-panel-marca" aria-hidden="true">
        <!-- Campana -->
        <svg viewBox="0 0 24 24" class="size-5.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
          <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
        </svg>
      </span>
      <div class="min-w-0 flex-1">
        <h2 id="avisos-titulo" class="text-[17px] leading-tight font-semibold tracking-[-0.02em]">Avisos en este teléfono</h2>
        <p class="mt-0.5 text-[13px] text-panel-tinta/60">Cuando una mesa lo llame, aunque la pantalla esté apagada.</p>
      </div>
      <!-- El estado en texto y color, nunca solo color. -->
      <span
        class="shrink-0 rounded-full px-2.5 py-1 text-[12px] font-semibold"
        :class="estadoBueno ? 'bg-panel-marca/10 text-panel-marca' : 'bg-panel-alt text-panel-tinta/70'"
      >
        <span v-if="estadoBueno" aria-hidden="true">● </span>{{ etiquetaEstado }}
      </span>
    </header>

    <div class="mt-4" aria-live="polite">
      <!-- Revisando -->
      <p v-if="fase === 'cargando'" class="text-[15px] text-panel-tinta/60">Revisando este teléfono…</p>

      <!-- iPhone o iPad sin instalar -->
      <template v-else-if="fase === 'ios-sin-instalar'">
        <p class="text-[15px] leading-snug">En iPhone los avisos solo llegan si agrega MenúFlow a la pantalla de inicio. Son tres pasos:</p>
        <ol class="mt-3 divide-y divide-panel-borde/70 overflow-hidden rounded-xl bg-panel">
          <li class="flex min-h-13 items-center gap-3 px-3 py-2.5">
            <span class="paso">1</span>
            <span class="flex-1 text-[15px] leading-snug">Toque <strong class="font-semibold">Compartir</strong> en la barra de Safari.</span>
            <!-- Compartir (cuadro con flecha hacia arriba) -->
            <svg viewBox="0 0 24 24" class="size-6 shrink-0 text-[#007AFF]" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 3v12" /><path d="m8 7 4-4 4 4" /><path d="M8 11H6a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8a1 1 0 0 0-1-1h-2" />
            </svg>
          </li>
          <li class="flex min-h-13 items-center gap-3 px-3 py-2.5">
            <span class="paso">2</span>
            <span class="flex-1 text-[15px] leading-snug">Elija <strong class="font-semibold">«Agregar a pantalla de inicio»</strong>.</span>
            <!-- Cuadro con signo más -->
            <svg viewBox="0 0 24 24" class="size-6 shrink-0 text-panel-tinta/80" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect x="3.5" y="3.5" width="17" height="17" rx="4" /><path d="M12 8v8" /><path d="M8 12h8" />
            </svg>
          </li>
          <li class="flex min-h-13 items-center gap-3 px-3 py-2.5">
            <span class="paso">3</span>
            <span class="flex-1 text-[15px] leading-snug">Abra MenúFlow <strong class="font-semibold">desde el icono</strong> y vuelva aquí.</span>
            <img src="/iconos/icono-192.png" alt="" class="size-7 shrink-0 rounded-[7px]" />
          </li>
        </ol>
      </template>

      <!-- Navegador sin avisos -->
      <p v-else-if="fase === 'no-soportado'" class="text-[15px] leading-snug">
        Este navegador no puede recibir avisos.
        Use Chrome en Android, o Safari en iPhone con la app instalada.
        Si entró por una dirección que empieza con <code class="text-[13px]">http://</code>, abra la que empieza con <code class="text-[13px]">https://</code>.
      </p>

      <!-- Servidor sin llaves -->
      <div v-else-if="fase === 'sin-llaves'" class="rounded-xl bg-panel p-3 text-[15px] leading-snug">
        <p>Los avisos aún no están encendidos en el servidor.</p>
        <p class="mt-1 text-[13px] text-panel-tinta/70">
          Para el administrador: genere las llaves con <code>manage.py generar_llaves_push</code>, póngalas en el
          <code>.env</code> del servidor y reinícielo.
        </p>
      </div>

      <!-- Permiso negado -->
      <template v-else-if="fase === 'denegado'">
        <p class="text-[15px] leading-snug">Este teléfono tiene bloqueados los avisos de MenúFlow. Para volver a permitirlos:</p>
        <ol class="mt-3 divide-y divide-panel-borde/70 overflow-hidden rounded-xl bg-panel">
          <li v-for="(texto, i) in pasosPermiso" :key="i" class="flex min-h-13 items-center gap-3 px-3 py-2.5">
            <span class="paso">{{ i + 1 }}</span>
            <span class="flex-1 text-[15px] leading-snug">{{ texto }}</span>
          </li>
        </ol>
        <button type="button" class="boton boton-secundario mt-3 w-full" :disabled="ocupado" @click="refrescar">Revisar de nuevo</button>
      </template>

      <!-- Sin respuesta del servidor -->
      <template v-else-if="fase === 'sin-conexion'">
        <p class="text-[15px] leading-snug">No se pudo consultar el servidor. Revise la conexión.</p>
        <button type="button" class="boton boton-secundario mt-3 w-full" :disabled="ocupado" @click="refrescar">Intentar de nuevo</button>
      </template>

      <!-- Activados -->
      <div v-else-if="fase === 'activado'" class="flex flex-col gap-2 sm:flex-row">
        <button type="button" class="boton boton-principal flex-1" :disabled="ocupado" :aria-busy="ocupado ? 'true' : undefined" @click="probar">
          {{ ocupado ? "Enviando…" : "Probar aviso" }}
        </button>
        <button type="button" class="boton boton-secundario flex-1" :disabled="ocupado" @click="desactivar">Desactivar</button>
      </div>

      <!-- Listo para activar -->
      <template v-else>
        <p class="text-[15px] leading-snug text-panel-tinta/80">El teléfono le pedirá permiso para mostrar avisos. Toque «Permitir».</p>
        <button type="button" class="boton boton-principal mt-3 w-full" :disabled="ocupado" :aria-busy="ocupado ? 'true' : undefined" @click="activar">
          {{ ocupado ? "Activando…" : "Activar avisos" }}
        </button>
      </template>

      <p
        v-if="mensaje"
        class="mt-3 flex items-start gap-2 text-[14px] leading-snug"
        :class="mensaje.tipo === 'bien' ? 'text-panel-marca' : 'text-alerta'"
        :role="mensaje.tipo === 'mal' ? 'alert' : 'status'"
      >
        <span aria-hidden="true" class="font-bold">{{ mensaje.tipo === "bien" ? "✓" : "!" }}</span>
        <span>{{ mensaje.texto }}</span>
      </p>
    </div>
  </section>
</template>

<style scoped>
/* CSS normal con las variables del tema (Tailwind 4 las publica en :root). */
.paso {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 1.5rem;
  height: 1.5rem;
  border-radius: 9999px;
  background: var(--color-panel-marca);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
}

.boton {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 0 1.25rem;
  border-radius: 0.75rem;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  outline: none;
  /* Respuesta inmediata al presionar (SPEC-027 §7). */
  transition: transform 100ms ease-out;
}
.boton:focus-visible {
  box-shadow: 0 0 0 2px #fff, 0 0 0 4px var(--color-panel-marca);
}
.boton:active:not(:disabled) {
  transform: scale(0.97);
}
.boton:disabled {
  cursor: wait;
  opacity: 0.6;
}
.boton-principal {
  background: var(--color-panel-marca);
  color: #fff;
}
.boton-secundario {
  background: var(--color-panel-alt);
  color: var(--color-panel-tinta);
}

@media (prefers-reduced-motion: reduce) {
  .boton {
    transition: none;
  }
}
</style>

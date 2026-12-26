<script setup>
/**
 * Estaciones de preparación (SPEC-005/007): crear una estación nueva es una
 * fila, no código — esta pantalla es donde esa promesa se cumple para el
 * administrador. Las categorías se asignan a estación desde la sección Menú.
 *
 * SPEC-027: es la sección «Estaciones» de Ajustes.
 */
import { computed, onMounted, ref } from "vue";
import { listarEstaciones, guardarEstacion, eliminarEstacion } from "../../api/estaciones";
import { obtenerConfiguracionPublica } from "../../api/configuracion";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import AjustesAviso from "../../components/ajustes/AjustesAviso.vue";
import { preguntar, useAviso } from "../../lib/ajustes";
import { errorDe } from "../../lib/impresoras";

const estaciones = ref([]);
const cargando = ref(true);
const errorCarga = ref("");
const { mensaje, avisar } = useAviso();
const nuevoNombre = ref("");
// SPEC-023, sección 7: esta pantalla dice en qué modo está el restaurante,
// porque aquí es donde se piensa en las estaciones.
const unificadas = ref(false);
const porDefecto = computed(() => estaciones.value.find((e) => e.por_defecto)?.nombre ?? "la estación por defecto");

async function cargar() {
  try {
    const [lista, configuracion] = await Promise.all([
      listarEstaciones(),
      obtenerConfiguracionPublica().catch(() => ({})),
    ]);
    // `guardado`: el nombre que tiene el servidor, para volver a él si el
    // nuevo no sirve (vacío o repetido).
    estaciones.value = lista.map((e) => ({ ...e, guardado: e.nombre }));
    unificadas.value = configuracion["estaciones-unificadas"] === true;
    errorCarga.value = "";
  } catch (e) {
    if (cargando.value || errorCarga.value) errorCarga.value = errorDe(e, "No se pudieron cargar las estaciones.");
    else avisar(errorDe(e, "No se pudo actualizar la lista."), true);
  } finally {
    cargando.value = false;
  }
}

async function crear() {
  const nombre = nuevoNombre.value.trim();
  if (!nombre) return;
  try {
    await guardarEstacion(null, { nombre, orden: estaciones.value.length });
    nuevoNombre.value = "";
    await cargar();
    avisar(`Estación «${nombre}» creada. Diga en Menú qué se prepara ahí.`);
  } catch (e) {
    avisar(errorDe(e, "No se pudo crear."), true);
  }
}

async function renombrar(est) {
  const nombre = est.nombre.trim();
  if (!nombre || nombre === est.guardado) {
    est.nombre = est.guardado;
    return;
  }
  try {
    await guardarEstacion(est.id, { nombre });
    est.nombre = est.guardado = nombre;
    avisar("Nombre guardado.");
  } catch (e) {
    est.nombre = est.guardado;
    avisar(errorDe(e, "No se pudo cambiar el nombre."), true);
  }
}

/**
 * Solo puede haber UNA por defecto: es a donde caen las categorías sin
 * estación asignada (SPEC-005). Marcar una desmarca la anterior.
 */
async function marcarPorDefecto(est) {
  const anterior = estaciones.value.find((e) => e.por_defecto && e.id !== est.id);
  try {
    if (anterior) await guardarEstacion(anterior.id, { por_defecto: false });
    try {
      await guardarEstacion(est.id, { por_defecto: true });
    } catch (e) {
      // Sin ninguna por defecto, los platos sin estación no llegan a nadie.
      if (anterior) await guardarEstacion(anterior.id, { por_defecto: true }).catch(() => {});
      throw e;
    }
    await cargar();
    avisar(`«${est.nombre}» es ahora la estación por defecto.`);
  } catch (e) {
    await cargar();
    avisar(errorDe(e, "No se pudo cambiar."), true);
  }
}

async function borrar(est) {
  const si = await preguntar({
    titulo: `¿Eliminar la estación «${est.guardado}»?`,
    texto: est.por_defecto
      ? "Es la estación por defecto: lo que no tenga estación asignada pasa a la primera que quede."
      : "Lo que se prepara ahí pasa a la estación por defecto. No se puede deshacer.",
    aceptar: "Eliminar estación", cancelar: "Dejarla",
  });
  if (!si) return;
  try {
    await eliminarEstacion(est.id);
    await cargar();
    avisar(`«${est.nombre}» eliminada.`);
  } catch (e) {
    if (!e.response) return avisar(errorDe(e), true);
    // PROTECT: tiene comandas históricas. El historial no se toca.
    avisar(`«${est.nombre}» tiene comandas registradas y no se puede eliminar. Mueva sus categorías a otra estación.`, true);
  }
}

onMounted(cargar);
</script>

<template>
  <div class="flex flex-col gap-8">
    <AjustesAviso :mensaje="mensaje" />

    <div v-if="cargando" class="flex flex-col gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 2" :key="n" class="h-16 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <div v-else-if="errorCarga" class="rounded-grupo bg-white p-5 shadow-grupo">
      <p role="alert" class="font-bold text-alerta">{{ errorCarga }}</p>
      <button type="button" class="aj-boton-suave mt-3" @click="cargar">Volver a intentar</button>
    </div>

    <template v-else>
      <!-- En qué modo está el restaurante (SPEC-023 §7) -->
      <div class="flex items-start gap-3 rounded-grupo bg-white p-4 shadow-grupo sm:p-5">
        <span class="grid size-[30px] shrink-0 place-items-center rounded-lg bg-[#FFF1D6] text-[#8A5A00]" aria-hidden="true">
          <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 8v.01M11 12h1v5h1M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" /></svg>
        </span>
        <div class="min-w-0 text-[15px] leading-normal">
          <p v-if="unificadas">
            <strong>Estaciones unificadas.</strong> Todo llega a <strong>{{ porDefecto }}</strong>,
            y el tablero de cocina muestra las comandas de todas las estaciones juntas.
          </p>
          <p v-else>
            <strong>Estaciones separadas.</strong> Cada plato llega a la estación de su categoría
            (se asigna en <RouterLink :to="{ name: 'admin-menu' }" class="-my-2 inline-block py-2 font-bold text-panel-marca underline underline-offset-2">Menú</RouterLink>),
            y cada estación ve solo lo suyo.
          </p>
          <p class="mt-1 text-[14px] text-ajustes-texto-3">
            Se cambia en <RouterLink :to="{ name: 'admin-operacion' }" class="-my-2 inline-block py-2 font-bold text-panel-marca underline underline-offset-2">Operación</RouterLink>, con «Unificar estaciones».
          </p>
        </div>
      </div>

      <AjustesGrupo
        titulo="Estaciones de preparación"
        ayuda="La estación por defecto recibe las categorías que no tienen estación asignada. Toque un nombre para cambiarlo."
      >
        <div v-for="e in estaciones" :key="e.id" class="flex min-h-14 items-center gap-1.5 py-2 pr-2 pl-2 sm:gap-3 sm:px-3">
          <input
            v-model="e.nombre" type="text" maxlength="60" @change="renombrar(e)" @keydown.enter="$event.target.blur()"
            :aria-label="`Nombre de la estación ${e.nombre}`"
            class="aj-campo min-w-0 flex-1 border-transparent bg-transparent px-2 text-[16px] font-bold hover:border-ajustes-campo-borde focus:border-panel-marca focus:bg-white"
          />
          <span
            v-if="e.por_defecto"
            class="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-full bg-ajustes-suave px-3 text-[13px] font-bold text-panel-marca"
          >
            <svg class="size-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5L20 7" /></svg>
            Por defecto
          </span>
          <button v-else type="button" class="aj-boton-claro shrink-0 px-2.5 text-[14px] text-panel-marca" @click="marcarPorDefecto(e)">Hacer por defecto</button>
          <button
            type="button" @click="borrar(e)" :aria-label="`Eliminar la estación ${e.nombre}`"
            class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
          >
            <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>
          </button>
        </div>
        <p v-if="!estaciones.length" class="px-5 py-4 text-[15px] text-ajustes-texto-2">Todavía no hay estaciones.</p>
      </AjustesGrupo>

      <form class="flex max-w-xl flex-wrap gap-2" @submit.prevent="crear">
        <label for="nueva-estacion" class="w-full px-1 text-[15px] font-bold">Agregar una estación</label>
        <input
          id="nueva-estacion" v-model="nuevoNombre" type="text" maxlength="60"
          placeholder="Parrilla, Bebidas…" class="aj-campo min-w-0 flex-1 bg-white"
        />
        <button type="submit" class="aj-boton" :disabled="!nuevoNombre.trim()">Agregar</button>
      </form>
    </template>
  </div>
</template>

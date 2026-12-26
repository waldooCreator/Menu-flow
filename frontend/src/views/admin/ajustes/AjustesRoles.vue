<script setup>
/**
 * Roles y permisos (SPEC-027 §2). A la izquierda los roles con cuántos
 * permisos tienen y cuántas personas los usan; a la derecha el rol elegido
 * con su nombre y sus permisos agrupados, cada uno con su interruptor.
 *
 * En el celular las dos partes se apilan: primero la lista, debajo el
 * editor (al elegir un rol se baja hasta él).
 *
 * Lo que se toca queda en borrador hasta «Guardar cambios», como en el resto
 * de Ajustes: apagar un permiso a la vez mientras el mesero está cobrando
 * sería cambiarle la pantalla en la cara. Los roles de fábrica no se
 * renombran ni se borran (el sistema los reconoce por su nombre), pero sus
 * permisos sí se cambian. Las reglas de verdad viven en el backend; aquí se
 * explican antes de que el botón falle.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watchEffect } from "vue";
import { useRouter } from "vue-router";
import {
  borrarRol, catalogoPermisos, guardarRol, listarRoles,
} from "../../../api/administracion";
import AjustesAviso from "../../../components/ajustes/AjustesAviso.vue";
import AjustesBarraGuardar from "../../../components/ajustes/AjustesBarraGuardar.vue";
import AjustesFila from "../../../components/ajustes/AjustesFila.vue";
import AjustesGrupo from "../../../components/ajustes/AjustesGrupo.vue";
import AjustesInterruptor from "../../../components/ajustes/AjustesInterruptor.vue";
import {
  cambiosPorSeccion, preguntar, textoCambios, useAvisoAlSalir,
} from "../../../lib/ajustes";
import { GRUPOS, gruposVisibles } from "../../../lib/navegacion";
import { inicioDe, SIN_PANTALLAS } from "../../../router";
import { useAuthStore } from "../../../stores/auth";

const auth = useAuthStore();
const router = useRouter();

const roles = ref([]);
const catalogo = ref([]);
const cargando = ref(true);
const errorCarga = ref("");
const mensaje = ref(null);

const NUEVO = "nuevo";
const elegidoId = ref(null); // id del rol, o NUEVO mientras se crea uno

const borrador = reactive({ nombre: "", descripcion: "", permisos: [] });
const errores = reactive({ nombre: "", general: "" });
const guardando = ref(false);
const borrando = ref(false);
const resultado = ref(null); // { guardados, fallidos } para la barra

const editor = ref(null);
const campoNombre = ref(null);

const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const nombreDe = (rol) => (rol?.es_sistema ? rol.etiqueta : rol?.nombre) || rol?.nombre || "";

/* --- Carga --------------------------------------------------------------- */

async function cargar() {
  errorCarga.value = "";
  try {
    const [lista, permisos] = await Promise.all([listarRoles(), catalogoPermisos()]);
    roles.value = lista;
    catalogo.value = permisos;
  } catch (e) {
    errorCarga.value = e?.response?.status === 403
      ? "Su usuario no tiene permiso para ver los roles."
      : "No se pudieron cargar los roles. Revise la conexión y vuelva a intentarlo.";
  } finally {
    cargando.value = false;
  }
}

async function reintentar() {
  cargando.value = true;
  await cargar();
  if (roles.value.length && elegidoId.value === null) abrir(roles.value[0].id);
}

onMounted(reintentar);

/* --- El rol elegido y su borrador --------------------------------------- */

const esNuevo = computed(() => elegidoId.value === NUEVO);
const rolElegido = computed(() => roles.value.find((r) => r.id === elegidoId.value) ?? null);
/** Contra qué se comparan los cambios: el rol guardado, o uno vacío si es nuevo. */
const original = computed(() => rolElegido.value ?? { nombre: "", descripcion: "", permisos: [] });

function abrir(id) {
  elegidoId.value = id;
  const r = id === NUEVO ? null : roles.value.find((x) => x.id === id);
  borrador.nombre = r?.nombre ?? "";
  borrador.descripcion = r?.descripcion ?? "";
  borrador.permisos = [...(r?.permisos ?? [])];
  errores.nombre = "";
  errores.general = "";
  resultado.value = null;
}

/**
 * Cuántos cambios hay: el nombre, la descripción y cada permiso encendido
 * o apagado cuentan uno. Un rol nuevo cuenta al menos uno — existe solo en
 * pantalla hasta guardarlo.
 */
const cantidad = computed(() => {
  if (elegidoId.value === null) return 0;
  const o = original.value;
  const antes = new Set(o.permisos);
  const ahora = new Set(borrador.permisos);
  let n = 0;
  if (borrador.nombre.trim() !== (o.nombre ?? "")) n++;
  if (borrador.descripcion.trim() !== (o.descripcion ?? "")) n++;
  for (const c of ahora) if (!antes.has(c)) n++;
  for (const c of antes) if (!ahora.has(c)) n++;
  return esNuevo.value ? Math.max(n, 1) : n;
});

// El punto de «cambios sin guardar» en la columna de secciones, y la
// pregunta al salir de Ajustes con cambios.
watchEffect(() => {
  if (cantidad.value) cambiosPorSeccion.roles = cantidad.value;
  else delete cambiosPorSeccion.roles;
});
onBeforeUnmount(() => delete cambiosPorSeccion.roles);
useAvisoAlSalir("roles", cantidad);

/** Antes de dejar un borrador con cambios, se pregunta. */
async function puedeDejarBorrador() {
  if (!cantidad.value) return true;
  const nombre = esNuevo.value ? "el rol nuevo" : `«${nombreDe(rolElegido.value)}»`;
  return preguntar({
    titulo: "¿Descartar los cambios?",
    texto: `Tiene ${textoCambios(cantidad.value)} en ${nombre}. Si cambia de rol, se pierden.`,
    aceptar: "Descartar cambios",
  });
}

/** En el celular el editor queda debajo de la lista: se baja hasta él. */
async function mostrarEditor() {
  await nextTick();
  if (!window.matchMedia("(max-width: 47.99rem)").matches) return;
  const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  editor.value?.scrollIntoView({ behavior: quieto ? "auto" : "smooth", block: "start" });
}

async function elegir(rol) {
  if (rol.id === elegidoId.value) {
    mostrarEditor();
    return;
  }
  if (!(await puedeDejarBorrador())) return;
  abrir(rol.id);
  mostrarEditor();
}

async function crear() {
  if (esNuevo.value) {
    campoNombre.value?.focus();
    return;
  }
  if (!(await puedeDejarBorrador())) return;
  abrir(NUEVO);
  await mostrarEditor();
  campoNombre.value?.focus({ preventScroll: true });
}

function descartar() {
  if (esNuevo.value) abrir(roles.value[0]?.id ?? null);
  else abrir(elegidoId.value);
}

/* --- Permisos ------------------------------------------------------------ */

/** El catálogo agrupado como viene (Servicio, Caja, Cocina, Administración). */
const gruposCatalogo = computed(() => {
  const mapa = new Map();
  for (const p of catalogo.value) {
    if (!mapa.has(p.grupo)) mapa.set(p.grupo, []);
    mapa.get(p.grupo).push(p);
  }
  return [...mapa].map(([nombre, permisos]) => ({ nombre, permisos }));
});

const tiene = (codigo) => borrador.permisos.includes(codigo);

function poner(codigo, encendido) {
  resultado.value = null;
  errores.general = "";
  const sin = borrador.permisos.filter((c) => c !== codigo);
  borrador.permisos = encendido ? [...sin, codigo] : sin;
}

function encendidosDe(grupo) {
  return grupo.permisos.filter((p) => tiene(p.codigo)).length;
}

/** «Encender todos» / «Apagar todos» de un grupo. */
function alternarGrupo(grupo) {
  const todos = encendidosDe(grupo) === grupo.permisos.length;
  for (const p of grupo.permisos) poner(p.codigo, !todos);
}

/* --- Qué verá quien tenga el rol ---------------------------------------- */

/** Las entradas de la barra lateral que este borrador abre. */
const destinos = computed(() => gruposVisibles(borrador.permisos).flatMap((g) => g.destinos));
const pantallaDeEntrada = computed(() => {
  const ruta = inicioDe(borrador.permisos);
  if (ruta === SIN_PANTALLAS) return null;
  return GRUPOS.flatMap((g) => g.destinos).find((d) => d.ruta === ruta)?.texto ?? null;
});
const resumen = computed(() => {
  const n = destinos.value.length;
  if (!n) return "Quien tenga este rol no verá ninguna pantalla: al entrar se le pedirá hablar con el administrador.";
  if (n === 1) return "Quien tenga este rol verá una sola cosa en su menú.";
  return `Quien tenga este rol verá ${n} cosas en su menú.`;
});

/* --- Guardar ------------------------------------------------------------- */

function leerError(e) {
  const datos = e?.response?.data;
  if (e?.response?.status === 403) return { nombre: "", general: "Su usuario no tiene permiso para cambiar roles." };
  if (datos && typeof datos === "object") {
    const primero = (v) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : "");
    return {
      nombre: primero(datos.nombre),
      general: primero(datos.detalle) || primero(datos.permisos) || primero(datos.descripcion)
        || (datos.nombre ? "" : primero(Object.values(datos)[0])),
    };
  }
  return { nombre: "", general: "No se pudo guardar. Revise la conexión e intente de nuevo." };
}

/**
 * Tras guardar o borrar se vuelve a pedir el perfil: si quien edita cambió
 * su propio rol, la barra lateral se pone al día — y si se quitó «Personal,
 * roles y permisos», sale de aquí a su pantalla de entrada.
 */
async function alDiaConMiRol() {
  try {
    await auth.refrescarPerfil();
  } catch {
    return;
  }
  if (!auth.puede("admin.personal")) router.replace({ name: inicioDe(auth.permisos) });
}

async function guardar() {
  if (guardando.value || !cantidad.value) return;
  errores.nombre = "";
  errores.general = "";
  const sistema = rolElegido.value?.es_sistema;
  if (!sistema && !borrador.nombre.trim()) {
    errores.nombre = "Escriba un nombre para el rol.";
    resultado.value = { guardados: 0, fallidos: 1 };
    campoNombre.value?.focus();
    return;
  }
  guardando.value = true;
  resultado.value = null;
  const datos = { descripcion: borrador.descripcion.trim(), permisos: borrador.permisos };
  // Un rol de fábrica no se renombra: ni se manda el nombre.
  if (!sistema) datos.nombre = borrador.nombre.trim();
  try {
    const guardado = await guardarRol(esNuevo.value ? null : elegidoId.value, datos);
    await cargar();
    abrir(guardado.id);
    resultado.value = { guardados: 1, fallidos: 0 };
    setTimeout(() => {
      if (resultado.value && !resultado.value.fallidos && !cantidad.value) resultado.value = null;
    }, 2600);
    alDiaConMiRol();
  } catch (e) {
    Object.assign(errores, leerError(e));
    resultado.value = { guardados: 0, fallidos: 1 };
  } finally {
    guardando.value = false;
  }
}

/* --- Borrar -------------------------------------------------------------- */

/** Por qué no se puede borrar este rol, en palabras; vacío si se puede. */
const motivoNoBorrar = computed(() => {
  const r = rolElegido.value;
  if (!r) return "";
  if (r.es_sistema) return "Es un rol de fábrica: no se borra, pero puede cambiarle los permisos.";
  if (r.usuarios) {
    return `Lo ${r.usuarios === 1 ? "tiene 1 persona" : `tienen ${r.usuarios} personas`}: cámbieles el rol en Personal antes de borrarlo.`;
  }
  return "";
});

async function borrar() {
  const r = rolElegido.value;
  if (!r || motivoNoBorrar.value || borrando.value) return;
  const si = await preguntar({
    titulo: `¿Borrar el rol «${nombreDe(r)}»?`,
    texto: "Nadie lo tiene asignado, así que nadie pierde nada. No se puede deshacer.",
    aceptar: "Borrar rol",
    cancelar: "Conservarlo",
  });
  if (!si) return;
  borrando.value = true;
  errores.general = "";
  try {
    await borrarRol(r.id);
    await cargar();
    abrir(roles.value[0]?.id ?? null);
    avisar(`Rol «${nombreDe(r)}» borrado`);
    alDiaConMiRol();
  } catch (e) {
    errores.general = leerError(e).general || "No se pudo borrar el rol.";
  } finally {
    borrando.value = false;
  }
}

function avisar(texto, error = false) {
  mensaje.value = { texto, error };
  setTimeout(() => (mensaje.value = null), 3500);
}

const detalleDe = (r) => [
  plural(r.permisos.length, "permiso", "permisos"),
  plural(r.usuarios ?? 0, "persona", "personas"),
  ...(r.es_sistema ? [] : ["a la medida"]),
].join(" · ");
</script>

<template>
  <div class="@container">
    <AjustesAviso :mensaje="mensaje" />

    <div v-if="cargando" class="flex flex-col gap-6 @2xl:flex-row" aria-busy="true" aria-label="Cargando">
      <div class="h-64 animate-pulse rounded-grupo bg-white/70 shadow-grupo @2xl:w-[16rem]" />
      <div class="h-96 flex-1 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <div v-else-if="errorCarga" role="alert" class="flex flex-col items-start gap-3 rounded-grupo bg-white p-5 shadow-grupo">
      <p class="text-[15px] font-bold text-alerta">{{ errorCarga }}</p>
      <button type="button" class="aj-boton-suave" @click="reintentar">Intentar de nuevo</button>
    </div>

    <div v-else class="flex flex-col gap-6 @2xl:flex-row @2xl:items-start">
      <!-- ===== Lista de roles ===== -->
      <div class="flex min-w-0 flex-col gap-2.5 @2xl:sticky @2xl:top-[calc(var(--aj-cabecera,4.5rem)+1.75rem)] @2xl:w-[16rem] @2xl:shrink-0">
        <h3 class="px-1 text-[13px] font-extrabold tracking-[0.06em] text-ajustes-texto-3 uppercase">Roles</h3>
        <ul class="divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
          <li v-for="r in roles" :key="r.id">
            <button
              type="button"
              class="aj-pulsa flex min-h-[3.25rem] w-full items-center gap-3 px-4 py-2.5 text-left"
              :class="elegidoId === r.id ? 'bg-panel-marca text-white' : 'hover:bg-black/[0.03]'"
              :aria-current="elegidoId === r.id ? 'true' : undefined"
              @click="elegir(r)"
            >
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[16px] font-extrabold">{{ nombreDe(r) }}</span>
                <span class="block text-[13px] font-semibold" :class="elegidoId === r.id ? 'text-white/80' : 'text-ajustes-texto-3'">{{ detalleDe(r) }}</span>
              </span>
              <span
                v-if="elegidoId === r.id && cantidad"
                class="size-2 shrink-0 rounded-full bg-white"
                :title="textoCambios(cantidad)"
              ><span class="sr-only">{{ textoCambios(cantidad) }}</span></span>
              <svg class="size-4 shrink-0" :class="elegidoId === r.id ? 'text-white/80' : 'text-ajustes-texto-3'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
            </button>
          </li>
          <li v-if="esNuevo">
            <button
              type="button" aria-current="true"
              class="aj-pulsa flex min-h-[3.25rem] w-full items-center gap-3 bg-panel-marca px-4 py-2.5 text-left text-white"
              @click="mostrarEditor"
            >
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[16px] font-extrabold">{{ borrador.nombre.trim() || "Rol nuevo" }}</span>
                <span class="block text-[13px] font-semibold text-white/80">Sin guardar · {{ plural(borrador.permisos.length, "permiso", "permisos") }}</span>
              </span>
              <span class="size-2 shrink-0 rounded-full bg-white" aria-hidden="true" />
            </button>
          </li>
        </ul>
        <button type="button" class="aj-boton-punteado min-h-12 w-full" @click="crear">+ Crear rol</button>
      </div>

      <!-- ===== Editor del rol elegido ===== -->
      <div
        v-if="elegidoId !== null"
        ref="editor"
        :key="elegidoId"
        role="region"
        :aria-label="esNuevo ? 'Rol nuevo' : `Rol ${nombreDe(rolElegido)}`"
        class="aj-entra flex min-w-0 flex-1 scroll-mt-24 flex-col gap-7"
      >
        <AjustesGrupo :titulo="esNuevo ? 'Rol nuevo' : nombreDe(rolElegido)">
          <AjustesFila
            v-if="rolElegido?.es_sistema"
            etiqueta="Nombre del rol"
            ayuda="Rol de fábrica: el sistema lo reconoce por su nombre, así que no se renombra. Sus permisos sí se pueden cambiar."
          >
            <p class="flex min-h-11 flex-wrap items-center gap-2 text-[17px] font-extrabold">
              {{ rolElegido.etiqueta }}
              <span class="rounded-full bg-ajustes-chip px-2.5 py-0.5 text-[12px] font-bold tracking-[0.04em] text-ajustes-texto-2 uppercase">De fábrica</span>
            </p>
          </AjustesFila>
          <AjustesFila
            v-else
            etiqueta="Nombre del rol" para="rol-nombre"
            ayuda="Corto y claro, como lo dicen en el local: «Solo salón», «Barista»."
            :error="errores.nombre"
          >
            <template #default="{ describe, invalido }">
              <input
                id="rol-nombre" ref="campoNombre"
                v-model="borrador.nombre" type="text" maxlength="150" autocomplete="off"
                placeholder="p. ej. Solo salón"
                class="aj-campo font-bold"
                :aria-describedby="describe" :aria-invalid="invalido ? 'true' : undefined"
                @input="errores.nombre = ''; resultado = null"
              />
            </template>
          </AjustesFila>
          <AjustesFila
            etiqueta="Descripción" para="rol-descripcion"
            ayuda="Para qué sirve, en una frase. Solo la ve quien administra."
          >
            <template #default="{ describe }">
              <textarea
                id="rol-descripcion" v-model="borrador.descripcion" rows="2" maxlength="300"
                placeholder="p. ej. Atiende el salón pero no cobra"
                class="aj-campo"
                :aria-describedby="describe"
                @input="resultado = null"
              />
            </template>
          </AjustesFila>
        </AjustesGrupo>

        <!-- Qué verá: lo que de verdad le importa a quien arma el rol. -->
        <div class="flex items-start gap-3.5 rounded-grupo bg-ajustes-suave px-4 py-4 sm:px-5" aria-live="polite">
          <span class="grid size-9 shrink-0 place-items-center rounded-xl bg-white text-panel-marca" aria-hidden="true">
            <svg class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z" /></svg>
          </span>
          <div class="min-w-0 flex-1">
            <p class="text-[15px] leading-snug font-bold">{{ resumen }}</p>
            <p v-if="pantallaDeEntrada" class="mt-1 text-[14px] leading-snug text-ajustes-texto-2">
              Al entrar, abre <strong>{{ pantallaDeEntrada }}</strong>.
            </p>
            <ul v-if="destinos.length" class="mt-2.5 flex flex-wrap gap-1.5" aria-label="Lo que verá en su menú">
              <li v-for="d in destinos" :key="d.ruta" class="rounded-full bg-white px-3 py-1 text-[13px] font-bold text-panel-marca">{{ d.texto }}</li>
            </ul>
          </div>
        </div>

        <!-- Un error que no es de un campo (el último administrador, un rol
             con personas…): en palabras y a la vista, no solo en la barra. -->
        <p
          v-if="errores.general" role="alert"
          class="flex items-start gap-2 rounded-grupo bg-white px-4 py-3.5 text-[15px] leading-snug font-bold text-alerta shadow-grupo"
        >
          <svg class="mt-0.5 size-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 8v5M12 16.5h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" /></svg>
          <span>{{ errores.general }}</span>
        </p>

        <AjustesGrupo
          v-for="g in gruposCatalogo" :key="g.nombre"
          :titulo="g.nombre"
          :ayuda="`${encendidosDe(g)} de ${g.permisos.length} encendidos`"
        >
          <template #accion>
            <button type="button" class="aj-boton-claro min-h-11 px-3 text-[14px] text-panel-marca" @click="alternarGrupo(g)">
              {{ encendidosDe(g) === g.permisos.length ? "Apagar todos" : "Encender todos" }}
              <span class="sr-only">de {{ g.nombre }}</span>
            </button>
          </template>
          <AjustesFila
            v-for="p in g.permisos" :key="p.codigo"
            :etiqueta="p.nombre" :ayuda="p.explicacion" en-linea
          >
            <template #default="{ describe }">
              <AjustesInterruptor
                :model-value="tiene(p.codigo)"
                :etiqueta="p.nombre"
                :aria-describedby="describe"
                @update:model-value="poner(p.codigo, $event)"
              />
            </template>
          </AjustesFila>
        </AjustesGrupo>

        <!-- Borrar: solo un rol a la medida y sin personas. Deshabilitado,
             pero diciendo por qué, en vez de esconderlo. -->
        <AjustesGrupo v-if="rolElegido" titulo="Borrar este rol">
          <div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-3.5 sm:px-5">
            <p id="rol-motivo-borrar" class="min-w-0 flex-1 basis-60 text-[14px] leading-snug text-ajustes-texto-2">
              {{ motivoNoBorrar || "Nadie tiene este rol. Si ya no lo usa, puede borrarlo." }}
              <RouterLink
                v-if="!rolElegido.es_sistema && rolElegido.usuarios"
                :to="{ name: 'admin-personal' }"
                class="inline-flex min-h-11 items-center font-bold text-panel-marca underline underline-offset-2"
              >Ir a Personal</RouterLink>
            </p>
            <button
              type="button"
              class="aj-boton-claro min-h-11 px-4 text-alerta"
              :disabled="!!motivoNoBorrar || borrando"
              aria-describedby="rol-motivo-borrar"
              @click="borrar"
            >{{ borrando ? "Borrando…" : "Borrar rol" }}</button>
          </div>
        </AjustesGrupo>

        <AjustesBarraGuardar
          :cantidad="cantidad" :guardando="guardando" :resultado="resultado"
          texto-guardado="Quien tenga este rol lo nota al cambiar de pantalla."
          @guardar="guardar" @descartar="descartar"
        />
      </div>
    </div>
  </div>
</template>

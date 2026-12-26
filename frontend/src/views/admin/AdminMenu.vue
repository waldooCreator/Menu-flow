<script setup>
/**
 * CRUD del menú desde el panel (SPEC-007). Hasta hoy, agregar un plato
 * exigía la terminal del servidor — la diferencia entre un demo y un
 * producto que un restaurante pueda operar solo.
 *
 * La foto se sube desde aquí mismo (multipart); el precio se guarda en la
 * unidad menor sin decimales, como manda el modelo.
 *
 * SPEC-027: es la sección «Menú» de Ajustes; cada categoría es un grupo y
 * el formulario del plato, una hoja que sube desde abajo en el celular.
 */
import { computed, onMounted, ref } from "vue";
import {
  listarCategorias, listarPlatosPanel, guardarPlato, eliminarPlato,
  guardarCategoria, eliminarCategoria,
} from "../../api/menu";
import {
  listarObservaciones, crearObservacion, borrarObservacion,
} from "../../api/menu";
import { listarEstaciones } from "../../api/estaciones";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import AjustesAviso from "../../components/ajustes/AjustesAviso.vue";
import AjustesInterruptor from "../../components/ajustes/AjustesInterruptor.vue";
import { formatearMoneda } from "../../lib/tema";
import {
  DIAS_SEMANA, ESTADOS_PROMOCION, esPromocion, resumenVigencia,
} from "../../lib/promociones";

const categorias = ref([]);
const platos = ref([]);
const estaciones = ref([]);
const cargando = ref(true);
const mensaje = ref(null);

// Formularios
const editando = ref(null);   // plato en edición (copia) o null
const fotoNueva = ref(null);  // File pendiente de subir
const nuevaCategoria = ref("");

/**
 * Observaciones propias del plato en edición (SPEC-003). Solo las suyas: las
 * generales se ven en Ajustes › Cobro y pagos y aplican a todo, así que repetirlas
 * aquí solo confundiría sobre cuál se está tocando.
 *
 * Se guardan al instante, no con el botón «Guardar» del plato: son filas
 * aparte, y esperar al guardado obligaría a inventar un carrito de cambios
 * para algo que es agregar y quitar etiquetas.
 */
const observacionesPlato = ref([]);
const nuevaObservacion = ref("");

async function cargarObservacionesDe(platoId) {
  observacionesPlato.value = platoId
    ? await listarObservaciones({ platoId })
    : [];
}

async function agregarObservacionPlato() {
  const texto = nuevaObservacion.value.trim();
  if (!texto || !editando.value?.id) return;
  try {
    await crearObservacion(texto, { platoId: editando.value.id });
    nuevaObservacion.value = "";
    await cargarObservacionesDe(editando.value.id);
  } catch (e) {
    avisar(e.response?.data?.texto?.[0] || "Ese plato ya tiene esa etiqueta.", true);
  }
}

async function quitarObservacionPlato(obs) {
  await borrarObservacion(obs.id);
  await cargarObservacionesDe(editando.value.id);
}

/**
 * Observaciones POR CATEGORÍA (SPEC-003, nivel intermedio, 2026-09-03): ni
 * tan anchas como una general ni tan angostas como una de un solo plato —
 * "término medio" en Del Asador, "sin hielo" en Bebidas, para toda la
 * sección de una vez.
 *
 * Se cargan solo de la categoría que el administrador abre, no de todas: la
 * mayoría de las veces no se está tocando ninguna, y cargar N categorías de
 * una sería trabajo desperdiciado.
 */
const categoriaAbierta = ref(null); // id de la categoría con el panel abierto
const observacionesCategoria = ref([]);
const nuevaObservacionCategoria = ref("");

async function alternarObservacionesCategoria(cat) {
  if (categoriaAbierta.value === cat.id) {
    categoriaAbierta.value = null;
    return;
  }
  categoriaAbierta.value = cat.id;
  nuevaObservacionCategoria.value = "";
  observacionesCategoria.value = await listarObservaciones({ categoriaId: cat.id });
}

async function agregarObservacionCategoria(cat) {
  const texto = nuevaObservacionCategoria.value.trim();
  if (!texto) return;
  try {
    await crearObservacion(texto, { categoriaId: cat.id });
    nuevaObservacionCategoria.value = "";
    observacionesCategoria.value = await listarObservaciones({ categoriaId: cat.id });
  } catch (e) {
    avisar(e.response?.data?.texto?.[0] || "Esa categoría ya tiene esa etiqueta.", true);
  }
}

async function quitarObservacionCategoria(obs, cat) {
  await borrarObservacion(obs.id);
  observacionesCategoria.value = await listarObservaciones({ categoriaId: cat.id });
}

const platosPorCategoria = computed(() => {
  const mapa = new Map(categorias.value.map((c) => [c.id, []]));
  for (const p of platos.value) mapa.get(p.categoria_id)?.push(p);
  return mapa;
});

// SPEC-023: las promociones no pertenecen a ninguna categoría.
const promociones = computed(() => platos.value.filter(esPromocion));

/** Primer mensaje legible de una respuesta de error de la API. */
function primerError(datos) {
  if (!datos) return "No se pudo guardar.";
  if (typeof datos === "string") return datos;
  if (datos.detalle) return datos.detalle;
  const primero = Object.values(datos)[0];
  return Array.isArray(primero) ? String(primero[0]) : String(primero);
}

function avisar(texto, error = false) {
  mensaje.value = { texto, error };
  setTimeout(() => (mensaje.value = null), 3000);
}

async function cargar() {
  [categorias.value, platos.value, estaciones.value] = await Promise.all([
    listarCategorias(), listarPlatosPanel(), listarEstaciones(),
  ]);
  cargando.value = false;
}

/* --- Categorías ---------------------------------------------------------- */

async function crearCategoria() {
  const nombre = nuevaCategoria.value.trim();
  if (!nombre) return;
  try {
    await guardarCategoria(null, { nombre, orden: categorias.value.length });
    nuevaCategoria.value = "";
    await cargar();
    avisar(`Categoría «${nombre}» creada`);
  } catch (e) {
    avisar(e.response?.data?.nombre?.[0] || "No se pudo crear la categoría.", true);
  }
}

async function moverCategoria(cat, estacionId) {
  // La base del ruteo (SPEC-005): mover una categoría de cocina a bar es
  // este cambio, nada más. El siguiente pedido ya sale ruteado distinto.
  await guardarCategoria(cat.id, { estacion: estacionId || null });
  avisar(`«${cat.nombre}» ahora va a ${estaciones.value.find((e) => e.id === estacionId)?.nombre || "la estación por defecto"}`);
}

async function borrarCategoria(cat) {
  if (cat.cantidad_platos > 0) {
    avisar("Primero mueve o elimina sus platos.", true);
    return;
  }
  try {
    await eliminarCategoria(cat.id);
    await cargar();
    avisar(`Categoría «${cat.nombre}» eliminada`);
  } catch {
    avisar("No se pudo eliminar.", true);
  }
}

/* --- Platos -------------------------------------------------------------- */

/** Lo que comparten un plato y una promoción al abrir el formulario. */
function formularioVacio(tipo, categoriaId) {
  return {
    id: null, tipo, categoria: categoriaId ?? categorias.value[0]?.id ?? null,
    nombre: "", descripcion: "", precio: null, disponible: true, alergenos: "", estadisticas: [],
    // Promoción (SPEC-023). Arranca hoy, todos los días, todo el día.
    activa: true,
    vigente_desde: new Date().toLocaleDateString("en-CA"),
    vigente_hasta: "",
    dias_semana: [0, 1, 2, 3, 4, 5, 6],
    hora_inicio: "", hora_fin: "",
    componentes: [{ cantidad: 1, nombre: "", especificacion: "" }],
  };
}

function nuevoPlato(categoriaId) {
  editando.value = formularioVacio("plato", categoriaId);
  fotoNueva.value = null;
  observacionesPlato.value = [];
  nuevaObservacion.value = "";
}

function nuevaPromocion() {
  nuevoPlato(null);
  editando.value.tipo = "promocion";
}

function editarPlato(p) {
  editando.value = {
    ...formularioVacio(p.tipo, p.categoria_id),
    id: p.id, nombre: p.nombre,
    descripcion: p.descripcion, precio: p.precio,
    disponible: p.disponible, alergenos: p.alergenos,
    estadisticas: (p.estadisticas ?? []).map((dato) => [dato[0], dato[1]]),
  };
  if (esPromocion(p)) {
    Object.assign(editando.value, {
      activa: p.activa,
      vigente_desde: p.vigente_desde ?? "",
      vigente_hasta: p.vigente_hasta ?? "",
      dias_semana: [...(p.dias_semana ?? [])],
      hora_inicio: p.hora_inicio?.slice(0, 5) ?? "",
      hora_fin: p.hora_fin?.slice(0, 5) ?? "",
      componentes: (p.componentes ?? []).map(({ cantidad, nombre, especificacion }) => (
        { cantidad, nombre, especificacion }
      )),
    });
  }
  fotoNueva.value = null;
  nuevaObservacion.value = "";
  cargarObservacionesDe(p.id);
}

/* --- Componentes y vigencia de una promoción (SPEC-023) ------------------ */

function agregarComponente() {
  editando.value.componentes.push({ cantidad: 1, nombre: "", especificacion: "" });
}

function quitarComponente(indice) {
  editando.value.componentes.splice(indice, 1);
}

function moverComponente(indice, paso) {
  const lista = editando.value.componentes;
  const destino = indice + paso;
  if (destino < 0 || destino >= lista.length) return;
  [lista[indice], lista[destino]] = [lista[destino], lista[indice]];
}

function alternarDia(dia) {
  const dias = editando.value.dias_semana;
  const i = dias.indexOf(dia);
  if (i === -1) dias.push(dia);
  else dias.splice(i, 1);
  dias.sort((a, b) => a - b);
}

/** Qué le falta a la promo, en palabras, antes de mandarla al servidor. */
function faltaEnPromocion(e) {
  const componentes = e.componentes.filter((c) => c.nombre.trim());
  if (!componentes.length) return "La promoción necesita al menos un componente con nombre.";
  if (componentes.some((c) => !c.cantidad || c.cantidad < 1)) return "Cada componente necesita una cantidad de 1 o más.";
  if (!e.vigente_desde) return "Indica desde qué día vale la promoción.";
  if (e.vigente_hasta && e.vigente_hasta < e.vigente_desde) return "La fecha de fin no puede ser antes de la de inicio.";
  if (!e.dias_semana.length) return "Elige al menos un día de la semana.";
  if (Boolean(e.hora_inicio) !== Boolean(e.hora_fin)) return "Indica las dos horas de la franja, o ninguna.";
  return null;
}

function agregarEstadistica() {
  editando.value.estadisticas.push(["", ""]);
}

function quitarEstadistica(indice) {
  editando.value.estadisticas.splice(indice, 1);
}

async function guardar() {
  const e = editando.value;
  const promo = e.tipo === "promocion";
  if (!e.nombre.trim() || !e.precio || e.precio < 0) {
    avisar(promo ? "La promoción necesita nombre y precio." : "El plato necesita nombre y precio.", true);
    return;
  }
  const falta = promo ? faltaEnPromocion(e) : null;
  if (falta) {
    avisar(falta, true);
    return;
  }

  const datos = {
    nombre: e.nombre.trim(),
    descripcion: e.descripcion, precio: e.precio,
    disponible: e.disponible, alergenos: e.alergenos,
    estadisticas: e.estadisticas.filter(([valor, etiqueta]) => String(valor).trim() && String(etiqueta).trim()),
  };
  if (!e.id) datos.tipo = e.tipo;
  if (promo) {
    Object.assign(datos, {
      activa: e.activa,
      vigente_desde: e.vigente_desde,
      vigente_hasta: e.vigente_hasta || null,
      dias_semana: e.dias_semana,
      hora_inicio: e.hora_inicio || null,
      hora_fin: e.hora_fin || null,
      componentes: e.componentes
        .filter((c) => c.nombre.trim())
        .map((c) => ({ cantidad: c.cantidad, nombre: c.nombre.trim(), especificacion: c.especificacion.trim() })),
    });
  } else {
    datos.categoria = e.categoria;
  }

  try {
    await guardarPlato(e.id, datos, fotoNueva.value);
    avisar(e.id ? `«${e.nombre}» actualizado` : `«${e.nombre}» ${promo ? "creada" : "agregado al menú"}`);
    editando.value = null;
    await cargar();
  } catch (err) {
    avisar(primerError(err.response?.data), true);
  }
}

/** Encender o apagar una promoción sin abrir el formulario (SPEC-023). */
async function alternarActiva(p) {
  try {
    const actualizado = await guardarPlato(p.id, { activa: !p.activa });
    Object.assign(p, actualizado);
    await cargar();
    avisar(p.activa ? `«${p.nombre}» encendida` : `«${p.nombre}» apagada`);
  } catch (err) {
    avisar(primerError(err.response?.data), true);
  }
}

/**
 * Disponible/agotado en un toque, sin abrir el formulario: es el cambio
 * más frecuente del servicio (se acabó algo a mitad de noche).
 */
async function alternarDisponible(p) {
  p.disponible = !p.disponible;
  try {
    await guardarPlato(p.id, { disponible: p.disponible });
    avisar(p.disponible ? `«${p.nombre}» disponible` : `«${p.nombre}» agotado`);
  } catch {
    p.disponible = !p.disponible;
    avisar("No se pudo cambiar.", true);
  }
}

async function borrarPlato(p) {
  // Un plato con ventas está protegido por la base (PROTECT): el historial
  // congelado lo referencia. El error se muestra, no se esquiva.
  try {
    await eliminarPlato(p.id);
    await cargar();
    avisar(`«${p.nombre}» eliminado`);
  } catch (err) {
    avisar(err.response?.data?.detalle || `«${p.nombre}» tiene ventas registradas: márcalo agotado en su lugar.`, true);
  }
}

const moneda = { format: formatearMoneda };

onMounted(cargar);
</script>

<template>
  <div class="flex flex-col gap-8">
    <AjustesAviso :mensaje="mensaje" />

    <div v-if="cargando" class="flex flex-col gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 3" :key="n" class="h-24 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <template v-else>
      <!-- ===== Promociones (SPEC-023) ===== -->
      <AjustesGrupo
        titulo="Promociones"
        ayuda="Van de primeras en el menú del cliente, y enteras a la estación por defecto."
      >
        <template #accion>
          <button type="button" class="aj-boton-suave" @click="nuevaPromocion">+ Promoción</button>
        </template>

        <div v-for="p in promociones" :key="p.id" class="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 sm:px-5">
          <img v-if="p.foto" :src="p.foto" alt="" class="h-12 w-16 shrink-0 rounded-[10px] object-cover" />
          <div v-else class="h-12 w-16 shrink-0 rounded-[10px] bg-ajustes-chip" aria-hidden="true" />

          <div class="min-w-0 flex-1 basis-[calc(100%-5rem)] sm:basis-auto">
            <p class="flex flex-wrap items-center gap-2 text-[15px] leading-snug font-bold">
              {{ p.nombre }}
              <span
                class="rounded-full px-2.5 py-0.5 text-[11px] font-bold tracking-wide uppercase"
                :class="ESTADOS_PROMOCION[p.estado_promocion]?.clase"
              >{{ ESTADOS_PROMOCION[p.estado_promocion]?.texto }}</span>
            </p>
            <p class="text-[13px] text-ajustes-texto-3">{{ moneda.format(p.precio) }} · {{ resumenVigencia(p) }}</p>
          </div>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              type="button" @click="alternarActiva(p)"
              class="aj-chip text-[13px] font-bold"
              :class="p.activa ? 'bg-emerald-50! text-emerald-800' : 'bg-ajustes-chip! text-ajustes-texto-2'"
            >{{ p.activa ? "Encendida" : "Apagada" }}</button>
            <button
              type="button" @click="alternarDisponible(p)"
              class="aj-chip text-[13px] font-bold"
              :class="p.disponible ? 'bg-emerald-50! text-emerald-800' : 'bg-alerta/10! text-alerta'"
            >{{ p.disponible ? "Disponible" : "Agotada" }}</button>
            <button type="button" class="aj-boton-claro px-3.5" @click="editarPlato(p)">Editar</button>
            <button
              type="button" @click="borrarPlato(p)" :aria-label="`Eliminar la promoción ${p.nombre}`"
              class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
            >
              <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>
            </button>
          </div>
        </div>

        <p v-if="!promociones.length" class="px-5 py-4 text-[15px] text-ajustes-texto-2">
          Sin promociones. Una promoción es un combo con precio propio y tiempo limitado.
        </p>
      </AjustesGrupo>

      <!-- ===== Una categoría por grupo ===== -->
      <AjustesGrupo v-for="cat in categorias" :key="cat.id" :titulo="cat.nombre">
        <template #accion>
          <div class="flex flex-wrap items-center gap-2">
            <!-- A qué estación va lo de esta categoría (base del ruteo) -->
            <select
              :value="cat.estacion" @change="moverCategoria(cat, Number($event.target.value) || null)"
              :aria-label="`Estación de ${cat.nombre}`"
              class="aj-campo w-auto max-w-[13rem] bg-white py-0 text-[14px] font-semibold"
            >
              <option :value="null">Estación por defecto</option>
              <option v-for="e in estaciones" :key="e.id" :value="e.id">→ {{ e.nombre }}</option>
            </select>
            <button
              type="button" @click="alternarObservacionesCategoria(cat)"
              :aria-expanded="categoriaAbierta === cat.id"
              class="aj-boton-claro px-3.5"
              :class="{ 'bg-ajustes-suave! text-panel-marca': categoriaAbierta === cat.id }"
            >Observaciones</button>
            <button type="button" class="aj-boton-suave px-4" @click="nuevoPlato(cat.id)">+ Plato</button>
            <button
              v-if="cat.cantidad_platos === 0" type="button" @click="borrarCategoria(cat)"
              class="aj-boton-claro px-3 text-alerta"
            >Eliminar</button>
          </div>
        </template>

        <!-- Observaciones de TODA la sección (SPEC-003, nivel intermedio):
             se suman a las generales en cada plato de aquí adentro. -->
        <div v-if="categoriaAbierta === cat.id" class="bg-ajustes-campo px-4 py-4 sm:px-5">
          <p class="mb-3 text-[14px] text-ajustes-texto-2">
            Se suman a las generales en <strong>todos los platos de «{{ cat.nombre }}»</strong>,
            sin tocar las demás secciones.
          </p>
          <div v-if="observacionesCategoria.length" class="mb-3 flex flex-wrap gap-2">
            <span v-for="o in observacionesCategoria" :key="o.id" class="aj-chip cursor-default! pr-0">
              {{ o.texto }}
              <button
                type="button" @click="quitarObservacionCategoria(o, cat)" :aria-label="`Quitar «${o.texto}»`"
                class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
              >×</button>
            </span>
          </div>
          <form class="flex max-w-lg gap-2" @submit.prevent="agregarObservacionCategoria(cat)">
            <input
              v-model="nuevaObservacionCategoria" type="text" maxlength="60"
              :aria-label="`Nueva observación para ${cat.nombre}`"
              placeholder="término medio, sin hielo…" class="aj-campo min-w-0 flex-1 bg-white"
            />
            <button type="submit" class="aj-boton-suave">Agregar</button>
          </form>
        </div>

        <div
          v-for="p in platosPorCategoria.get(cat.id)" :key="p.id"
          class="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 sm:px-5"
        >
          <img v-if="p.foto" :src="p.foto" alt="" class="h-12 w-16 shrink-0 rounded-[10px] object-cover" :class="{ 'opacity-50': !p.disponible }" />
          <div v-else class="h-12 w-16 shrink-0 rounded-[10px] bg-ajustes-chip" aria-hidden="true" />

          <!-- En el celular el nombre toma la línea (menos la miniatura) y
               las acciones bajan (SPEC-022 B1) -->
          <div class="min-w-0 flex-1 basis-[calc(100%-5rem)] sm:basis-auto">
            <p class="text-[15px] leading-snug font-bold" :class="{ 'text-ajustes-texto-3': !p.disponible }">{{ p.nombre }}</p>
            <p class="text-[13px] text-ajustes-texto-3">{{ moneda.format(p.precio) }}</p>
          </div>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              type="button" @click="alternarDisponible(p)"
              class="aj-chip text-[13px] font-bold"
              :class="p.disponible ? 'bg-emerald-50! text-emerald-800' : 'bg-alerta/10! text-alerta'"
            >{{ p.disponible ? "Disponible" : "Agotado" }}</button>
            <button type="button" class="aj-boton-claro px-3.5" @click="editarPlato(p)">Editar</button>
            <button
              type="button" @click="borrarPlato(p)" :aria-label="`Eliminar el plato ${p.nombre}`"
              class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
            >
              <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>
            </button>
          </div>
        </div>

        <p v-if="!platosPorCategoria.get(cat.id)?.length" class="px-5 py-4 text-[15px] text-ajustes-texto-2">
          Sin platos todavía.
        </p>
      </AjustesGrupo>

      <!-- Nueva categoría -->
      <form class="flex max-w-xl gap-2" @submit.prevent="crearCategoria">
        <input
          v-model="nuevaCategoria" type="text" maxlength="80" aria-label="Nueva categoría"
          placeholder="Nueva categoría (p. ej. Desayunos)" class="aj-campo min-w-0 flex-1 bg-white"
        />
        <button type="submit" class="aj-boton" :disabled="!nuevaCategoria.trim()">+ Crear</button>
      </form>
    </template>

    <!-- ===== Formulario de plato: hoja que sube en el celular ===== -->
    <Teleport to="body">
      <Transition name="aj-dialogo">
        <div
          v-if="editando"
          class="aj-raiz fixed inset-0 z-50 flex items-end justify-center bg-[rgb(20_24_20/0.32)] font-ajustes text-panel-tinta sm:items-center sm:p-4"
          @click.self="editando = null"
        >
          <div
            role="dialog" aria-modal="true" aria-labelledby="titulo-plato"
            class="aj-hoja flex max-h-[92dvh] w-full flex-col overflow-y-auto rounded-t-[22px] bg-white p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-[0_20px_60px_rgb(0_0_0/0.25)] sm:max-w-xl sm:rounded-[22px] sm:p-6"
          >
            <div class="mb-4 flex items-center gap-3">
              <h2 id="titulo-plato" class="flex-1 text-[22px] font-extrabold tracking-[-0.01em]">
                <template v-if="editando.tipo === 'promocion'">{{ editando.id ? "Editar promoción" : "Nueva promoción" }}</template>
                <template v-else>{{ editando.id ? "Editar plato" : "Nuevo plato" }}</template>
              </h2>
              <button
                type="button" @click="editando = null" aria-label="Cerrar sin guardar"
                class="aj-pulsa grid size-11 place-items-center rounded-full bg-ajustes-chip"
              >
                <svg class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
              </button>
            </div>

            <!-- El tipo solo se elige al crear: convertir un plato con ventas en
                 promoción cambiaría lo que dicen sus reportes (SPEC-023). -->
            <div v-if="!editando.id" class="mb-4 grid grid-cols-2 gap-1 rounded-[14px] bg-ajustes-chip p-1" role="radiogroup" aria-label="Tipo">
              <button
                v-for="opcion in [['plato', 'Plato'], ['promocion', 'Promoción']]" :key="opcion[0]" type="button"
                role="radio" :aria-checked="editando.tipo === opcion[0]"
                @click="editando.tipo = opcion[0]"
                class="aj-pulsa min-h-11 rounded-[10px] text-[15px] font-bold"
                :class="editando.tipo === opcion[0] ? 'bg-white text-panel-marca shadow-sm' : 'text-ajustes-texto-2'"
              >{{ opcion[1] }}</button>
            </div>

            <div class="grid gap-3 sm:grid-cols-2">
              <label class="text-[13px] font-bold text-ajustes-texto-3 sm:col-span-2">
                Nombre
                <input v-model="editando.nombre" type="text" maxlength="140" class="aj-campo mt-1 font-semibold text-panel-tinta" />
              </label>
              <label class="text-[13px] font-bold text-ajustes-texto-3">
                Precio (sin decimales)
                <input v-model.number="editando.precio" type="number" min="0" step="500" inputmode="numeric" class="aj-campo mt-1 tabular-nums text-panel-tinta" />
              </label>
              <label v-if="editando.tipo !== 'promocion'" class="text-[13px] font-bold text-ajustes-texto-3">
                Categoría
                <select v-model.number="editando.categoria" class="aj-campo mt-1 font-semibold">
                  <option v-for="c in categorias" :key="c.id" :value="c.id">{{ c.nombre }}</option>
                </select>
              </label>
            </div>

            <template v-if="editando.tipo === 'promocion'">
              <!-- Qué incluye: texto libre, en el orden en que se muestra -->
              <section class="mt-4 rounded-grupo bg-ajustes-campo p-4 shadow-grupo">
                <div class="mb-3 flex items-start justify-between gap-3">
                  <div>
                    <p class="text-[15px] font-bold">Qué incluye</p>
                    <p class="mt-0.5 text-[13px] text-ajustes-texto-3">La especificación (ingredientes) la ve el cliente al abrir la promo; cocina ve cantidad y nombre.</p>
                  </div>
                  <button type="button" class="aj-boton-suave shrink-0 px-3.5" @click="agregarComponente">+ Componente</button>
                </div>

                <div v-for="(c, i) in editando.componentes" :key="i" class="mb-2 rounded-[14px] bg-white p-3 shadow-grupo last:mb-0">
                  <div class="flex gap-2">
                    <input
                      v-model.number="c.cantidad" type="number" min="1" step="1" inputmode="numeric" aria-label="Cantidad"
                      class="aj-campo w-16 shrink-0 px-2 text-center"
                    />
                    <input
                      v-model="c.nombre" type="text" maxlength="140" placeholder="Hamburguesa clásica" aria-label="Nombre del componente"
                      class="aj-campo min-w-0 flex-1"
                    />
                  </div>
                  <textarea
                    v-model="c.especificacion" rows="2" maxlength="500"
                    placeholder="Pan brioche, carne de res 150 g, queso cheddar…" aria-label="Especificación"
                    class="aj-campo mt-2"
                  ></textarea>
                  <div class="mt-1 flex justify-end gap-1">
                    <button
                      type="button" @click="moverComponente(i, -1)" :disabled="i === 0" aria-label="Subir"
                      class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-ajustes-chip disabled:opacity-30"
                    >↑</button>
                    <button
                      type="button" @click="moverComponente(i, 1)" :disabled="i === editando.componentes.length - 1" aria-label="Bajar"
                      class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-ajustes-chip disabled:opacity-30"
                    >↓</button>
                    <button
                      type="button" @click="quitarComponente(i)" aria-label="Quitar componente"
                      class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
                    >×</button>
                  </div>
                </div>
              </section>

              <!-- Vigencia -->
              <section class="mt-4 rounded-grupo bg-ajustes-campo p-4 shadow-grupo">
                <p class="mb-3 text-[15px] font-bold">Cuándo vale</p>
                <div class="grid grid-cols-2 gap-2">
                  <label class="text-[13px] font-bold text-ajustes-texto-3">
                    Desde
                    <input v-model="editando.vigente_desde" type="date" class="aj-campo mt-1 bg-white px-2.5 text-panel-tinta" />
                  </label>
                  <label class="text-[13px] font-bold text-ajustes-texto-3">
                    Hasta (vacío = sin fin)
                    <input v-model="editando.vigente_hasta" type="date" :min="editando.vigente_desde" class="aj-campo mt-1 bg-white px-2.5 text-panel-tinta" />
                  </label>
                </div>

                <p class="mt-4 mb-1.5 text-[13px] font-bold text-ajustes-texto-3">Días</p>
                <div class="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
                  <button
                    v-for="(dia, indice) in DIAS_SEMANA" :key="dia" type="button"
                    @click="alternarDia(indice)" :aria-pressed="editando.dias_semana.includes(indice)"
                    class="aj-pulsa min-h-11 rounded-[10px] text-[14px] font-bold"
                    :class="editando.dias_semana.includes(indice)
                      ? 'bg-panel-marca text-white'
                      : 'bg-white text-ajustes-texto-2 shadow-grupo'"
                  >{{ dia }}</button>
                </div>

                <p class="mt-4 mb-1.5 text-[13px] font-bold text-ajustes-texto-3">Franja horaria (vacía = todo el día)</p>
                <div class="flex items-center gap-2">
                  <input v-model="editando.hora_inicio" type="time" aria-label="Hora de inicio" class="aj-campo min-w-0 flex-1 bg-white px-2.5" />
                  <span class="text-[14px] text-ajustes-texto-3">a</span>
                  <input v-model="editando.hora_fin" type="time" aria-label="Hora de fin" class="aj-campo min-w-0 flex-1 bg-white px-2.5" />
                  <button
                    v-if="editando.hora_inicio || editando.hora_fin" type="button"
                    @click="editando.hora_inicio = ''; editando.hora_fin = ''"
                    class="aj-boton-claro shrink-0 px-2.5 text-[14px]"
                  >Todo el día</button>
                </div>
                <p
                  v-if="editando.hora_inicio && editando.hora_fin && editando.hora_fin <= editando.hora_inicio"
                  class="mt-1.5 text-[13px] text-ajustes-texto-3"
                >Cruza la medianoche: la madrugada cuenta como parte del día en que empezó.</p>

                <div class="mt-4 flex items-center justify-between gap-3">
                  <p class="text-[15px] font-bold">Encendida</p>
                  <AjustesInterruptor v-model="editando.activa" etiqueta="Promoción encendida" />
                </div>
              </section>
            </template>

            <label class="mt-4 text-[13px] font-bold text-ajustes-texto-3">
              Descripción
              <textarea v-model="editando.descripcion" rows="2" maxlength="500" class="aj-campo mt-1 text-panel-tinta"></textarea>
            </label>

            <label class="mt-3 text-[13px] font-bold text-ajustes-texto-3">
              Alérgenos (texto libre)
              <input v-model="editando.alergenos" type="text" maxlength="200" placeholder="lácteos, gluten…" class="aj-campo mt-1 text-panel-tinta" />
            </label>

            <section class="mt-4 rounded-grupo bg-ajustes-campo p-4 shadow-grupo">
              <div class="mb-3 flex items-start justify-between gap-3">
                <div>
                  <p class="text-[15px] font-bold">Métricas del plato</p>
                  <p class="mt-0.5 text-[13px] text-ajustes-texto-3">Proteína, gramos, calorías, porciones o cualquier dato propio.</p>
                </div>
                <button type="button" class="aj-boton-suave shrink-0 px-3.5" @click="agregarEstadistica">+ Métrica</button>
              </div>
              <div v-if="editando.estadisticas.length" class="space-y-2">
                <div v-for="(dato, indice) in editando.estadisticas" :key="indice" class="flex gap-2">
                  <input v-model="dato[0]" type="text" maxlength="30" placeholder="380 g" aria-label="Valor" class="aj-campo min-w-0 flex-1 bg-white" />
                  <input v-model="dato[1]" type="text" maxlength="30" placeholder="Proteína" aria-label="Qué mide" class="aj-campo min-w-0 flex-1 bg-white" />
                  <button
                    type="button" @click="quitarEstadistica(indice)" aria-label="Quitar métrica"
                    class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
                  >×</button>
                </div>
              </div>
              <p v-else class="text-[14px] text-ajustes-texto-3">Este plato no tiene métricas adicionales.</p>
            </section>

            <div class="mt-4">
              <p class="text-[13px] font-bold text-ajustes-texto-3">Foto</p>
              <label class="aj-boton-suave relative mt-1 overflow-hidden px-4 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-panel-marca/45">
                {{ fotoNueva ? "Cambiar la foto elegida…" : "Elegir foto…" }}
                <input
                  type="file" accept="image/*"
                  @change="fotoNueva = $event.target.files[0] || null"
                  class="absolute inset-0 cursor-pointer opacity-0"
                />
              </label>
              <p v-if="fotoNueva" class="mt-1 truncate text-[13px] font-semibold text-ajustes-pendiente">{{ fotoNueva.name }} — se sube al guardar</p>
            </div>

            <section class="mt-4">
              <p class="text-[15px] font-bold">
                Observaciones solo de {{ editando.tipo === "promocion" ? "esta promoción" : "este plato" }}
              </p>
              <p class="mt-0.5 mb-2 text-[13px] text-ajustes-texto-3">
                Se suman a las generales y a las de su categoría (botón «Observaciones»). Un plato
                nuevo hay que guardarlo antes de poder agregarle las suyas.
              </p>
              <div v-if="editando.id">
                <div v-if="observacionesPlato.length" class="mb-2 flex flex-wrap gap-2">
                  <span v-for="o in observacionesPlato" :key="o.id" class="aj-chip cursor-default! pr-0">
                    {{ o.texto }}
                    <button
                      type="button" @click="quitarObservacionPlato(o)" :aria-label="`Quitar «${o.texto}»`"
                      class="aj-pulsa grid size-11 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
                    >×</button>
                  </span>
                </div>
                <div class="flex gap-2">
                  <input
                    v-model="nuevaObservacion" type="text" maxlength="60" aria-label="Nueva observación del plato"
                    placeholder="término medio, sin hielo…"
                    @keyup.enter.prevent="agregarObservacionPlato"
                    class="aj-campo min-w-0 flex-1"
                  />
                  <button type="button" class="aj-boton-suave" @click="agregarObservacionPlato">Agregar</button>
                </div>
              </div>
              <p v-else class="text-[14px] text-ajustes-texto-3">Disponible después de guardar.</p>
            </section>

            <div class="mt-4 flex items-center justify-between gap-3 rounded-grupo bg-ajustes-campo px-4 py-2 shadow-grupo">
              <p class="text-[15px] font-bold">Disponible</p>
              <AjustesInterruptor v-model="editando.disponible" etiqueta="Disponible" />
            </div>

            <div class="mt-5 flex gap-2">
              <button type="button" class="aj-boton-suave min-h-12 flex-1" @click="editando = null">Cancelar</button>
              <button type="button" class="aj-boton min-h-12 flex-1" @click="guardar">Guardar</button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>

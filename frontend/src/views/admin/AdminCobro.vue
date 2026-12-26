<script setup>
/**
 * Cobro (SPEC-007): las dos listas que hasta ahora solo existían en la API y
 * había que tocar a mano — medios de pago y observaciones rápidas generales.
 *
 * Van juntas porque las dos son "listas de opciones que el restaurante
 * define y las pantallas consumen", y ninguna da para sección propia.
 *
 * Las observaciones de un plato concreto NO se editan aquí: viven en la
 * ficha de ese plato (Menú), que es donde el administrador las piensa.
 *
 * SPEC-027: es la sección «Cobro y pagos» de Ajustes. Arriba van los
 * parámetros del grupo `cobro` (quién cobra, propina, impuesto) con su
 * «Guardar cambios»; las listas de abajo se guardan al tocarlas, como
 * siempre, porque cada fila es un registro aparte y no un ajuste.
 */
import { computed, onMounted, reactive, ref } from "vue";
import {
  listarCajas, guardarCaja, listarCategoriasGasto, guardarCategoriaGasto,
} from "../../api/caja";
import {
  listarObservaciones, crearObservacion, actualizarObservacion, borrarObservacion,
} from "../../api/menu";
import AjustesFormulario from "../../components/ajustes/AjustesFormulario.vue";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import AjustesAviso from "../../components/ajustes/AjustesAviso.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { preguntar, useAviso } from "../../lib/ajustes";
import { errorDe } from "../../lib/impresoras";
import { formatearMoneda } from "../../lib/tema";

const cajas = ref([]);
const observaciones = ref([]);
const categorias = ref([]);
const cargando = ref(true);
const errorCarga = ref("");
const { mensaje, avisar } = useAviso();

const nuevaCaja = ref("");
const nuevaObservacion = ref("");
const nuevaCategoria = ref("");
// La categoría abierta para renombrar o desactivar: las fichas son
// compactas, y el editor aparece debajo solo para la que se toca.
const categoriaAbierta = ref(null);

const moneda = { format: formatearMoneda };

// Sin una caja de efectivo, al cobrar no sale el vuelto y al cerrar el turno no
// hay qué contar: se nota tarde y nadie sabe por qué.
const sinEfectivo = computed(() => cajas.value.length > 0 && !cajas.value.some((c) => c.activo && c.tipo === "efectivo"));

/** La sigla del cuadrito: el prefijo, o las dos primeras letras. */
const sigla = (caja) => (caja.prefijo || caja.nombre.slice(0, 2)).toUpperCase();

// `guardado` es el nombre que tiene el servidor: salir de un campo sin haberlo
// cambiado no manda nada, y si el nuevo no sirve se vuelve a él.
const conGuardado = (lista) => lista.map((x) => ({ ...x, guardado: x.nombre, prefijoGuardado: x.prefijo }));

async function cargar() {
  try {
    const [cs, obs, cats] = await Promise.all([
      listarCajas(true),
      listarObservaciones({ soloGenerales: true }),
      listarCategoriasGasto(),
    ]);
    cajas.value = conGuardado(cs);
    observaciones.value = obs;
    categorias.value = conGuardado(cats);
    errorCarga.value = "";
  } catch (e) {
    if (cargando.value || errorCarga.value) errorCarga.value = errorDe(e, "Intente de nuevo en un momento.");
    else avisar(errorDe(e, "No se pudo actualizar la lista."), true);
  } finally {
    cargando.value = false;
  }
}

/** Guarda el nombre de una caja o de una categoría, y dice qué pasó. */
async function renombrar(cosa, guardar) {
  const nombre = cosa.nombre.trim();
  if (!nombre || nombre === cosa.guardado) {
    cosa.nombre = cosa.guardado;
    return;
  }
  try {
    await guardar(cosa.id, { nombre });
    cosa.nombre = cosa.guardado = nombre;
    avisar("Nombre guardado.");
  } catch (e) {
    cosa.nombre = cosa.guardado;
    avisar(errorDe(e, "Ese nombre ya existe."), true);
  }
}

/* --- Medios de pago -------------------------------------------------- */

/** Un agregado a la vez: dos toques en «Agregar» creaban dos, o daban «ya existe». */
const enviando = reactive({ caja: false, categoria: false, observacion: false });

async function crearCaja() {
  const nombre = nuevaCaja.value.trim();
  if (!nombre || enviando.caja) return;
  enviando.caja = true;
  try {
    await guardarCaja(null, { nombre, orden: cajas.value.length });
    nuevaCaja.value = "";
    avisar(`«${nombre}» agregado.`);
    await cargar();
  } catch (e) {
    avisar(errorDe(e, "No se pudo agregar."), true);
  } finally {
    enviando.caja = false;
  }
}

/**
 * Una caja no se borra: se desactiva. Su saldo es la suma de movimientos
 * que ya ocurrieron, y borrarla dejaría cobros pasados sin a dónde apuntar
 * (SPEC-008: el historial no se reescribe).
 */
async function alternarCaja(caja) {
  const antes = caja.activo;
  caja.activo = !antes;
  try {
    await guardarCaja(caja.id, { activo: caja.activo });
    avisar(caja.activo ? `«${caja.nombre}» vuelve al cobro.` : `«${caja.nombre}» ya no sale al cobrar.`);
  } catch {
    caja.activo = antes;
    avisar("No se pudo cambiar.", true);
  }
}

async function renombrarCaja(caja) {
  await renombrar(caja, guardarCaja);
}

async function guardarPrefijo(caja) {
  const prefijo = caja.prefijo.trim().slice(0, 4);
  caja.prefijo = prefijo;
  if (prefijo === caja.prefijoGuardado) return;
  try {
    await guardarCaja(caja.id, { prefijo });
    caja.prefijoGuardado = prefijo;
    avisar(`Sigla de «${caja.nombre}» guardada.`);
  } catch {
    avisar("No se pudo guardar la sigla.", true);
    await cargar();
  }
}

/**
 * Efectivo o banco (SPEC-020). No es una etiqueta: el efectivo es el que se
 * cuenta a mano y se retira al cerrar el turno. Marcar mal una caja haria
 * que el cierre del dia sacara plata de donde no debe.
 */
async function guardarTipo(caja) {
  try {
    await guardarCaja(caja.id, { tipo: caja.tipo });
    avisar(`«${caja.nombre}» ahora es ${caja.tipo === "efectivo" ? "efectivo" : "banco"}.`);
  } catch {
    avisar("No se pudo cambiar el tipo.", true);
    await cargar();
  }
}

/* --- Categorias de gasto (SPEC-020) ----------------------------------- */

async function crearCategoria() {
  const nombre = nuevaCategoria.value.trim();
  if (!nombre || enviando.categoria) return;
  enviando.categoria = true;
  try {
    await guardarCategoriaGasto(null, { nombre, orden: categorias.value.length });
    nuevaCategoria.value = "";
    avisar(`«${nombre}» agregada.`);
    await cargar();
  } catch (e) {
    avisar(errorDe(e, "Esa categoría ya existe."), true);
  } finally {
    enviando.categoria = false;
  }
}

async function renombrarCategoria(cat) {
  await renombrar(cat, guardarCategoriaGasto);
}

/**
 * Se desactiva, no se borra: una categoria con gastos registrados que
 * desapareciera dejaria esos movimientos sin explicacion de en que se fue
 * esa plata.
 */
async function alternarCategoria(cat) {
  const antes = cat.activo;
  cat.activo = !antes;
  try {
    await guardarCategoriaGasto(cat.id, { activo: cat.activo });
  } catch {
    cat.activo = antes;
    avisar("No se pudo cambiar.", true);
  }
}

/* --- Observaciones generales ------------------------------------------ */

async function agregarObservacion() {
  const texto = nuevaObservacion.value.trim();
  if (!texto || enviando.observacion) return;
  enviando.observacion = true;
  try {
    await crearObservacion(texto); // sin plato = general, para todos
    nuevaObservacion.value = "";
    avisar(`«${texto}» ahora aparece en todos los platos.`);
    await cargar();
  } catch (e) {
    avisar(errorDe(e, "Esa observación ya existe."), true);
  } finally {
    enviando.observacion = false;
  }
}

async function alternarObservacion(obs) {
  const antes = obs.activo;
  obs.activo = !antes;
  try {
    await actualizarObservacion(obs.id, { activo: obs.activo });
  } catch {
    obs.activo = antes;
    avisar("No se pudo cambiar.", true);
  }
}

async function quitarObservacion(obs) {
  const si = await preguntar({
    titulo: `¿Eliminar «${obs.texto}»?`,
    texto: "Deja de salir en todos los platos. Si solo quiere esconderla por ahora, tóquela en vez de eliminarla.",
    aceptar: "Eliminar", cancelar: "Dejarla",
  });
  if (!si) return;
  try {
    await borrarObservacion(obs.id);
    observaciones.value = observaciones.value.filter((o) => o.id !== obs.id);
    avisar(`«${obs.texto}» eliminada.`);
  } catch (e) {
    avisar(errorDe(e, "No se pudo eliminar."), true);
  }
}

onMounted(cargar);
</script>

<template>
  <!-- El aviso va fuera del formulario: este mide su propio ancho
       (consulta de contenedor), y eso lo vuelve el marco de lo que flote
       adentro — el aviso quedaría pegado a él y no a la pantalla. -->
  <AjustesAviso :mensaje="mensaje" />
  <AjustesFormulario seccion="cobro">
    <template #despues>

      <Esqueleto v-if="cargando" que="los medios de pago" :piezas="3" alto="5rem" />

      <ErrorCarga v-else-if="errorCarga" titulo="No se pudieron cargar los medios de pago" :texto="errorCarga" @reintentar="cargar" />

      <template v-else>
        <!-- ===== Medios de pago: una tarjeta por caja, con su saldo ===== -->
        <AjustesGrupo
          titulo="Medios de pago"
          ayuda="Cada uno es también una caja: al cobrar se elige, y ahí se acumula el dinero."
          sin-tarjeta
        >
          <p v-if="sinEfectivo" role="status" class="in-aviso in-aviso--ojo mb-3">
            Ninguno está marcado como «Efectivo». Sin eso no se calcula el vuelto al cobrar ni se cuenta el cajón al cerrar el turno: cámbielo en «Tipo».
          </p>
          <div class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15rem),1fr))] gap-3">
            <article
              v-for="c in cajas" :key="c.id"
              class="flex min-w-0 flex-col gap-3 rounded-grupo bg-white p-4 shadow-grupo"
              :class="{ 'bg-white/60': !c.activo }"
            >
              <div class="flex items-center gap-2.5">
                <span
                  class="grid size-[30px] shrink-0 place-items-center rounded-lg text-[13px] font-extrabold"
                  :class="c.activo ? 'bg-ajustes-suave text-panel-marca' : 'bg-ajustes-chip text-ajustes-texto-3'"
                  aria-hidden="true"
                >{{ sigla(c) }}</span>
                <input
                  v-model="c.nombre" type="text" maxlength="40" aria-label="Nombre del medio de pago"
                  @blur="renombrarCaja(c)" @keyup.enter="$event.target.blur()"
                  class="aj-campo min-w-0 flex-1 border-transparent bg-transparent px-2 font-bold hover:border-ajustes-campo-borde focus:border-panel-marca focus:bg-white"
                  :class="{ 'text-ajustes-texto-3 line-through': !c.activo }"
                />
              </div>

              <div>
                <p class="text-[22px] leading-none font-extrabold tracking-[-0.01em] tabular-nums">{{ moneda.format(c.saldo) }}</p>
                <p class="mt-1 text-[13px] text-ajustes-texto-3">
                  Saldo actual<template v-if="!c.activo"> · <strong class="text-alerta">fuera del cobro</strong></template>
                </p>
              </div>

              <div class="grid grid-cols-[minmax(0,1fr)_5.5rem] gap-2">
                <label class="text-[14px] font-semibold text-ajustes-texto-2">
                  Tipo
                  <!-- Efectivo o banco (SPEC-020): el efectivo se cuenta a
                       mano y se retira al cerrar el turno. -->
                  <select v-model="c.tipo" @change="guardarTipo(c)" class="aj-campo mt-1 px-2.5 text-[15px] font-semibold">
                    <option value="efectivo">Efectivo</option>
                    <option value="banco">Banco</option>
                  </select>
                </label>
                <label class="text-[14px] font-semibold text-ajustes-texto-2">
                  Sigla
                  <input
                    v-model="c.prefijo" type="text" maxlength="4" placeholder="Ef"
                    @blur="guardarPrefijo(c)" @keyup.enter="$event.target.blur()"
                    class="aj-campo mt-1 px-2 text-center font-mono text-[15px] uppercase"
                  />
                </label>
              </div>

              <button
                type="button" @click="alternarCaja(c)"
                :class="c.activo ? 'aj-boton-claro' : 'aj-boton-suave'"
                class="w-full"
              >{{ c.activo ? "Quitar del cobro" : "Volver a usarlo" }}</button>
            </article>

            <!-- Agregar: una tarjeta más, punteada, al final de la cuadrícula -->
            <form
              class="flex min-w-0 flex-col justify-center gap-2.5 rounded-grupo border border-dashed border-ajustes-punteado p-4"
              @submit.prevent="crearCaja"
            >
              <label for="nuevo-medio" class="text-[15px] font-bold">Agregar un medio de pago</label>
              <input
                id="nuevo-medio" v-model="nuevaCaja" type="text" maxlength="40"
                placeholder="Nequi, Datáfono…" class="aj-campo"
              />
              <button type="submit" class="aj-boton" :disabled="!nuevaCaja.trim() || enviando.caja">{{ enviando.caja ? "Agregando…" : "Agregar" }}</button>
            </form>
          </div>
        </AjustesGrupo>

        <!-- ===== Categorías de gasto (SPEC-020) ===== -->
        <AjustesGrupo
          titulo="Categorías de gasto"
          ayuda="En qué se va la plata. Toque una para cambiarle el nombre o desactivarla."
          sin-tarjeta
        >
          <div class="flex flex-wrap gap-2">
            <button
              v-for="c in categorias" :key="c.id" type="button"
              class="aj-chip"
              :class="[
                categoriaAbierta === c.id ? 'bg-panel-marca! text-white' : '',
                !c.activo && categoriaAbierta !== c.id ? 'border border-dashed border-ajustes-punteado shadow-none! text-ajustes-texto-3' : '',
              ]"
              :aria-expanded="categoriaAbierta === c.id"
              @click="categoriaAbierta = categoriaAbierta === c.id ? null : c.id"
            >
              <span :class="{ 'line-through': !c.activo }">{{ c.nombre }}</span>
              <span v-if="!c.activo" class="text-[13px] font-bold opacity-90">· inactiva</span>
            </button>
          </div>

          <template v-for="c in categorias" :key="`editor-${c.id}`">
            <div v-if="categoriaAbierta === c.id" class="aj-entra mt-3 flex flex-wrap items-end gap-2 rounded-grupo bg-white p-4 shadow-grupo">
              <label class="min-w-0 flex-1 basis-56 text-[14px] font-semibold text-ajustes-texto-2">
                Nombre
                <input
                  v-model="c.nombre" type="text" maxlength="60"
                  @blur="renombrarCategoria(c)" @keyup.enter="$event.target.blur()"
                  class="aj-campo mt-1 font-semibold text-panel-tinta"
                />
              </label>
              <button type="button" class="aj-boton-suave" @click="alternarCategoria(c)">
                {{ c.activo ? "Desactivar" : "Activar" }}
              </button>
              <button type="button" class="aj-boton-claro" @click="categoriaAbierta = null">Listo</button>
            </div>
          </template>

          <form class="mt-3 flex max-w-lg gap-2" @submit.prevent="crearCategoria">
            <input
              v-model="nuevaCategoria" type="text" maxlength="60" aria-label="Nueva categoría de gasto"
              placeholder="Nueva categoría (Publicidad, Impuestos…)" class="aj-campo min-w-0 flex-1"
            />
            <button type="submit" class="aj-boton-suave" :disabled="!nuevaCategoria.trim() || enviando.categoria">+ Agregar</button>
          </form>
        </AjustesGrupo>

        <!-- ===== Observaciones generales ===== -->
        <AjustesGrupo titulo="Observaciones de todos los platos" sin-tarjeta>
          <p class="-mt-1.5 mb-3 max-w-[42rem] px-1 text-[14px] leading-snug text-ajustes-texto-3">
            Lo que el cliente y el mesero pueden pedir con un toque en <strong>cualquier</strong> plato.
            Toque una para ocultarla o mostrarla. Las de un solo plato se agregan en ese plato, en
            <RouterLink :to="{ name: 'admin-menu' }" class="-my-2 inline-block py-2 font-bold text-panel-marca underline underline-offset-2">Menú</RouterLink>.
          </p>

          <div class="flex flex-wrap gap-2">
            <span
              v-for="o in observaciones" :key="o.id"
              class="aj-chip cursor-default! gap-0 py-0 pr-0 pl-0"
              :class="{ 'border border-dashed border-ajustes-punteado shadow-none! text-ajustes-texto-3': !o.activo }"
            >
              <button
                type="button" @click="alternarObservacion(o)"
                :aria-pressed="o.activo ? 'true' : 'false'"
                :title="o.activo ? 'Ocultar del menú' : 'Mostrar en el menú'"
                class="aj-pulsa flex min-h-11 items-center rounded-l-full pr-1 pl-3.5"
              >
                <span :class="{ 'line-through': !o.activo }">{{ o.texto }}</span>
                <span v-if="!o.activo" class="ml-1 text-[13px] font-bold">· oculta</span>
              </button>
              <button
                type="button" @click="quitarObservacion(o)" :aria-label="`Eliminar «${o.texto}»`"
                class="aj-borrar"
              >×</button>
            </span>
            <p v-if="!observaciones.length" class="text-[14px] text-ajustes-texto-3">Todavía no hay ninguna.</p>
          </div>

          <form class="mt-3 flex max-w-lg gap-2" @submit.prevent="agregarObservacion">
            <input
              v-model="nuevaObservacion" type="text" maxlength="60" aria-label="Nueva observación para todos los platos"
              placeholder="Sin cebolla, poca sal…" class="aj-campo min-w-0 flex-1"
            />
            <button type="submit" class="aj-boton-suave" :disabled="!nuevaObservacion.trim() || enviando.observacion">+ Agregar</button>
          </form>
        </AjustesGrupo>
      </template>
    </template>
  </AjustesFormulario>
</template>

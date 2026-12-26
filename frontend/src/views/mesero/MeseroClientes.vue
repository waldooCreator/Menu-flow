<script setup>
/**
 * Directorio de clientes (SPEC-019).
 *
 * Los clientes no se dan de alta a mano: se crean solos al confirmar un
 * domicilio. Esta pantalla es para consultarlos, corregirlos y borrarlos —
 * lo último es un requisito de la Ley 1581, no una comodidad.
 *
 * Borrar un cliente **no borra sus ventas**: quedan con su nombre congelado y
 * su historia contable intacta. Solo desaparece el dato personal.
 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import {
  listarClientes, guardarCliente, borrarCliente,
  agregarDireccion, quitarDireccion,
} from "../../api/clientes";
import HojaInterna from "../../components/HojaInterna.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { formatearMoneda } from "../../lib/tema";

const clientes = ref([]);
const cargando = ref(true);
// Hasta que llega la primera respuesta no se sabe nada: ni «$ 0» ni «no hay».
const hayDatos = ref(false);
const error = ref(null);
const aviso = ref(null);
const buscar = ref("");

const abierto = ref(null);        // cliente en edición
const nuevaDireccion = ref("");
const confirmandoBorrado = ref(null);
const guardando = ref(false);
// Va dentro de la ficha: en la página, detrás de la hoja, nadie lo veía.
const errorFicha = ref(null);

const moneda = formatearMoneda;

const hayClientes = computed(() => clientes.value.length > 0);

function avisar(texto) {
  aviso.value = texto;
  setTimeout(() => (aviso.value = null), 3500);
}

// Se busca al dejar de escribir, y solo cuenta la última consulta: con una por
// tecla, la respuesta de «An» podía llegar después de la de «Andrés».
let consulta = 0;
let espera = null;
function alBuscar() {
  clearTimeout(espera);
  espera = setTimeout(cargar, 300);
}
onBeforeUnmount(() => clearTimeout(espera));

async function cargar() {
  const mia = ++consulta;
  error.value = null;
  try {
    const lista = await listarClientes(buscar.value);
    if (mia !== consulta) return;
    clientes.value = lista;
    hayDatos.value = true;
  } catch (e) {
    error.value = e.response?.data?.detalle || "Revise la conexión e intente de nuevo.";
  } finally {
    cargando.value = false;
  }
}

function abrir(cliente) {
  // Copia: si el usuario cancela, la lista no debe quedar editada a medias.
  abierto.value = { ...cliente, direcciones: [...cliente.direcciones] };
  nuevaDireccion.value = "";
  errorFicha.value = null;
}

/** Una acción de la ficha a la vez, con su error donde se está mirando. */
async function enFicha(tarea, respaldo) {
  if (guardando.value) return;
  guardando.value = true;
  errorFicha.value = null;
  try {
    await tarea();
  } catch (e) {
    errorFicha.value = e.response?.data?.telefono?.[0] || e.response?.data?.nombre?.[0]
      || e.response?.data?.detalle || `${respaldo} Revise la conexión e intente de nuevo.`;
  } finally {
    guardando.value = false;
  }
}

function guardar() {
  return enFicha(async () => {
    await guardarCliente(abierto.value.id, {
      nombre: abierto.value.nombre,
      telefono: abierto.value.telefono,
      observaciones: abierto.value.observaciones,
    });
    avisar(`«${abierto.value.nombre}» actualizado`);
    abierto.value = null;
    await cargar();
  }, "No se pudo guardar.");
}

function sumarDireccion() {
  const texto = nuevaDireccion.value.trim();
  if (!texto) return;
  return enFicha(async () => {
    const creada = await agregarDireccion(abierto.value.id, texto);
    if (!abierto.value.direcciones.some((d) => d.id === creada.id)) {
      abierto.value.direcciones.push(creada);
    }
    nuevaDireccion.value = "";
    await cargar();
  }, "No se pudo agregar la dirección.");
}

function sacarDireccion(direccion) {
  return enFicha(async () => {
    await quitarDireccion(abierto.value.id, direccion.id);
    abierto.value.direcciones = abierto.value.direcciones.filter((d) => d.id !== direccion.id);
    await cargar();
  }, "No se pudo quitar la dirección.");
}

function eliminar() {
  return enFicha(async () => {
    const nombre = confirmandoBorrado.value.nombre;
    await borrarCliente(confirmandoBorrado.value.id);
    confirmandoBorrado.value = null;
    abierto.value = null;
    avisar(`«${nombre}» eliminado. Sus ventas siguen en el historial.`);
    await cargar();
  }, "No se pudo eliminar.");
}

function fecha(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("es-CO",
    { day: "numeric", month: "short", year: "numeric" });
}

onMounted(cargar);
</script>

<template>
  <MarcoInterno titulo="Clientes" ancho="max-w-5xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <p v-if="error && hayDatos" role="alert" class="in-aviso in-aviso--mal mb-4">
      {{ error }}
    </p>
    <p v-if="aviso" role="status" class="in-aviso in-aviso--bien mb-4">
      {{ aviso }}
    </p>

    <!-- ===== Buscador ===== -->
    <div class="in-tarjeta p-3.5 sm:p-4">
      <input
        v-model="buscar" type="search" maxlength="60"
        placeholder="Buscar por nombre o teléfono" aria-label="Buscar por nombre o teléfono"
        @input="alBuscar"
        class="aj-campo w-full"
      />
      <p class="mt-2 text-[13px] leading-snug text-ajustes-texto-2">
        Los clientes se crean solos al confirmar un domicilio. Aquí se consultan y corrigen.
      </p>
    </div>

    <Esqueleto v-if="cargando" que="los clientes" :piezas="6" alto="4.25rem" class="mt-3" />
    <ErrorCarga v-else-if="!hayDatos" class="mt-3" titulo="No se pudieron cargar los clientes" :texto="error || undefined" @reintentar="cargando = true; cargar()" />

    <template v-else>
      <p v-if="!hayClientes" class="in-vacio mt-3">
        {{ buscar ? "Nadie con ese nombre o teléfono." : "Todavía no hay clientes." }}
      </p>

      <ul v-else class="in-tarjeta mt-3 overflow-hidden">
        <li v-for="c in clientes" :key="c.id" class="border-b border-ajustes-separador last:border-b-0">
          <button @click="abrir(c)" class="flex min-h-16 w-full cursor-pointer items-center gap-3 px-4 py-3 text-left hover:bg-black/[0.02] active:bg-ajustes-chip">
          <div class="min-w-0 flex-1">
            <p class="line-clamp-2 text-[15px] leading-snug font-semibold text-tinta">{{ c.nombre }}</p>
            <p class="line-clamp-2 text-[13px] leading-snug text-ajustes-texto-2">
              {{ c.telefono }}
              <template v-if="c.direcciones.length">
                · {{ c.direcciones[0].direccion }}
              </template>
            </p>
          </div>
          <div class="shrink-0 text-right">
            <p class="text-[15px] font-semibold tabular-nums text-marca">
              {{ moneda(c.resumen.gastado) }}
            </p>
            <p class="text-[13px] text-ajustes-texto-2">
              {{ c.resumen.compras }} {{ c.resumen.compras === 1 ? "compra" : "compras" }}
            </p>
          </div>
          </button>
        </li>
      </ul>
    </template>

    <!-- ===== Ficha ===== -->
    <HojaInterna :abierta="!!abierto" :titulo="abierto?.nombre ?? ''" @cerrar="abierto = null">
      <template #detalle>
        {{ abierto.resumen.compras }} {{ abierto.resumen.compras === 1 ? "compra" : "compras" }}
        · {{ moneda(abierto.resumen.gastado) }}
        <template v-if="abierto.resumen.ultima_compra"> · última: {{ fecha(abierto.resumen.ultima_compra) }}</template>
      </template>

        <label for="c-nombre" class="in-etiqueta">Nombre</label>
        <input
          id="c-nombre" v-model="abierto.nombre" type="text" maxlength="120"
          class="aj-campo w-full"
        />

        <label for="c-tel" class="in-etiqueta mt-3.5">Teléfono</label>
        <input
          id="c-tel" v-model="abierto.telefono" type="tel" maxlength="20" inputmode="tel"
          class="aj-campo w-full"
        />

        <label for="c-obs" class="in-etiqueta mt-3.5">Observaciones</label>
        <textarea
          id="c-obs" v-model="abierto.observaciones" rows="2" maxlength="500"
          placeholder="Paga con efectivo, sin cambio de 50. Timbre dañado, llamar al llegar."
          class="aj-campo w-full resize-y"
        ></textarea>

        <!-- Direcciones -->
        <p class="mt-4 mb-2 text-[13px] font-semibold text-ajustes-texto-2">
          Direcciones
        </p>
        <ul v-if="abierto.direcciones.length" class="mb-2.5 space-y-1.5">
          <li
            v-for="d in abierto.direcciones" :key="d.id"
            class="flex items-start gap-2 rounded-xl border border-marca/12 px-3 py-2.5 text-[14px]"
          >
            <span class="min-w-0 flex-1">
              {{ d.direccion }}
              <span v-if="d.veces_usada > 1" class="text-[13px] text-ajustes-texto-2">
                · usada {{ d.veces_usada }} veces
              </span>
            </span>
            <button
              @click="sacarDireccion(d)" :aria-label="`Quitar la dirección ${d.direccion}`"
              class="-my-2 -mr-2 grid min-h-11 min-w-11 shrink-0 cursor-pointer place-items-center text-ajustes-texto-2 hover:text-alerta"
            ><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg></button>
          </li>
        </ul>
        <div class="flex gap-2">
          <input
            v-model="nuevaDireccion" type="text" maxlength="250"
            placeholder="Otra dirección" aria-label="Otra dirección" @keyup.enter="sumarDireccion"
            class="aj-campo flex-1"
          />
          <button
            @click="sumarDireccion"
            class="aj-boton-suave"
          >Agregar</button>
        </div>

        <template #pie>
        <p v-if="errorFicha" role="alert" class="in-aviso in-aviso--mal mb-3">{{ errorFicha }}</p>
        <div class="flex gap-2.5">
          <button @click="confirmandoBorrado = abierto; errorFicha = null" class="aj-pulsa min-h-[52px] rounded-xl px-4 text-[15px] font-bold text-alerta">Eliminar</button>
          <button @click="guardar" :disabled="guardando" class="aj-boton min-h-[52px] flex-1">{{ guardando ? "Guardando…" : "Guardar" }}</button>
        </div>
      </template>
    </HojaInterna>

    <!-- ===== Confirmar borrado ===== -->
    <HojaInterna
      :abierta="!!confirmandoBorrado" :titulo="`¿Eliminar a ${confirmandoBorrado?.nombre}?`" ancho="sm:max-w-sm"
      @cerrar="confirmandoBorrado = null"
    >
      <p class="text-[15px] leading-snug text-ajustes-texto-2">
        Se borran su nombre, teléfono, direcciones y observaciones. No se puede deshacer.
      </p>
      <p class="mt-2 text-[15px] leading-snug text-ajustes-texto-2">
        <strong class="text-panel-tinta">Sus ventas no se borran</strong>: quedan en el historial
        con el nombre que tenían al momento de venderse.
      </p>
      <template #pie>
        <p v-if="errorFicha" role="alert" class="in-aviso in-aviso--mal mb-3">{{ errorFicha }}</p>
        <div class="flex gap-2.5">
          <button @click="confirmandoBorrado = null" class="aj-boton-suave min-h-[52px] flex-1">Cancelar</button>
          <button @click="eliminar" :disabled="guardando" class="aj-boton-peligro min-h-[52px] flex-1">{{ guardando ? "Eliminando…" : "Eliminar" }}</button>
        </div>
      </template>
    </HojaInterna>
  </MarcoInterno>
</template>

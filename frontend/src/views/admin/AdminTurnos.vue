<script setup>
/**
 * Historial de turnos y sus cuadres (SPEC-014), con búsqueda (SPEC-024).
 *
 * Vive en el panel de administración, no en la pantalla de Caja, y eso es
 * deliberado: al revisar el sistema que se va a reemplazar, su "Reporte de
 * turnos" es la única sección de Cajeros que el rol `cajero` NO ve — solo
 * jefe y administrador. Tiene sentido y se copia: quien maneja la plata no
 * audita su propio cuadre.
 *
 * La diferencia se muestra tal cual quedó guardada. No se recalcula ni se
 * ajusta — ese número es justamente el que interesa (SPEC-014, regla 6).
 *
 * Todo se filtra en el servidor (SPEC-024, regla 1). Antes llegaban los
 * últimos 100 y se filtraban aquí: el turno 101 no se podía ver nunca.
 *
 * SPEC-027: es la sección «Turnos» de Ajustes. En lo angosto cada turno es
 * una tarjeta; en lo ancho, la tabla.
 */
import { computed, onMounted, ref, watch } from "vue";
import { listarTurnos } from "../../api/caja";
import BotonImprimir from "../../components/BotonImprimir.vue";
import AjustesGrupo from "../../components/ajustes/AjustesGrupo.vue";
import { errorDe } from "../../lib/impresoras";
import { formatearMoneda } from "../../lib/tema";

const turnos = ref([]);
const resumen = ref({ total: 0, con_faltante: 0, faltante: 0, con_sobrante: 0, sobrante: 0 });
const personas = ref({ responsables: [], cerradores: [] });
const hayMas = ref(false);
const cargando = ref(true);
const cargandoMas = ref(false);
const error = ref(null);

const desde = ref("");
const hasta = ref("");
const responsable = ref("");
const cerradoPor = ref("");
const estado = ref("");
const cuadre = ref("");
const diferenciaMin = ref("");
const orden = ref("recientes");
// En lo angosto los filtros van plegados: siete campos antes del primer turno
// obligaban a bajar una pantalla entera solo para ver el de hoy.
const verFiltros = ref(false);

const CUADRES = [
  ["", "Todos"], ["falto", "Faltó"], ["sobro", "Sobró"], ["cuadro", "Cuadró"], ["sin_contar", "Sin contar"],
];

const moneda = { format: formatearMoneda };

const cuantosFiltros = computed(() =>
  [desde, hasta, responsable, cerradoPor, estado, diferenciaMin].filter((f) => f.value !== "").length
  + (orden.value !== "recientes" ? 1 : 0)
);
const hayFiltros = computed(() => cuantosFiltros.value > 0 || cuadre.value !== "");

function filtros() {
  return {
    desde: desde.value, hasta: hasta.value, responsable: responsable.value,
    cerrado_por: cerradoPor.value, estado: estado.value, cuadre: cuadre.value,
    diferencia_min: diferenciaMin.value, orden: orden.value,
  };
}

// Cada búsqueda lleva su número: si una vieja contesta después de la última,
// no pisa la lista con lo que ya nadie pidió.
let busqueda = 0;
async function cargar() {
  const mia = ++busqueda;
  error.value = null;
  try {
    const r = await listarTurnos(filtros());
    if (mia !== busqueda) return;
    turnos.value = r.turnos;
    resumen.value = r.resumen;
    personas.value = r.personas;
    hayMas.value = r.hay_mas;
  } catch (e) {
    if (mia !== busqueda) return;
    error.value = errorDe(e, "No se pudo cargar el historial. Intente de nuevo en un momento.");
  } finally {
    cargando.value = false;
  }
}

async function cargarMas() {
  cargandoMas.value = true;
  try {
    const r = await listarTurnos({ ...filtros(), desde_fila: turnos.value.length });
    turnos.value = [...turnos.value, ...r.turnos];
    hayMas.value = r.hay_mas;
  } catch (e) {
    error.value = errorDe(e, "No se pudieron cargar más turnos.");
  } finally {
    cargandoMas.value = false;
  }
}

// Las listas se aplican al elegir; el monto, al dejar de escribir.
watch([desde, hasta, responsable, cerradoPor, estado, cuadre, orden], cargar);
let espera = null;
watch(diferenciaMin, () => {
  clearTimeout(espera);
  espera = setTimeout(cargar, 400);
});

function limpiar() {
  desde.value = hasta.value = responsable.value = cerradoPor.value = "";
  estado.value = cuadre.value = diferenciaMin.value = "";
  orden.value = "recientes";
}

function fecha(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("es-CO",
    { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

onMounted(cargar);
</script>

<template>
  <div class="@container flex flex-col gap-6">
    <div v-if="error" class="rounded-grupo bg-white p-5 shadow-grupo">
      <p role="alert" class="text-[15px] font-bold text-alerta">{{ error }}</p>
      <button type="button" class="aj-boton-suave mt-3" @click="cargar">Volver a intentar</button>
    </div>

    <!-- ===== Filtros (SPEC-024) ===== -->
    <AjustesGrupo titulo="Buscar turnos">
      <template #accion>
        <button
          type="button" class="aj-boton-suave px-4 @3xl:hidden" :aria-expanded="verFiltros" aria-controls="filtros-turnos"
          @click="verFiltros = !verFiltros"
        >{{ verFiltros ? "Ocultar filtros" : "Filtros" }}{{ !verFiltros && cuantosFiltros ? ` (${cuantosFiltros})` : "" }}</button>
      </template>
      <div class="p-4 sm:p-5">
        <div id="filtros-turnos" class="mb-4 grid-cols-2 gap-3 @3xl:grid @3xl:grid-cols-4" :class="verFiltros ? 'grid' : 'hidden'">
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            Desde
            <input v-model="desde" type="date" class="aj-campo mt-1 px-2.5 text-panel-tinta" />
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            Hasta
            <input v-model="hasta" type="date" class="aj-campo mt-1 px-2.5 text-panel-tinta" />
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            A nombre de
            <select v-model="responsable" class="aj-campo mt-1 font-semibold">
              <option value="">Cualquiera</option>
              <option v-for="p in personas.responsables" :key="p.id" :value="p.id">{{ p.username }}</option>
            </select>
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            Cerrado por
            <select v-model="cerradoPor" class="aj-campo mt-1 font-semibold">
              <option value="">Cualquiera</option>
              <option v-for="p in personas.cerradores" :key="p.id" :value="p.id">{{ p.username }}</option>
            </select>
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            Estado
            <select v-model="estado" class="aj-campo mt-1 font-semibold">
              <option value="">Todos</option>
              <option value="abierto">Abiertos</option>
              <option value="cerrado">Cerrados</option>
            </select>
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2">
            Diferencia de
            <input
              v-model="diferenciaMin" type="number" min="0" inputmode="numeric" placeholder="$ o más"
              class="aj-campo mt-1"
            />
          </label>
          <label class="text-[14px] font-semibold text-ajustes-texto-2 col-span-2">
            Ordenar
            <select v-model="orden" class="aj-campo mt-1 font-semibold">
              <option value="recientes">Más recientes primero</option>
              <option value="faltante">Mayor faltante primero</option>
              <option value="sobrante">Mayor sobrante primero</option>
            </select>
          </label>
        </div>

        <div class="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Cuadre">
          <button
            v-for="[valor, nombre] in CUADRES" :key="valor" type="button"
            role="radio" :aria-checked="cuadre === valor" @click="cuadre = valor"
            class="aj-chip"
            :class="cuadre === valor ? 'bg-panel-marca! text-white' : ''"
          >{{ nombre }}</button>
          <button v-if="hayFiltros" type="button" class="aj-boton-claro ml-auto px-3 text-panel-marca" @click="limpiar">Quitar filtros</button>
        </div>
      </div>
    </AjustesGrupo>

    <div v-if="cargando" class="flex flex-col gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 3" :key="n" class="h-16 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <!-- Con error y sin nada cargado no se dice «Todavía no hay turnos»: no se sabe. -->
    <template v-else-if="!error || turnos.length">
      <!-- Resumen del filtro completo, no de lo que se ve (SPEC-024, regla 2) -->
      <p class="px-1 text-[15px] leading-relaxed text-ajustes-texto-2">
        <strong class="text-panel-tinta">{{ resumen.total }} {{ resumen.total === 1 ? "turno" : "turnos" }}</strong>
        <template v-if="resumen.con_faltante">
          · <strong class="text-alerta">{{ resumen.con_faltante }} con faltante</strong> por {{ moneda.format(resumen.faltante) }}
        </template>
        <template v-if="resumen.con_sobrante">
          · <strong class="text-amber-700">{{ resumen.con_sobrante }} con sobrante</strong> por {{ moneda.format(resumen.sobrante) }}
        </template>
      </p>

      <p v-if="!turnos.length" class="rounded-grupo bg-white p-6 text-center text-[15px] text-ajustes-texto-2 shadow-grupo">
        {{ hayFiltros ? "Ningún turno cumple esos filtros." : "Todavía no hay turnos." }}
      </p>

      <template v-else>
        <!-- Angosto (celular, tablet con la barra abierta): una tarjeta por
             turno; una tabla de seis columnas obligaría a desplazarse de lado. -->
        <ul class="flex flex-col gap-3 @3xl:hidden">
          <li v-for="t in turnos" :key="t.id" class="rounded-grupo bg-white p-4 shadow-grupo">
            <div class="flex items-start justify-between gap-3">
              <div class="min-w-0">
                <p class="font-extrabold">Turno de {{ t.responsable }} #{{ t.id }}</p>
                <p class="text-[13px] text-ajustes-texto-3">{{ fecha(t.abierto_en) }}</p>
              </div>
              <span v-if="t.estado === 'abierto'" class="shrink-0 rounded-full bg-emerald-50 px-2.5 py-1 text-[13px] font-bold text-emerald-700">Abierto</span>
            </div>
            <dl class="mt-3 grid grid-cols-3 gap-2 text-[13px]">
              <div><dt class="text-ajustes-texto-3">Esperado</dt><dd class="font-bold tabular-nums">{{ moneda.format(t.cuadre.esperado_efectivo) }}</dd></div>
              <div><dt class="text-ajustes-texto-3">Contado</dt><dd class="font-bold tabular-nums">{{ t.cuadre.efectivo_contado === null ? "—" : moneda.format(t.cuadre.efectivo_contado) }}</dd></div>
              <div>
                <dt class="text-ajustes-texto-3">Diferencia</dt>
                <dd class="font-bold tabular-nums">
                  <span
                    v-if="t.cuadre.diferencia !== null"
                    :class="t.cuadre.diferencia === 0 ? 'text-emerald-700' : t.cuadre.diferencia > 0 ? 'text-amber-700' : 'text-alerta'"
                  >{{ t.cuadre.diferencia === 0 ? "Cuadró"
                    : t.cuadre.diferencia > 0 ? `Sobró ${moneda.format(t.cuadre.diferencia)}`
                    : `Faltó ${moneda.format(Math.abs(t.cuadre.diferencia))}` }}</span>
                  <span v-else class="text-ajustes-texto-3">—</span>
                </dd>
              </div>
            </dl>
            <p v-if="t.estado !== 'abierto'" class="mt-2 text-[13px] text-ajustes-texto-3">Cerrado {{ fecha(t.cerrado_en) }}</p>
            <p v-if="t.cerrado_por" class="text-[13px] font-semibold text-amber-700">Cerrado por {{ t.cerrado_por }}</p>
            <p v-if="t.observacion_cierre" class="mt-1 text-[13px] text-ajustes-texto-2">{{ t.observacion_cierre }}</p>
            <BotonImprimir v-if="t.estado !== 'abierto'" papel="cierre_turno" :id="t.id" class="aj-boton-suave mt-3 w-full">Imprimir el cierre</BotonImprimir>
          </li>
        </ul>

        <!-- Ancho: la tabla, dentro de su tarjeta -->
        <div class="hidden overflow-hidden rounded-grupo bg-white shadow-grupo @3xl:block">
          <table class="w-full border-collapse text-[14px]">
            <thead>
              <tr class="border-b border-ajustes-separador text-left text-[13px] text-ajustes-texto-3">
                <th class="py-3 pr-3 pl-5 font-bold">Turno</th>
                <th class="py-3 pr-3 font-bold">Abierto</th>
                <th class="py-3 pr-3 font-bold">Cerrado</th>
                <th class="py-3 pr-3 text-right font-bold">Esperado</th>
                <th class="py-3 pr-3 text-right font-bold">Contado</th>
                <th class="py-3 pr-5 text-right font-bold">Diferencia</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in turnos" :key="t.id" class="border-b border-ajustes-separador last:border-0">
                <td class="py-3 pr-3 pl-5">
                  <p class="font-bold">Turno de {{ t.responsable }} #{{ t.id }}</p>
                  <p v-if="t.cerrado_por" class="text-[13px] text-amber-700">Cerrado por {{ t.cerrado_por }}</p>
                  <p v-if="t.observacion_cierre" class="text-[13px] text-ajustes-texto-3">{{ t.observacion_cierre }}</p>
                </td>
                <td class="py-3 pr-3 text-ajustes-texto-2">{{ fecha(t.abierto_en) }}</td>
                <td class="py-3 pr-3">
                  <span v-if="t.estado === 'abierto'" class="rounded-full bg-emerald-50 px-2.5 py-1 text-[13px] font-bold text-emerald-700">Abierto</span>
                  <template v-else>
                    <span class="text-ajustes-texto-2">{{ fecha(t.cerrado_en) }}</span>
                    <BotonImprimir papel="cierre_turno" :id="t.id" class="aj-boton-claro -ml-2 px-2 text-[13px] text-panel-marca" :aria-label="`Imprimir el cierre del turno ${t.id}`">Imprimir</BotonImprimir>
                  </template>
                </td>
                <td class="py-3 pr-3 text-right tabular-nums">{{ moneda.format(t.cuadre.esperado_efectivo) }}</td>
                <td class="py-3 pr-3 text-right tabular-nums text-ajustes-texto-2">
                  {{ t.cuadre.efectivo_contado === null ? "—" : moneda.format(t.cuadre.efectivo_contado) }}
                </td>
                <td class="py-3 pr-5 text-right font-bold tabular-nums">
                  <span
                    v-if="t.cuadre.diferencia !== null"
                    :class="t.cuadre.diferencia === 0 ? 'text-emerald-700' : t.cuadre.diferencia > 0 ? 'text-amber-700' : 'text-alerta'"
                  >{{ t.cuadre.diferencia === 0 ? "Cuadró"
                    : t.cuadre.diferencia > 0 ? `Sobró ${moneda.format(t.cuadre.diferencia)}`
                    : `Faltó ${moneda.format(Math.abs(t.cuadre.diferencia))}` }}</span>
                  <span v-else class="text-ajustes-texto-3">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <div v-if="hayMas" class="text-center">
        <p class="text-[14px] text-ajustes-texto-3">Mostrando {{ turnos.length }} de {{ resumen.total }}.</p>
        <button type="button" class="aj-boton-suave mt-2.5" :disabled="cargandoMas" @click="cargarMas">
          {{ cargandoMas ? "Cargando…" : `Cargar ${Math.min(25, resumen.total - turnos.length)} más (quedan ${resumen.total - turnos.length})` }}
        </button>
      </div>
    </template>
  </div>
</template>

<script setup>
/**
 * Panel Vue de configuración — reemplaza al Django admin para esta gestión
 * (ADR-006). Edita `Parametro` vía la API.
 *
 * SPEC-026: los sí/no son interruptores que se guardan al tocarlos, sin
 * botón «Guardar» (decisión D16, criterios K1 y K2).
 */
import { ref, onMounted, computed } from "vue";
import { listarParametros, actualizarParametro, subirImagenParametro } from "../../api/configuracion";
import MarcoInterno from "../../components/MarcoInterno.vue";
import AdminPestanas from "../../components/AdminPestanas.vue";
import Interruptor from "../../components/Interruptor.vue";

const parametros = ref([]);
const cargando = ref(true);
const guardandoId = ref(null);
// Los interruptores que esperan respuesta del servidor. Un conjunto, no un
// solo id: se pueden tocar dos seguidos sin esperar al primero.
const interruptoresOcupados = ref(new Set());
const mensaje = ref(null);
let temporizadorMensaje = null;

const ETIQUETAS_GRUPO = {
  identidad: "Identidad visual",
  hero: "Portada",
  contacto: "Contacto",
  horario: "Horario",
  galeria: "Galería del local",
  decoracion: "Decoración de fondo",
  operacion: "Operación",
  cobro: "Cobro",
  "realidad-aumentada": "Realidad aumentada",
};

/** Lo mismo que lee el servidor como «sí» (`Parametro.valor_resuelto`). */
const VALORES_SI = ["1", "true", "si", "sí"];
const esSi = (valor) => VALORES_SI.includes(String(valor ?? "").trim().toLowerCase());

const porGrupo = computed(() => {
  const mapa = new Map();
  for (const p of parametros.value) {
    if (!mapa.has(p.grupo)) mapa.set(p.grupo, []);
    mapa.get(p.grupo).push(p);
  }
  return mapa;
});

async function cargar() {
  cargando.value = true;
  parametros.value = await listarParametros();
  cargando.value = false;
}

/**
 * Un solo aviso a la vez: el temporizador del anterior se cancela, para que
 * no borre antes de tiempo el aviso nuevo.
 */
function avisar(texto, error = false, duracion = 2500) {
  clearTimeout(temporizadorMensaje);
  mensaje.value = { texto, error };
  temporizadorMensaje = setTimeout(() => (mensaje.value = null), duracion);
}

async function guardar(param) {
  guardandoId.value = param.id;
  mensaje.value = null;
  try {
    await actualizarParametro(param.id, { valor: param.valor });
    avisar(`Guardado: ${param.etiqueta}`);
  } catch {
    avisar(`Error guardando ${param.etiqueta}`, true);
  } finally {
    guardandoId.value = null;
  }
}

/**
 * SPEC-026: el interruptor se guarda al tocarlo. Cambia en el acto y, si el
 * servidor no lo guarda (sin red, sesión vencida), vuelve a como estaba y lo
 * avisa, como «Disponible / Agotado» en el menú.
 */
async function alternarBooleano(param, encendido) {
  if (interruptoresOcupados.value.has(param.id)) return;
  const anterior = param.valor;
  param.valor = encendido ? "si" : "no";
  interruptoresOcupados.value.add(param.id);
  try {
    const actualizado = await actualizarParametro(param.id, { valor: param.valor });
    Object.assign(param, actualizado);
    avisar(`Guardado: ${param.etiqueta} — ${encendido ? "Sí" : "No"}`);
  } catch {
    param.valor = anterior;
    avisar(`No se pudo guardar «${param.etiqueta}». Quedó como estaba: revisa la conexión y vuelve a intentarlo.`, true, 5000);
  } finally {
    interruptoresOcupados.value.delete(param.id);
  }
}

/**
 * Subida de imágenes — el "próximo tramo" que quedó pendiente el 2026-08-25.
 * El servidor cachea la configuración 60 s, así que el sitio del cliente
 * puede tardar hasta un minuto en reflejar la imagen nueva.
 */
async function subirImagen(param, evento) {
  const archivo = evento.target.files[0];
  evento.target.value = "";
  if (!archivo) return;
  guardandoId.value = param.id;
  try {
    const actualizado = await subirImagenParametro(param.id, archivo);
    param.valor_resuelto = actualizado.valor_resuelto;
    avisar(`Imagen de «${param.etiqueta}» subida — visible en el sitio en ~1 min`, false, 3500);
  } catch {
    avisar(`Error subiendo la imagen de ${param.etiqueta}`, true, 3500);
  } finally {
    guardandoId.value = null;
  }
}

onMounted(cargar);
</script>

<template>
  <MarcoInterno titulo="Configuración del sitio" ancho="max-w-3xl">
    <AdminPestanas />

    <p v-if="cargando" class="py-8 text-panel-tinta/50">Cargando…</p>

    <!-- SPEC-026: el aviso flota al pie de la pantalla. Arriba de la página
         no se veía al tocar un interruptor del final (Realidad aumentada), y
         un interruptor que no se guardó volvería atrás sin que nadie lo
         notara. La región viva existe siempre, aunque esté vacía: así el
         lector de pantalla anuncia cada aviso. -->
    <div
      role="status"
      class="pointer-events-none fixed inset-x-4 bottom-[max(1rem,env(safe-area-inset-bottom))] z-40 mx-auto max-w-md"
    >
      <Transition
        enter-from-class="opacity-0 translate-y-1" leave-to-class="opacity-0"
        enter-active-class="transition duration-200 motion-reduce:transition-none"
        leave-active-class="transition duration-200 motion-reduce:transition-none"
      >
        <p
          v-if="mensaje"
          class="rounded-lg bg-white px-3.5 py-2.5 text-sm font-semibold shadow-lg ring-1"
          :class="mensaje.error ? 'text-alerta ring-alerta/30' : 'text-panel-marca ring-panel-marca/25'"
        >{{ mensaje.texto }}</p>
      </Transition>
    </div>

    <section
      v-for="[grupo, items] in porGrupo" :key="grupo"
      class="mb-6 overflow-hidden rounded-xl border border-panel-borde bg-white"
    >
      <h2 class="border-b border-panel-borde bg-panel-alt px-4 py-3 text-[13px] font-semibold">
        {{ ETIQUETAS_GRUPO[grupo] || grupo }}
      </h2>

      <div class="divide-y divide-panel-borde">
        <!-- Un sí/no va en una sola fila también en el celular: el nombre a
             la izquierda y el interruptor a la derecha. -->
        <div
          v-for="p in items" :key="p.id"
          class="flex gap-2.5 px-4 py-3.5 sm:flex-row sm:items-center sm:gap-3"
          :class="p.tipo === 'booleano' ? 'flex-row items-center' : 'flex-col'"
        >
          <!-- En un sí/no, el nombre no está atado al interruptor: tocar el
               texto mientras se lee la ayuda no debe cambiar nada. El
               interruptor lleva su propio nombre y la ayuda como descripción. -->
          <label
            :for="p.tipo === 'booleano' ? undefined : `p-${p.id}`"
            class="text-[13px] text-panel-tinta/70 sm:w-52 sm:shrink-0"
            :class="{ 'min-w-0 flex-1 sm:flex-none': p.tipo === 'booleano' }"
          >
            {{ p.etiqueta }}
            <!-- La ayuda dice qué pasa con cada valor: sin ella, "Los meseros
                 también pueden cobrar" no aclaraba que caja cobra siempre
                 (SPEC-014, revisado 2026-09-16). -->
            <span
              v-if="p.ayuda" :id="`ayuda-${p.id}`"
              class="mt-0.5 block text-[11.5px] leading-snug text-panel-tinta/45"
            >{{ p.ayuda }}</span>
          </label>

          <div v-if="p.tipo === 'imagen'" class="flex flex-1 items-center gap-3">
            <img
              v-if="p.valor_resuelto" :src="p.valor_resuelto" alt=""
              class="h-10 w-16 rounded-md object-cover"
            />
            <div v-else class="grid h-10 w-16 place-items-center rounded-md bg-panel-alt text-panel-tinta/30">—</div>
            <input
              type="file" accept="image/*" :disabled="guardandoId === p.id"
              @change="subirImagen(p, $event)"
              class="cursor-pointer text-[12px] file:mr-2 file:cursor-pointer file:rounded-lg file:border-0 file:bg-panel-alt file:px-3 file:py-1.5 file:text-[12px] file:font-semibold"
            />
          </div>

          <!-- SPEC-026: un sí/no se toca y queda guardado, sin «Guardar». -->
          <div v-else-if="p.tipo === 'booleano'" class="shrink-0 sm:flex-1">
            <Interruptor
              :id="`p-${p.id}`"
              :model-value="esSi(p.valor)"
              :etiqueta="p.etiqueta"
              :ocupado="interruptoresOcupados.has(p.id)"
              :aria-describedby="p.ayuda ? `ayuda-${p.id}` : undefined"
              @update:model-value="alternarBooleano(p, $event)"
            />
          </div>

          <template v-else>
            <div class="flex flex-1 items-center gap-2.5">
              <input
                v-if="p.tipo === 'color'" :id="`p-${p.id}`" v-model="p.valor" type="color"
                class="h-9 w-12 cursor-pointer rounded border-0 bg-transparent p-0"
              />
              <input
                v-if="p.tipo === 'color'" v-model="p.valor" type="text" spellcheck="false"
                class="w-28 rounded-lg border border-panel-borde px-2.5 py-2 font-mono text-[13px] uppercase outline-none focus:border-panel-marca"
              />
              <select
                v-else-if="p.clave === 'formato-tiquete'" :id="`p-${p.id}`" v-model="p.valor"
                class="flex-1 rounded-lg border border-panel-borde bg-white px-3 py-2 text-sm outline-none focus:border-panel-marca"
              >
                <option value="rollo">Rollo térmico (80 mm)</option>
                <option value="carta">Carta</option>
              </select>
              <input
                v-else :id="`p-${p.id}`" v-model="p.valor" type="text"
                class="flex-1 rounded-lg border border-panel-borde px-3 py-2 text-sm outline-none focus:border-panel-marca"
              />
            </div>

            <button
              @click="guardar(p)" :disabled="guardandoId === p.id"
              class="cursor-pointer rounded-lg bg-panel-marca px-4 py-2 text-[13px] font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50 sm:shrink-0"
            >{{ guardandoId === p.id ? "…" : "Guardar" }}</button>
          </template>
        </div>
      </div>
    </section>
  </MarcoInterno>
</template>

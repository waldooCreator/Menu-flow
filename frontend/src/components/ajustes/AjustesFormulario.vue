<script setup>
/**
 * Los parámetros del sitio de una sección de Ajustes, con un solo
 * «Guardar cambios» (SPEC-027 §6). Reemplaza a la pestaña «Sitio», que
 * tenía ~90 filas con un botón «Guardar» cada una.
 *
 * Qué parámetros van aquí lo decide `ubicarParametro` (por su `grupo`); el
 * resto de la sección — medios de pago en Cobro, por ejemplo — entra por
 * el slot `despues`, para que la barra de guardar quede al final de todo.
 */
import { computed, onMounted, ref } from "vue";
import { PISTAS, avisosDeColor, bloquesDe, useBorrador, useParametros } from "../../lib/ajustes";
import AjustesGrupo from "./AjustesGrupo.vue";
import AjustesFila from "./AjustesFila.vue";
import AjustesCampo from "./AjustesCampo.vue";
import AjustesBarraGuardar from "./AjustesBarraGuardar.vue";
import AjustesHoja from "./AjustesHoja.vue";
import AjustesVistaPrevia from "./AjustesVistaPrevia.vue";

const props = defineProps({
  seccion: { type: String, required: true },
  vistaPrevia: { type: Boolean, default: false },
});

const { parametros, cargando, error, cargar } = useParametros();
const bloques = computed(() => bloquesDe(props.seccion, parametros.value));
const deLaSeccion = computed(() => bloques.value.flatMap((b) => b.parametros));
const borrador = useBorrador(props.seccion, deLaSeccion);

const etiqueta = (p) => PISTAS[p.clave]?.etiqueta ?? p.etiqueta;
const ayuda = (p) => PISTAS[p.clave]?.ayuda ?? p.ayuda;
const idCampo = (p) => `parametro-${p.id}`;

/**
 * Los bloques en una o dos columnas. En una pantalla ancha, una sección de
 * tres bloques cortos en fila india deja media pantalla vacía y obliga a
 * bajar; en dos columnas se ve entera. Se parte donde las dos queden más
 * parejas, sin cambiar el orden; si no hay cómo (una lista de veinte textos y
 * otra de uno), sigue en una sola.
 */
const pesoDe = (b) => 1 + b.parametros.reduce((n, p) => n + (PISTAS[p.clave]?.largo ? 1.8 : 1), 0);
const columnas = computed(() => {
  const lista = bloques.value;
  if (props.vistaPrevia || lista.length < 2) return [lista];
  const pesos = lista.map(pesoDe);
  const total = pesos.reduce((a, b) => a + b, 0);
  let corte = 1;
  let mejor = Infinity;
  let suma = 0;
  for (let i = 1; i < lista.length; i++) {
    suma += pesos[i - 1];
    const alta = Math.max(suma, total - suma);
    if (alta < mejor) [mejor, corte] = [alta, i];
  }
  return mejor / total > 0.7 ? [lista] : [lista.slice(0, corte), lista.slice(corte)];
});

const avisosColor = computed(() => (props.seccion === "identidad" ? avisosDeColor(borrador.valorDeClave) : {}));

// En el celular la vista previa queda debajo de quince campos: al cambiar un
// color, la barra de guardar ofrece verla sin perder el lugar.
const viendo = ref(false);

onMounted(() => cargar());
</script>

<template>
  <div class="@container flex flex-col">
    <div v-if="cargando" class="flex flex-col gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 3" :key="n" class="h-16 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <div v-else-if="error" class="rounded-grupo bg-white p-5 shadow-grupo">
      <p class="font-bold text-alerta">{{ error }}</p>
      <button type="button" class="aj-boton-suave mt-3" @click="cargar(true)">Volver a intentar</button>
    </div>

    <template v-else>
      <div
        class="grid items-start gap-7"
        :class="{
          '@2xl:grid-cols-[minmax(0,1fr)_minmax(16rem,22rem)] @4xl:gap-10': vistaPrevia,
          '@3xl:grid-cols-2': columnas.length > 1,
        }"
      >
        <div v-for="(columna, i) in columnas" :key="i" class="flex min-w-0 flex-col gap-7">
          <AjustesGrupo v-for="b in columna" :key="b.titulo" :titulo="b.titulo" :ayuda="b.ayuda">
            <AjustesFila
              v-for="p in b.parametros" :key="p.id"
              :etiqueta="etiqueta(p)" :ayuda="ayuda(p)"
              :para="p.tipo === 'booleano' ? '' : idCampo(p)"
              :error="borrador.errores[p.id] || ''"
              :aviso="avisosColor[p.clave] || ''"
              :en-linea="p.tipo === 'booleano'"
              v-slot="{ describe, invalido }"
            >
              <AjustesCampo
                :parametro="p" :id="idCampo(p)"
                :valor="String(borrador.valor(p) ?? '')"
                :imagen="p.tipo === 'imagen' ? borrador.archivos[p.id]?.url || p.valor_resuelto || '' : ''"
                :archivo-pendiente="borrador.archivos[p.id]?.archivo || null"
                :describe="describe" :invalido="invalido"
                @cambiar="borrador.poner(p, $event)"
                @archivo="borrador.ponerArchivo(p, $event)"
              />
            </AjustesFila>
          </AjustesGrupo>

          <p v-if="!bloques.length && !$slots.despues" class="rounded-grupo bg-white p-5 text-ajustes-texto-2 shadow-grupo">
            Esta sección todavía no tiene ajustes.
          </p>
        </div>

        <!-- La vista previa acompaña al formulario mientras se baja (tablet
             y PC) o queda debajo de él (celular). -->
        <aside v-if="vistaPrevia" class="min-w-0 @2xl:sticky @2xl:top-[calc(var(--aj-cabecera,4.5rem)+1.5rem)]">
          <AjustesVistaPrevia :valor="borrador.valorDeClave" :avisos="Object.keys(avisosColor).length" />
        </aside>
      </div>

      <div v-if="$slots.despues" class="mt-10 flex min-w-0 flex-col gap-10">
        <slot name="despues" />
      </div>
    </template>

    <AjustesBarraGuardar
      :cantidad="borrador.cantidad.value"
      :guardando="borrador.guardando.value"
      :resultado="borrador.resultado.value"
      @guardar="borrador.guardar"
      @descartar="borrador.descartar"
    >
      <button v-if="vistaPrevia" type="button" class="aj-boton-suave px-3.5 @2xl:hidden" @click="viendo = true">Vista previa</button>
    </AjustesBarraGuardar>

    <AjustesHoja v-if="vistaPrevia" :abierta="viendo" titulo="Vista previa" gris @cerrar="viendo = false">
      <AjustesVistaPrevia sin-titulo :valor="borrador.valorDeClave" :avisos="Object.keys(avisosColor).length" />
    </AjustesHoja>
  </div>
</template>

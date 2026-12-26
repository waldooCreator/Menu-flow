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
import { computed, onMounted } from "vue";
import { PISTAS, bloquesDe, useBorrador, useParametros } from "../../lib/ajustes";
import AjustesGrupo from "./AjustesGrupo.vue";
import AjustesFila from "./AjustesFila.vue";
import AjustesCampo from "./AjustesCampo.vue";
import AjustesBarraGuardar from "./AjustesBarraGuardar.vue";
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
        :class="{ '@4xl:grid-cols-[minmax(0,1fr)_minmax(17rem,22rem)] @4xl:gap-10': vistaPrevia }"
      >
        <div class="flex min-w-0 flex-col gap-7">
          <AjustesGrupo v-for="b in bloques" :key="b.titulo" :titulo="b.titulo" :ayuda="b.ayuda">
            <AjustesFila
              v-for="p in b.parametros" :key="p.id"
              :etiqueta="etiqueta(p)" :ayuda="ayuda(p)"
              :para="p.tipo === 'booleano' ? '' : idCampo(p)"
              :error="borrador.errores[p.id] || ''"
              :en-linea="p.tipo === 'booleano'"
              v-slot="{ describe, invalido }"
            >
              <AjustesCampo
                :parametro="p" :id="idCampo(p)"
                :valor="String(borrador.valor(p) ?? '')"
                :imagen="borrador.archivos[p.id]?.url || p.valor_resuelto || ''"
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

        <!-- La vista previa acompaña al formulario mientras se baja (PC) o
             queda debajo de él (celular), siempre a la vista del último
             cambio. -->
        <aside v-if="vistaPrevia" class="min-w-0 @4xl:sticky @4xl:top-[calc(var(--aj-cabecera,4.5rem)+1.5rem)]">
          <AjustesVistaPrevia :valor="borrador.valorDeClave" />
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
    />
  </div>
</template>

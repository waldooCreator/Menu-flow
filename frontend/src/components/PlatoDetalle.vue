<script setup>
/**
 * La hoja de detalle de un plato o de una promo (SPEC-026, etapa 5; decisión 5): lo que se
 * abre al tocar su foto o su nombre en el menú. Reemplaza a `PromocionDetalle.vue`: la
 * promo conserva lo que ya mostraba (lo que incluye y hasta cuándo vale, SPEC-023), ahora
 * en el marco común, y sus textos fijos («Cerrar», «Agregar al pedido») salen de la
 * configuración.
 *
 * El plato llega como el MISMO objeto del menú, no una copia: el refresco de 60 s
 * (SPEC-017) le cambia `disponible` con la hoja abierta, y el pie pasa a «Agotado hoy» sin
 * cerrarla (H13). Lo mismo con `modelo_3d`: si el administrador reescala, reemplaza o quita
 * el modelo, o apaga la AR, la hoja lo refleja en el siguiente refresco (spec §2.9).
 *
 * Etapa 6 (decisiones 6, 7 y 10): con un modelo publicado, el ícono de AR arriba a la
 * izquierda cambia la foto por el visor 3D, que se descarga en ese momento (regla 3). Debajo,
 * la ayuda, el estado de la carga y, según el equipo, la nota de la mesa o el aviso con el QR
 * (spec §3 y §4).
 */
import { computed, defineAsyncComponent, onErrorCaptured, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import HojaDetalle from "./HojaDetalle.vue";
import { formatearMoneda } from "../lib/tema";
import { esPromocion, textoVigencia } from "../lib/promociones";
import { urlDelPlato } from "../lib/enlacePlato";
import { arFallidaEnEstaVisita } from "../lib/visor3d";
import { useCarritoStore } from "../stores/carrito";

// SPEC-026 (regla 3, R1): el visor y model-viewer van en chunks aparte, que se piden al tocar
// el ícono o al entrar por el QR de un plato.
const VisorModelo3D = defineAsyncComponent(() => import("./VisorModelo3D.vue"));

// Lo más que «Reintentar» espera al menú antes de volver a montar el visor de todos modos.
const ESPERA_MAXIMA_DEL_MENU_MS = 15000;

const props = defineProps({
  plato: { type: Object, required: true },
  config: { type: Object, default: () => ({}) },
  // Cuántas unidades de este plato van ya en el pedido.
  cantidad: { type: Number, default: 0 },
  // "3d" cuando se entra por el QR de un plato: abre directo en el visor (spec §4.2).
  vistaInicial: { type: String, default: "" },
});
// `refrescar` lleva una función que avisa cuando el menú ya se volvió a pedir.
const emit = defineEmits(["agregar", "cerrar", "refrescar"]);

const route = useRoute();
const router = useRouter();
const carrito = useCarritoStore();

const tituloId = computed(() => `hoja-plato-${props.plato.id}`);
const promo = computed(() => esPromocion(props.plato));
const vigencia = computed(() =>
  textoVigencia(props.plato, props.config["texto-promo-hasta"] || "Válida hasta"));

const textos = computed(() => {
  const c = props.config;
  return {
    cerrar: c["texto-cerrar"] || "Cerrar",
    agregar: c["texto-agregar-al-pedido"] || "Agregar al pedido",
    enElPedido: c["texto-en-el-pedido"] || "en el pedido",
    agotado: c["texto-plato-agotado"] || "Agotado hoy",
    incluye: c["texto-promo-incluye"] || "Incluye",
    reintentar: c["texto-reintentar"] || "Reintentar",
    // SPEC-026, grupo «Realidad aumentada» (etapa 4).
    ver3d: c["texto-ver-en-3d"] || "Ver en 3D",
    verEnTuMesa: c["texto-ver-en-tu-mesa"] || "Ver en tu mesa",
    preparando: c["texto-ar-preparando"] || "Preparando el plato para tu mesa…",
    ayudaMesa: c["texto-ar-ayuda-mesa"] || "Se ve a tamaño real: para verlo de cerca, acerca el celular.",
    // Pregunta 23: si el restaurante lo deja vacío, no se muestra.
    avisoPresentacion: c["texto-ar-aviso-presentacion"] ?? "La presentación puede variar ligeramente.",
    instrucciones: c["texto-ar-instrucciones-3d"] || "Gíralo con un dedo y acércalo con dos.",
    cargando: c["texto-ar-cargando"] || "Cargando el plato en 3D…",
    error: c["texto-ar-error"] || "No se pudo cargar el plato en 3D.",
    noCompatible: c["texto-ar-no-compatible"] || "Este equipo no puede mostrar el plato en tu mesa.",
    falloCamara: c["texto-ar-fallo-camara"]
      || "No se pudo abrir la cámara. Revisa el permiso de cámara del navegador y vuelve a intentarlo.",
    volverAIntentar: c["texto-ar-volver-a-intentar"] || "Volver a intentar",
    avisoRecarga: c["texto-ar-aviso-recarga"]
      || "Para volver a intentarlo hay que recargar la página, y se perderá el pedido que no has enviado. ¿Seguir?",
    qr: c["texto-ar-qr"] || "Escanea este código con tu celular para verlo en tu mesa.",
    salir: c["texto-ar-salir"] || "Salir",
    alt: `${c["texto-ar-alt"] || "Modelo 3D de"} ${props.plato.nombre}`,
  };
});
const textosVisor = computed(() => ({
  verEnTuMesa: textos.value.verEnTuMesa,
  preparando: textos.value.preparando,
  salir: textos.value.salir,
}));

// ===== El visor 3D (SPEC-026, etapa 6) =====
// Desde el QR de un plato se entra directo al 3D, solo si el plato trae modelo: si no (se quitó,
// o el interruptor general está en No), la hoja abre con la foto y sin aviso (A15).
const vista = ref(props.vistaInicial === "3d" && props.plato.modelo_3d ? "3d" : "foto");
const en3d = computed(() => vista.value === "3d" && Boolean(props.plato.modelo_3d));

const cargado = ref(false);
const errorVisor = ref(false);
// «Reintentar» volvió a pedir el menú y espera la respuesta.
const recargando = ref(false);
// Si el equipo puede llevarlo a la mesa, según el visor: null mientras no se sabe, "con" o "sin".
const ar = ref(null);
const arFallidaAqui = ref(false);
const arFallida = computed(() => arFallidaAqui.value || arFallidaEnEstaVisita.value);
const intento = ref(0);

// El visor se vuelve a montar con la URL nueva (reescalado, reemplazo) o al reintentar.
const claveVisor = computed(() =>
  `${props.plato.modelo_3d}|${props.plato.modelo_3d_usdz ?? ""}|${intento.value}`);

watch([en3d, claveVisor], () => {
  cargado.value = false;
  errorVisor.value = false;
  ar.value = null;
});

// Si el plato pierde el modelo con la hoja abierta, vuelve a la foto y se queda ahí (spec §2.9).
watch(() => props.plato.modelo_3d, (url) => {
  if (!url) vista.value = "foto";
});

// Tocar el ícono otra vez vuelve a la foto, también mientras el modelo carga (A13).
function alternarVista() {
  vista.value = en3d.value ? "foto" : "3d";
}

// La descarga del componente del visor también puede fallar (sin red): es el mismo error.
onErrorCaptured((error) => {
  if (!en3d.value) return;
  console.error(error);
  errorVisor.value = true;
  return false;
});

/**
 * «Reintentar» (spec §2.7, A10): vuelve a pedir el menú y monta el visor con la URL que llegue.
 * Si el plato ya no trae modelo, `modelo_3d` queda en null y la hoja vuelve a la foto, sin el
 * ícono.
 */
async function reintentar() {
  errorVisor.value = false;
  recargando.value = true;
  await Promise.race([
    new Promise((listo) => emit("refrescar", listo)),
    new Promise((listo) => setTimeout(listo, ESPERA_MAXIMA_DEL_MENU_MS)),
  ]);
  recargando.value = false;
  intento.value += 1;
}

// Lo que dice la región que anuncia el lector de pantalla: la carga o el error.
const estadoVisor = computed(() => {
  if (!en3d.value) return "";
  if (errorVisor.value) return textos.value.error;
  return cargado.value ? "" : textos.value.cargando;
});

/**
 * La cámara no se abrió (D28): en Android, model-viewer no deja reintentar sin recargar, así
 * que se recarga la página en este mismo plato y en 3D. El pedido vive solo en memoria
 * (SPEC-002): si hay algo, se avisa antes (pregunta 21).
 */
function volverAIntentar() {
  if (carrito.totalUnidades > 0 && !window.confirm(textos.value.avisoRecarga)) return;
  location.replace(urlDelPlato(router, route, props.plato.id, { vista: "3d" }));
}

// El QR a este mismo plato, ya en 3D (spec §4): en un equipo sin AR o si la cámara falló. Negro
// sobre blanco, el valor por defecto de la librería, como el del pedido y el de las mesas.
const qr = ref("");
const necesitaQr = computed(() => en3d.value && (arFallida.value || ar.value === "sin"));

watch(necesitaQr, async (necesita) => {
  if (!necesita || qr.value) return;
  try {
    const { default: QRCode } = await import("qrcode");
    qr.value = await QRCode.toDataURL(urlDelPlato(router, route, props.plato.id, { vista: "3d" }), {
      errorCorrectionLevel: "M", margin: 2, scale: 8,
    });
  } catch (error) {
    // Sin QR, el aviso se sigue leyendo; no vale la pena un segundo error en la hoja.
    console.error(error);
  }
}, { immediate: true });
</script>

<template>
  <HojaDetalle :titulo-id="tituloId" :texto-cerrar="textos.cerrar" @cerrar="emit('cerrar')">
    <template #medios>
      <VisorModelo3D
        v-if="en3d"
        :key="claveVisor"
        :src="plato.modelo_3d"
        :ios-src="plato.modelo_3d_usdz"
        :alt="textos.alt"
        :textos="textosVisor"
        @cargado="cargado = true"
        @error="errorVisor = true"
        @con-ar="ar = 'con'"
        @sin-ar="ar = 'sin'"
        @ar-fallida="arFallidaAqui = true"
      >
        <template #poster>
          <img
            v-if="plato.foto" :src="plato.foto" alt=""
            class="h-full w-full object-cover"
            :class="{ 'grayscale-[0.75] opacity-75': !plato.disponible }"
          />
          <div
            v-else
            class="grid h-full w-full place-items-center bg-marca font-display text-6xl font-light text-lienzo"
          >{{ plato.nombre.charAt(0) }}</div>
        </template>
      </VisorModelo3D>

      <template v-else>
        <img
          v-if="plato.foto" :src="plato.foto" :alt="plato.nombre"
          class="h-full w-full object-cover"
          :class="{ 'grayscale-[0.75] opacity-75': !plato.disponible }"
        />
        <div
          v-else aria-hidden="true"
          class="grid h-full w-full place-items-center bg-marca font-display text-6xl font-light text-lienzo"
        >{{ plato.nombre.charAt(0) }}</div>
      </template>

      <span
        v-if="vigencia"
        class="absolute bottom-3 left-3 rounded-full bg-acento px-3.5 py-1.5 text-[11px] font-semibold tracking-[0.08em] text-tinta uppercase"
      >{{ vigencia }}</span>

      <!-- El ícono de AR (spec §2.1): solo con modelo publicado y el interruptor general en Sí,
           que es cuando la API trae `modelo_3d`. Un cubo entre corchetes. -->
      <button
        v-if="plato.modelo_3d"
        type="button"
        :aria-pressed="en3d"
        :aria-label="textos.ver3d"
        :title="textos.ver3d"
        class="absolute top-3 left-3 grid size-11 cursor-pointer place-items-center rounded-full shadow-sm transition-colors"
        :class="en3d ? 'bg-marca text-lienzo' : 'bg-lienzo text-marca'"
        @click="alternarVista"
      >
        <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
          <path
            d="M3.5 8V5a1.5 1.5 0 0 1 1.5-1.5h3M16 3.5h3A1.5 1.5 0 0 1 20.5 5v3M20.5 16v3a1.5 1.5 0 0 1-1.5 1.5h-3M8 20.5H5A1.5 1.5 0 0 1 3.5 19v-3M12 7l4.5 2.5v5L12 17l-4.5-2.5v-5zM7.5 9.5L12 12l4.5-2.5M12 12v5"
            fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"
          />
        </svg>
      </button>
    </template>

    <!-- Lo que pasa con el visor: «Cargando…» o el error. La región existe siempre, para que el
         lector de pantalla anuncie el cambio (A10). -->
    <p
      role="status"
      class="text-[13.5px] leading-snug font-medium text-marca"
      :class="{ 'mb-3': estadoVisor }"
    >{{ estadoVisor }}</p>

    <div v-if="en3d" class="mb-5 flex flex-col gap-2.5 border-b border-marca/15 pb-5 text-[13.5px] leading-snug">
      <button
        v-if="errorVisor"
        type="button"
        class="min-h-11 self-start cursor-pointer rounded-full border border-marca px-5 text-[12px] font-semibold tracking-[0.10em] text-marca uppercase"
        @click="reintentar"
      >{{ textos.reintentar }}</button>
      <p v-else class="opacity-80">{{ textos.instrucciones }}</p>

      <!-- Con AR: la nota junto a «Ver en tu mesa» (spec §2.5) y la de la presentación. -->
      <template v-if="ar === 'con' && !arFallida">
        <p class="opacity-80">{{ textos.ayudaMesa }}</p>
        <p v-if="textos.avisoPresentacion" class="text-[12.5px] opacity-65">{{ textos.avisoPresentacion }}</p>
      </template>

      <!-- Sin AR, o la cámara no se abrió: el aviso y el QR a este plato (spec §3 y §4). -->
      <section
        v-if="necesitaQr"
        class="mt-1 flex flex-col items-center gap-3 rounded-2xl bg-marca-suave px-4 py-4 text-center"
      >
        <p class="max-w-[32ch] font-medium text-marca">{{ arFallida ? textos.falloCamara : textos.noCompatible }}</p>
        <button
          v-if="arFallida"
          type="button"
          class="min-h-11 cursor-pointer rounded-full bg-marca px-5 text-[12px] font-semibold tracking-[0.10em] text-lienzo uppercase"
          @click="volverAIntentar"
        >{{ textos.volverAIntentar }}</button>
        <figure v-if="qr" class="flex flex-col items-center gap-2">
          <img :src="qr" :alt="textos.qr" width="160" height="160" class="size-40 rounded-lg [image-rendering:pixelated]" />
          <figcaption aria-hidden="true" class="max-w-[30ch] text-[12.5px] opacity-75">{{ textos.qr }}</figcaption>
        </figure>
      </section>
    </div>

    <div class="flex items-start justify-between gap-4">
      <h2
        :id="tituloId"
        class="min-w-0 font-display text-[30px] leading-[1.05] font-light break-words text-marca sm:text-[36px]"
      >{{ plato.nombre }}</h2>
      <span class="shrink-0 pt-1 text-lg font-semibold whitespace-nowrap text-marca">
        {{ formatearMoneda(plato.precio) }}
      </span>
    </div>

    <!-- La descripción es la lista de ingredientes (SPEC-003), no una frase publicitaria -->
    <p v-if="plato.descripcion" class="mt-2.5 text-[15px] leading-snug opacity-80">{{ plato.descripcion }}</p>

    <!-- Lo que incluye una promo, cada cosa con su cantidad y su especificación (SPEC-023) -->
    <template v-if="promo">
      <h3 class="mt-6 mb-2 text-[11px] font-semibold tracking-[0.16em] text-marca/60 uppercase">
        {{ textos.incluye }}
      </h3>
      <ul class="divide-y divide-marca/10 border-y border-marca/10">
        <li v-for="c in plato.componentes" :key="c.id" class="flex gap-3.5 py-3.5">
          <span class="grid size-9 shrink-0 place-items-center rounded-full bg-marca-suave text-[14px] font-bold text-marca">
            {{ c.cantidad }}
          </span>
          <div class="min-w-0">
            <p class="text-[15px] leading-tight font-medium tracking-[0.02em] break-words uppercase">{{ c.nombre }}</p>
            <p v-if="c.especificacion" class="mt-1 text-[13.5px] leading-snug opacity-75">{{ c.especificacion }}</p>
          </div>
        </li>
      </ul>
    </template>

    <p v-if="plato.alergenos" class="mt-3 text-xs text-marca/70">{{ plato.alergenos }}</p>

    <div v-if="plato.estadisticas?.length" class="mt-4 flex flex-wrap gap-x-6 gap-y-3 border-t border-marca/15 pt-4">
      <div v-for="(dato, i) in plato.estadisticas" :key="i" class="flex flex-col gap-1">
        <b class="text-[17px] font-medium text-marca">{{ dato[0] }}</b>
        <span class="text-[11px] font-medium tracking-[0.13em] text-marca/60 uppercase">{{ dato[1] }}</span>
      </div>
    </div>

    <ul v-if="plato.etiquetas?.length" class="mt-4 flex flex-wrap gap-1.5">
      <li
        v-for="et in plato.etiquetas" :key="et"
        class="rounded-full bg-marca-suave px-3 py-1.5 text-[10px] font-semibold tracking-[0.10em] text-marca uppercase"
      >{{ et }}</li>
    </ul>

    <template #pie>
      <button
        v-if="plato.disponible"
        type="button"
        class="min-h-13 w-full cursor-pointer rounded-full bg-marca px-5 text-[13px] font-medium tracking-[0.10em] text-lienzo uppercase transition-transform active:scale-[0.98]"
        @click="emit('agregar', plato)"
      >
        {{ textos.agregar }}<template v-if="cantidad"> · {{ cantidad }} {{ textos.enElPedido }}</template>
      </button>
      <p
        v-else
        class="rounded-full bg-marca-suave py-3.5 text-center text-[12px] font-semibold tracking-[0.12em] text-marca uppercase"
      >{{ textos.agotado }}</p>
    </template>
  </HojaDetalle>
</template>

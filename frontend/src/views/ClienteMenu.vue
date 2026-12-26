<script setup>
/**
 * Página del cliente — port del diseño de Fase 0 (`/prototipo`) a Vue con
 * Tailwind, consumiendo la API real.
 *
 * Estructura y reglas: [[Modelo de Pagina del Cliente]] y [[Sistema de Diseno]].
 * Hero a pantalla completa con parallax de recorrido largo, filtros pegajosos
 * con scroll-spy, menú en rejilla (lista en móvil), y "Encuéntranos" al final.
 */

import { ref, onMounted, onUnmounted, computed, nextTick, useTemplateRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { obtenerConfiguracionPublica } from "../api/configuracion";
import { listarCategorias, listarPlatos, listarObservacionesRapidas } from "../api/menu";
import { validarMesa } from "../api/pedidos";
import { useCarritoStore } from "../stores/carrito";
import { useMesaVivaStore } from "../stores/mesaViva";
import { aplicarTemaCliente, formatearMoneda } from "../lib/tema";
import { useHeroParallax } from "../lib/useHeroParallax";
import { prepararEntradaLateral } from "../lib/useEntradaLateral";
import CarritoPanel from "../components/CarritoPanel.vue";
import BarraMesa from "../components/BarraMesa.vue";
import DecoracionesFondo from "../components/DecoracionesFondo.vue";
import MapaUbicacion from "../components/MapaUbicacion.vue";
import PlatoDetalle from "../components/PlatoDetalle.vue";
import { esPromocion, resumenComponentes, textoVigencia } from "../lib/promociones";
import { consultaSinHoja } from "../lib/enlacePlato";

const route = useRoute();
const router = useRouter();
const carrito = useCarritoStore();
const vivo = useMesaVivaStore();

const config = ref({});
const categorias = ref([]);
const platos = ref([]);
const observacionesRapidas = ref([]);
const cargando = ref(true);
const error = ref(null);
const carritoAbierto = ref(false);
// Clave de la sección visible: "promociones" o el id de la categoría como
// texto — así las dos caben en el mismo scroll-spy.
const categoriaActiva = ref(null);
// La hoja de detalle (SPEC-026, etapa 5). Guarda EL OBJETO del menú y no una copia: el
// refresco de 60 s le cambia `disponible` con la hoja abierta (H13).
const platoAbierto = ref(null);
const avisoHoja = ref("");

const rejilla = useTemplateRef("rejilla");
const barraFiltros = useTemplateRef("barraFiltros");
const { contenedor, fondo, contenido, flechaOculta, fueraDelHero } = useHeroParallax();
let temporizadorDisponibilidad = null;

function aplicarDisponibilidad(nuevos) {
  const porId = new Map(nuevos.map((plato) => [plato.id, plato]));
  for (const plato of platos.value) {
    const actualizado = porId.get(plato.id);
    if (actualizado) {
      plato.disponible = actualizado.disponible;
      plato.estado_promocion = actualizado.estado_promocion;
      // SPEC-026 (D24, A14): publicar, despublicar, reescalar, reemplazar, quitar y el
      // interruptor general llegan así a los menús abiertos, también con la hoja en 3D.
      plato.modelo_3d = actualizado.modelo_3d;
      plato.modelo_3d_usdz = actualizado.modelo_3d_usdz;
    } else if (esPromocion(plato)) {
      // La promo dejó de estar vigente (SPEC-023). Se marca no disponible
      // ANTES de sacarla del menú: si ya estaba en el carrito, es el mismo
      // objeto, y el carrito la muestra como agotada en vez de dejar que el
      // pedido falle al generar el QR.
      plato.disponible = false;
    }
  }
  // Las promos que salieron desaparecen, y las que empezaron a valer mientras
  // el cliente miraba el menú aparecen.
  const presentes = new Set(platos.value.map((p) => p.id));
  platos.value = [
    ...platos.value.filter((p) => !esPromocion(p) || porId.has(p.id)),
    ...nuevos.filter((p) => esPromocion(p) && !presentes.has(p.id)),
  ];
}

async function refrescarDisponibilidad() {
  try {
    aplicarDisponibilidad(await listarPlatos());
  } catch {
    // El menú que ya está visible sigue siendo usable si una consulta falla.
  }
}

/** «Reintentar» del visor 3D (SPEC-026, A10): vuelve a pedir el menú y avisa al terminar. */
async function refrescarDesdeLaHoja(listo) {
  await refrescarDisponibilidad();
  listo?.();
}

function alVolverAlMenu() {
  if (document.visibilityState === "visible") refrescarDisponibilidad();
}

const moneda = { format: formatearMoneda };

// SPEC-023: las promociones van de primera, y solo si hay alguna.
const promociones = computed(() => platos.value.filter(esPromocion));
const tituloPromociones = computed(() => config.value["titulo-promociones"] || "Promociones");
const prefijoVigencia = computed(() => config.value["texto-promo-hasta"] || "Válida hasta");

// ===== Hoja de detalle (SPEC-026, etapa 5) =====
// La hoja vive en la dirección (`?plato=<id>`, D11). Abrirla agrega una entrada al
// historial, así el botón atrás la cierra sin salir del sitio, y un enlace la abre al
// cargar la página.

// Cada «+» conserva el nombre de su plato para el lector de pantalla.
const textoAgregar = computed(() => config.value["texto-agregar-al-pedido"] || "Agregar al pedido");

let cerrandoHoja = false;
// La hoja se abrió al cargar la página, desde un enlace o el QR de un plato: al cerrarla,
// la página tiene que quedar en la tarjeta del plato (H6).
let hojaPorEnlace = false;
// El plato de la hoja que está saliendo, para devolverle el foco al terminar (H4), y si
// además hay que llevar la página hasta su tarjeta (H6).
let ultimaHoja = null;
let tarjetaPendiente = null;
let temporizadorAviso = null;

function abrirPlato(p) {
  router.push({ query: { ...consultaSinHoja(route.query), plato: p.id } });
}

/** La entrada anterior del historial es este mismo menú sin la hoja: atrás la cierra. */
function atrasCierraLaHoja() {
  const sinHoja = router.resolve({
    name: route.name, params: route.params, query: consultaSinHoja(route.query),
  });
  return router.options.history.state?.back === sinHoja.fullPath;
}

function cerrarHoja() {
  // Sin `plato` en la dirección, ya la cerró el historial: un `close` que llega tarde no
  // debe retroceder dos veces ni sacar al visitante del sitio.
  if (route.query.plato == null || cerrandoHoja) return;
  cerrandoHoja = true;
  if (atrasCierraLaHoja()) {
    router.back();
  } else {
    hojaPorEnlace = true;
    router.replace({ query: consultaSinHoja(route.query) });
  }
}

// Agregar desde la hoja suma una unidad y la cierra (spec §1.5).
function agregarDesdeHoja(p) {
  carrito.agregar(p);
  cerrarHoja();
}

function avisar(texto) {
  clearTimeout(temporizadorAviso);
  avisoHoja.value = texto;
  temporizadorAviso = setTimeout(() => { avisoHoja.value = ""; }, 6000);
}

/**
 * El mesero acaba de habilitar la mesa (SPEC-028 §C). Con el carrito abierto
 * lo dice el carrito; si ya venía habilitada al entrar, lo dice la barra.
 */
watch(() => ({ ...vivo.directo }), (ahora, antes) => {
  if (!antes.sabido || carritoAbierto.value) return;
  if (ahora.habilitado && !antes.habilitado) {
    avisar(carrito.totalUnidades
      ? "¡Listo! Su mesa ya puede pedir. Abra «Ver pedido» y envíelo a cocina."
      : "¡Listo! Su mesa ya puede pedir. Escoja sus platos y envíelos a cocina.");
  }
});

// Cerró el carrito mientras se enviaba: el resultado no puede quedarse sin decir.
watch(() => carrito.ultimoPedido, (pedido) => {
  if (pedido && !carritoAbierto.value) avisar("Su pedido ya está en cocina.");
});

/** La página queda en la tarjeta del plato; sin animación con prefers-reduced-motion. */
function mostrarTarjeta(id) {
  const sinMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(`plato-${id}`)?.scrollIntoView({ behavior: sinMovimiento ? "instant" : "smooth" });
}

/**
 * Cuando la hoja termina de salir: si se abrió desde un enlace, la página va a la tarjeta
 * del plato (H6), y el foco vuelve a su nombre (H4). Va aquí y no al cambiar la dirección:
 * al volver atrás, el navegador restaura el desplazamiento que tenía el menú y cancelaría
 * el movimiento hacia la tarjeta.
 */
function alSalirLaHoja() {
  if (platoAbierto.value || ultimaHoja == null) return;
  if (tarjetaPendiente === ultimaHoja) mostrarTarjeta(ultimaHoja);
  tarjetaPendiente = null;
  document.querySelector(`#plato-${ultimaHoja} [aria-haspopup="dialog"]`)?.focus({ preventScroll: true });
}

/**
 * Abre o cierra la hoja según la dirección. El plato se busca en el menú ya cargado y nunca
 * se pide por id: `GET /platos/<id>/` no filtra las promos programadas (SPEC-023).
 */
function sincronizar() {
  if (cargando.value || error.value) return;
  cerrandoHoja = false;
  const id = route.query.plato;
  const anterior = platoAbierto.value;

  if (id == null) {
    platoAbierto.value = null;
    if (anterior) {
      ultimaHoja = anterior.id;
      tarjetaPendiente = hojaPorEnlace ? anterior.id : null;
    }
    hojaPorEnlace = false;
    return;
  }

  const plato = platos.value.find((p) => String(p.id) === String(id));
  if (plato) {
    platoAbierto.value = plato;
    return;
  }
  // Se borró, o es una promo que dejó de valer: el menú, un aviso breve y sin hoja (H7).
  platoAbierto.value = null;
  avisar(config.value["texto-plato-no-disponible"] || "Ese plato ya no está en el menú.");
  router.replace({ query: consultaSinHoja(route.query) });
}

watch(() => route.query.plato, sincronizar);

/**
 * Entrada por enlace o por el QR de un plato (H6, H14). Si la entrada anterior del
 * historial no es este menú, se reescribe: debajo, el menú sin la hoja, y encima, la
 * hoja. Así un solo toque de atrás la cierra y deja al visitante en el menú también en el
 * iPhone y en el PC, donde el botón atrás no cierra el diálogo por su cuenta como en
 * Android. Si el plato ya no está, no se toca el historial: sale el aviso.
 */
async function prepararEntradaPorEnlace() {
  const id = route.query.plato;
  if (id == null || atrasCierraLaHoja()) return;
  if (!platos.value.some((p) => String(p.id) === String(id))) return;
  const conHoja = route.query;
  await router.replace({ query: consultaSinHoja(conHoja) });
  await router.push({ query: conHoja });
}

const platosPorCategoria = computed(() => {
  const mapa = new Map(categorias.value.map((c) => [c.id, []]));
  for (const p of platos.value) {
    if (mapa.has(p.categoria_id)) mapa.get(p.categoria_id).push(p);
  }
  return mapa;
});

// Papel tapiz del tema (SPEC-007): si el restaurante no lo configura,
// el menú simplemente queda liso.
const patronDeco = computed(() => config.value["deco-patron"] || "");

const fondoHero = computed(() => {
  const url = config.value["hero-imagen-fondo"];
  return url ? { backgroundImage: `url(${url})` } : {};
});

function irACategoria(clave) {
  document.getElementById(`cat-${clave}`)?.scrollIntoView({ behavior: "smooth" });
}

/** Scroll-spy: resalta solo el chip de la categoría que se está viendo. */
function activarScrollSpy() {
  const titulos = document.querySelectorAll("[data-categoria]");
  const spy = new IntersectionObserver(
    (entradas) => {
      entradas.forEach((en) => {
        if (en.isIntersecting) categoriaActiva.value = en.target.dataset.categoria;
      });
    },
    { rootMargin: "-40% 0px -55% 0px", threshold: 0 }
  );
  titulos.forEach((t) => spy.observe(t));
}

onMounted(async () => {
  try {
    const [cfg, cats, pls, obs] = await Promise.all([
      obtenerConfiguracionPublica(), listarCategorias(), listarPlatos(), listarObservacionesRapidas(),
    ]);

    // El tema se aplica ANTES de pintar el menú: evita el salto de paleta
    // por defecto que advertía ADR-006.
    aplicarTemaCliente(cfg);

    config.value = cfg;
    categorias.value = cats;
    platos.value = pls;
    observacionesRapidas.value = obs;
    if (pls.some(esPromocion)) categoriaActiva.value = "promociones";
    else if (cats.length) categoriaActiva.value = String(cats[0].id);

    // Entrada por QR de mesa (SPEC-001): si el código no existe, se sigue en
    // modo sin mesa — no se le muestra un error crudo al cliente. El QR
    // escaneado manda sobre la mesa recordada de esta visita (SPEC-027 §3).
    const codigoMesa = route.params.codigo;
    if (codigoMesa) {
      const mesa = await validarMesa(codigoMesa);
      if (mesa.encontrada) carrito.fijarMesa(mesa.codigo, mesa.nombre, mesa.zona_nombre ?? null);
      else carrito.olvidarMesa();
    } else if (carrito.mesaCodigo) {
      // Entró por `/` pero en esta pestaña ya había escaneado una mesa: sigue
      // en ella. Se revisa por detrás que siga activa (sin hacer esperar al
      // menú); si la desactivaron o le cambiaron el QR, pasa a domicilio.
      validarMesa(carrito.mesaCodigo)
        .then((mesa) => {
          if (mesa.encontrada) carrito.fijarMesa(mesa.codigo, mesa.nombre, mesa.zona_nombre ?? carrito.mesaZona);
          else carrito.olvidarMesa();
        })
        .catch(() => {});
    }

    // Mientras `cargando`, los cambios de dirección no abren ni cierran nada.
    await prepararEntradaPorEnlace();
    cargando.value = false;
    // Entrada por enlace (`?plato=<id>`): la hoja se abre con el menú ya cargado.
    sincronizar();
    hojaPorEnlace = platoAbierto.value != null;
    await nextTick();

    if (rejilla.value) {
      prepararEntradaLateral(rejilla.value, [...rejilla.value.children]);
    }
    if (barraFiltros.value) {
      prepararEntradaLateral(barraFiltros.value, [...barraFiltros.value.children], { escalon: 70 });
    }
    activarScrollSpy();
    temporizadorDisponibilidad = setInterval(refrescarDisponibilidad, 60000);
    document.addEventListener("visibilitychange", alVolverAlMenu);
  } catch (e) {
    error.value = `No se pudo cargar el menú. ¿Está corriendo la API en ${import.meta.env.VITE_API_URL}?`;
    cargando.value = false;
    console.error(e);
  }
});

onUnmounted(() => {
  clearInterval(temporizadorDisponibilidad);
  clearTimeout(temporizadorAviso);
  document.removeEventListener("visibilitychange", alVolverAlMenu);
});
</script>

<template>
  <!-- `isolate` acota el papel tapiz (-z-10) a esta caja: sin él se iría
       detrás del fondo del documento y no se vería. -->
  <div class="relative isolate min-h-screen overflow-x-clip bg-lienzo text-tinta font-sans">
    <!-- Papel tapiz sobre TODO el fondo beige de la página. El hero y la
         sección "Encuéntranos" tienen fondo propio opaco, así que lo tapan
         en sus tramos — el tapiz solo asoma donde el fondo es beige. -->
    <DecoracionesFondo :patron="patronDeco" />

    <!-- ===== Barra superior ===== -->
    <header
      class="fixed inset-x-0 top-0 z-50 flex h-[72px] items-center border-b transition-colors duration-500"
      :class="fueraDelHero
        ? 'border-marca/15 bg-lienzo'
        : 'border-transparent bg-transparent'"
    >
      <div class="mx-auto flex w-full max-w-[1185px] items-center justify-between px-6">
        <span
          class="font-display text-2xl transition-colors duration-500"
          :class="fueraDelHero ? 'text-marca' : 'text-white'"
        >{{ config["nombre-restaurante"] || "…" }}</span>

        <a
          href="#encuentranos"
          class="inline-flex min-h-11 items-center rounded-full bg-acento px-5 py-3 text-[11px] font-semibold tracking-[0.12em] text-tinta uppercase transition-transform hover:-translate-y-px sm:text-[13px]"
        >{{ config["etiqueta-encuentranos"] || "Encuéntranos" }}</a>
      </div>
    </header>

    <!-- ===== Hero: contenedor alto que da el recorrido del parallax ===== -->
    <div ref="contenedor" class="relative h-[200vh] bg-[#10241B]">
      <section class="hero-fijo flex items-center justify-center overflow-hidden">
        <div
          ref="fondo"
          class="absolute inset-x-0 -top-[8%] h-[118%] bg-cover bg-center"
          :style="fondoHero"
        ></div>
        <div class="absolute inset-0 bg-gradient-to-b from-black/55 via-black/25 to-black/75"></div>

        <div ref="contenido" class="relative z-10 max-w-3xl px-6 text-center text-white">
          <p
            v-if="carrito.mesaNombre"
            class="mb-6 inline-block rounded-full bg-acento px-4 py-2 text-[11px] font-semibold tracking-[0.18em] text-tinta uppercase"
          >{{ carrito.mesaNombre }}</p>

          <h1 class="font-display text-[clamp(64px,12vw,132px)] leading-[0.92] font-light tracking-tight">
            {{ config["hero-titulo"] || config["nombre-restaurante"] || "" }}
          </h1>

          <p class="mx-auto mt-6 max-w-md text-lg leading-relaxed text-white/90">
            {{ config["hero-subtitulo"] }}
          </p>

          <a
            href="#menu"
            class="mt-10 inline-flex items-center gap-2.5 rounded-full bg-lienzo px-8 py-4 text-sm font-medium tracking-[0.10em] text-marca uppercase transition-transform hover:-translate-y-0.5"
          >
            {{ config["hero-texto-boton"] || "Ver el menú" }}
            <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="rotate-90">
              <path d="M12 5v14M12 19l-6-6M12 19l6-6" stroke="currentColor" stroke-width="2.2"
                    stroke-linecap="round" stroke-linejoin="round" fill="none" />
            </svg>
          </a>
        </div>

        <!-- Señal de que hay más contenido abajo -->
        <div
          class="absolute bottom-[calc(5.5rem+env(safe-area-inset-bottom))] left-1/2 z-10 -translate-x-1/2 text-white/80 transition-opacity duration-500"
          :class="flechaOculta ? 'opacity-0' : 'opacity-100'"
          aria-hidden="true"
        >
          <svg viewBox="0 0 24 24" width="26" height="26" class="flecha-scroll">
            <path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="1.6"
                  stroke-linecap="round" stroke-linejoin="round" fill="none" />
          </svg>
        </div>
      </section>
    </div>

    <!-- ===== Menú ===== -->
    <main id="menu" class="scroll-mt-[72px]">
      <p v-if="cargando" class="py-16 text-center opacity-60">Cargando menú…</p>
      <p v-else-if="error" class="py-16 text-center text-alerta">{{ error }}</p>

      <template v-else>
        <!-- Filtros pegajosos -->
        <div class="sticky top-[72px] z-30 border-b border-marca/15 bg-lienzo">
          <div
            ref="barraFiltros"
            class="mx-auto flex max-w-[1185px] gap-2 overflow-x-auto px-6 py-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          >
            <!-- Primer chip, con el acento del tema: señala que hay promos
                 aunque la sección todavía no esté en pantalla. -->
            <button
              v-if="promociones.length"
              @click="irACategoria('promociones')"
              class="shrink-0 cursor-pointer rounded-full border px-5 py-3 text-[13px] font-semibold tracking-[0.08em] uppercase transition-colors"
              :class="categoriaActiva === 'promociones'
                ? 'border-marca bg-marca text-lienzo'
                : 'border-acento bg-acento text-tinta hover:border-marca'"
            >★ {{ tituloPromociones }}</button>
            <button
              v-for="cat in categorias"
              :key="cat.id"
              @click="irACategoria(cat.id)"
              class="shrink-0 cursor-pointer rounded-full border px-5 py-3 text-[13px] font-medium tracking-[0.08em] uppercase transition-colors"
              :class="categoriaActiva === String(cat.id)
                ? 'border-marca bg-marca text-lienzo'
                : 'border-marca/15 text-marca hover:border-marca'"
            >{{ cat.nombre }}</button>
          </div>
        </div>

        <section class="relative mx-auto max-w-[1185px] overflow-x-clip px-6 pt-14 pb-32">
          <div ref="rejilla" class="grid grid-cols-1 gap-x-6 gap-y-0 md:grid-cols-2 md:gap-y-10 lg:grid-cols-3">
            <!-- ===== Promociones (SPEC-023, revisado 2026-09-16) =====
                 Mismo fondo, mismo título y misma tarjeta que un plato: el autor
                 descartó la franja de color. Las distingue la insignia "Promo" y
                 un halo de acento que respira despacio alrededor de la foto. -->
            <template v-if="promociones.length">
              <h2
                id="cat-promociones" data-categoria="promociones"
                class="col-span-full scroll-mt-[162px] border-t border-marca/15 pt-7 font-display text-[clamp(38px,5vw,58px)] leading-none font-light text-marca first:border-t-0 first:pt-0 md:mt-12"
              >{{ tituloPromociones }}</h2>

              <article
                v-for="p in promociones" :key="p.id"
                :id="`plato-${p.id}`"
                class="grid scroll-mt-[162px] grid-cols-[1fr_112px] gap-4 border-b border-marca/15 py-5 md:flex md:flex-col md:border-b-0 md:py-0"
                :class="{ 'opacity-70': !p.disponible }"
              >
                <figure
                  class="relative order-2 aspect-square w-28 rounded-[14px] bg-lienzo-alt md:order-none md:mb-6 md:w-full md:rounded-foto"
                  :class="{ 'promo-halo': p.disponible }"
                >
                  <!-- SPEC-026 (D13): la foto abre la hoja con el dedo o el ratón; para el
                       lector y el teclado, los controles son el nombre y «Ver qué incluye». -->
                  <button
                    type="button" tabindex="-1" aria-hidden="true"
                    @click="abrirPlato(p)"
                    class="block h-full w-full cursor-pointer overflow-hidden rounded-[inherit]"
                  >
                    <img
                      v-if="p.foto" :src="p.foto" :alt="p.nombre" loading="lazy"
                      class="h-full w-full object-cover"
                      :class="{ 'grayscale-[0.75] opacity-75': !p.disponible }"
                    />
                    <span v-else class="grid h-full w-full place-items-center bg-marca-suave font-display text-5xl font-light text-marca">
                      {{ p.nombre.charAt(0) }}
                    </span>
                  </button>

                  <span
                    class="pointer-events-none absolute top-1.5 left-1.5 rounded-full bg-acento px-2 py-1 text-[9px] font-bold tracking-[0.12em] text-tinta uppercase md:top-3.5 md:left-3.5 md:px-3 md:py-1.5 md:text-[10px]"
                  >★ {{ config["texto-insignia-promo"] || "Promo" }}</span>

                  <div v-if="!p.disponible" class="pointer-events-none absolute inset-0 grid place-items-center rounded-[inherit] bg-lienzo/75">
                    <span class="rounded-full bg-marca px-3 py-1.5 text-[9px] font-semibold tracking-[0.14em] text-lienzo uppercase md:px-5 md:py-2.5 md:text-[11px]">
                      {{ config["texto-plato-agotado"] || "Agotado hoy" }}
                    </span>
                  </div>

                  <button
                    v-if="p.disponible"
                    type="button"
                    @click="carrito.agregar(p)"
                    :aria-label="`${p.nombre}: ${textoAgregar}`"
                    class="absolute right-1.5 bottom-1.5 grid size-11 cursor-pointer place-items-center rounded-full text-[15px] font-bold transition-transform active:scale-95 md:right-2.5 md:bottom-2.5 md:hover:scale-110"
                    :class="carrito.cantidadDe(p.id) ? 'bg-marca text-lienzo' : 'bg-acento text-tinta'"
                  >{{ carrito.cantidadDe(p.id) || "+" }}</button>
                </figure>

                <div class="order-1 min-w-0 md:order-none">
                  <div class="flex items-start justify-between gap-3.5">
                    <!-- El nombre abre la hoja (decisión 5). Sigue siendo el encabezado de la
                         tarjeta; el botón mide 44 px por relleno y margen negativo. -->
                    <h3 class="min-w-0 text-base leading-tight font-medium tracking-[0.03em] uppercase md:text-[22px]">
                      <button
                        type="button" aria-haspopup="dialog"
                        @click="abrirPlato(p)"
                        class="-mx-1 -my-3 block min-w-11 cursor-pointer px-1 py-3 text-left uppercase transition-colors hover:text-marca"
                      >{{ p.nombre }}</button>
                    </h3>
                    <span class="shrink-0 pt-0.5 text-[15px] font-medium whitespace-nowrap text-marca md:text-lg">
                      {{ moneda.format(p.precio) }}
                    </span>
                  </div>

                  <!-- Lo que incluye va en lugar de la descripción: es lo que decide la compra -->
                  <p class="mt-1.5 text-[13.5px] leading-snug opacity-80 md:mt-2.5 md:text-base">
                    {{ resumenComponentes(p) }}
                  </p>
                  <p v-if="p.disponible && textoVigencia(p, prefijoVigencia)" class="mt-1.5 text-xs font-semibold text-marca/75 md:mt-2">
                    {{ textoVigencia(p, prefijoVigencia) }}
                  </p>

                  <button
                    type="button" aria-haspopup="dialog"
                    @click="abrirPlato(p)"
                    class="-ml-1 mt-1 inline-flex min-h-11 cursor-pointer items-center px-1 text-[12px] font-semibold tracking-[0.08em] text-marca uppercase underline decoration-acento decoration-2 underline-offset-4"
                  >{{ config["texto-ver-promo"] || "Ver qué incluye" }}</button>
                </div>
              </article>
            </template>

            <template v-for="cat in categorias" :key="cat.id">
              <h2
                :id="`cat-${cat.id}`"
                :data-categoria="String(cat.id)"
                class="col-span-full scroll-mt-[162px] border-t border-marca/15 pt-7 font-display text-[clamp(38px,5vw,58px)] leading-none font-light text-marca first:border-t-0 first:pt-0 md:mt-12"
              >{{ cat.nombre }}</h2>

              <article
                v-for="p in platosPorCategoria.get(cat.id)"
                :key="p.id"
                :id="`plato-${p.id}`"
                class="grid scroll-mt-[162px] grid-cols-[1fr_112px] gap-4 border-b border-marca/15 py-5 md:flex md:flex-col md:border-b-0 md:py-0"
                :class="{ 'opacity-70': !p.disponible }"
              >
                <!-- Foto: cuadrada, radio 20px, sin sombra (Sistema de Diseño) -->
                <figure
                  class="relative order-2 aspect-square w-28 overflow-hidden rounded-[14px] bg-lienzo-alt md:order-none md:mb-6 md:w-full md:rounded-foto"
                >
                  <!-- SPEC-026 (D13): la foto abre la hoja con el dedo o el ratón; para el
                       lector y el teclado, el control es el nombre, así que va fuera del
                       orden de tabulación. -->
                  <button
                    type="button" tabindex="-1" aria-hidden="true"
                    @click="abrirPlato(p)"
                    class="block h-full w-full cursor-pointer"
                  >
                    <img
                      v-if="p.foto" :src="p.foto" :alt="p.nombre" loading="lazy"
                      class="h-full w-full object-cover transition-transform duration-700 md:group-hover:scale-105"
                      :class="{ 'grayscale-[0.75] opacity-75': !p.disponible }"
                    />
                    <span v-else class="grid h-full w-full place-items-center bg-marca-suave font-display text-5xl font-light text-marca">
                      {{ p.nombre.charAt(0) }}
                    </span>
                  </button>

                  <div v-if="p.etiquetas?.length" class="pointer-events-none absolute top-1.5 left-1.5 flex gap-1.5 md:top-3.5 md:left-3.5">
                    <span
                      v-for="et in p.etiquetas" :key="et"
                       class="rounded-full bg-lienzo px-2 py-1 text-[9px] font-semibold tracking-[0.10em] text-marca uppercase md:px-3 md:py-1.5 md:text-[10px]"
                    >{{ et }}</span>
                  </div>

                  <div v-if="!p.disponible" class="pointer-events-none absolute inset-0 grid place-items-center bg-lienzo/75">
                    <span class="rounded-full bg-marca px-3 py-1.5 text-[9px] font-semibold tracking-[0.14em] text-lienzo uppercase md:px-5 md:py-2.5 md:text-[11px]">
                       {{ config["texto-plato-agotado"] || "Agotado hoy" }}
                    </span>
                  </div>

                  <button
                    v-if="p.disponible"
                    type="button"
                    @click="carrito.agregar(p)"
                    :aria-label="`${p.nombre}: ${textoAgregar}`"
                    class="absolute right-1.5 bottom-1.5 grid size-11 cursor-pointer place-items-center rounded-full text-[15px] font-bold transition-transform active:scale-95 md:right-2.5 md:bottom-2.5 md:hover:scale-110"
                    :class="carrito.cantidadDe(p.id)
                      ? 'bg-marca text-lienzo'
                      : 'bg-lienzo text-marca md:hover:bg-acento'"
                  >{{ carrito.cantidadDe(p.id) || "+" }}</button>
                </figure>

                <div class="order-1 min-w-0 md:order-none">
                  <div class="flex items-start justify-between gap-3.5">
                    <!-- El nombre abre la hoja (decisión 5) y es el control accesible (D13).
                         Sigue siendo el encabezado de la tarjeta; el botón mide 44 px por
                         relleno y margen negativo (SPEC-022, regla 4). -->
                    <h3 class="min-w-0 text-base leading-tight font-medium tracking-[0.03em] uppercase md:text-[22px]">
                      <button
                        type="button" aria-haspopup="dialog"
                        @click="abrirPlato(p)"
                        class="-mx-1 -my-3 block min-w-11 cursor-pointer px-1 py-3 text-left uppercase transition-colors hover:text-marca"
                      >{{ p.nombre }}</button>
                    </h3>
                    <span class="shrink-0 pt-0.5 text-[15px] font-medium whitespace-nowrap text-marca md:text-lg">
                      {{ moneda.format(p.precio) }}
                    </span>
                  </div>

                  <!-- La descripción es la lista de ingredientes, no una frase publicitaria -->
                  <p class="mt-1.5 text-[13.5px] leading-snug opacity-80 md:mt-2.5 md:text-base">
                    {{ p.descripcion }}
                  </p>

                  <p v-if="p.alergenos" class="mt-2 text-xs text-marca/70 md:mt-3">
                    {{ p.alergenos }}
                  </p>

                  <div v-if="p.estadisticas?.length" class="mt-3 flex gap-4 border-t border-marca/15 pt-3 md:mt-4.5 md:gap-6.5 md:pt-4">
                    <div v-for="(dato, i) in p.estadisticas" :key="i" class="flex flex-col gap-1">
                      <b class="text-[15px] font-medium text-marca md:text-[17px]">{{ dato[0] }}</b>
                      <span class="text-[10px] font-medium tracking-[0.13em] text-marca/60 uppercase md:text-[11px]">
                        {{ dato[1] }}
                      </span>
                    </div>
                  </div>
                </div>
              </article>
            </template>
          </div>
        </section>
      </template>
    </main>

    <!-- ===== Encuéntranos ===== -->
    <!-- El relleno de abajo suma el alto de la barra de mesa/domicilio
         (SPEC-027 §3), que es fija: sin él tapaba el pie del sitio. -->
    <section id="encuentranos" class="scroll-mt-[72px] bg-marca px-6 pt-20 pb-[calc(2.75rem+4.5rem+env(safe-area-inset-bottom))] text-lienzo md:pt-28">
      <div class="mx-auto max-w-[1185px]">
       <p class="mb-5 inline-block rounded-full bg-acento px-4 py-2 text-[11px] font-semibold tracking-[0.18em] text-tinta uppercase">
           {{ config["etiqueta-visitanos"] || "Visítanos" }}
       </p>
        <h2 class="mb-12 font-display text-[clamp(32px,7vw,90px)] leading-[0.95] font-light">
          {{ config["etiqueta-encuentranos"] || "Encuéntranos" }}
        </h2>

        <div class="mb-14 grid grid-cols-2 gap-2.5 md:grid-cols-4 md:gap-4">
          <figure
            v-for="(img, i) in [
              { url: config['galeria-imagen-salon'], pie: config['galeria-pie-1'] || 'El salón', ancho: true },
              { url: config['galeria-imagen-barra'], pie: config['galeria-pie-2'] || 'La barra' },
              { url: config['galeria-imagen-terraza'], pie: config['galeria-pie-3'] || 'La terraza' },
            ]"
            :key="i"
            v-show="img.url"
            class="relative aspect-square overflow-hidden rounded-foto"
            :class="img.ancho ? 'col-span-2 md:aspect-[2/1]' : ''"
          >
            <img :src="img.url" :alt="img.pie" class="h-full w-full object-cover" loading="lazy" />
            <figcaption class="absolute bottom-3.5 left-3.5 rounded-full bg-lienzo px-3 py-1.5 text-[11px] font-semibold tracking-[0.12em] text-tinta uppercase">
              {{ img.pie }}
            </figcaption>
          </figure>
        </div>

        <div class="grid grid-cols-1 gap-8 border-t border-lienzo/20 pt-12 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <h3 class="mb-4 text-xs font-semibold tracking-[0.16em] uppercase opacity-60">
              {{ config["etiqueta-direccion"] || "Dirección" }}
            </h3>
            <p class="text-lg leading-snug">
              {{ config["direccion-linea1"] }}<br />{{ config["direccion-linea2"] }}
            </p>
          </div>

          <div>
            <h3 class="mb-4 text-xs font-semibold tracking-[0.16em] uppercase opacity-60">
              {{ config["etiqueta-horario"] || "Horario" }}
            </h3>
            <ul class="text-base">
              <li
                v-for="(h, i) in [
                  ['Lun – Jue', config['horario-lun-jue']],
                  ['Vie – Sáb', config['horario-vie-sab']],
                  ['Domingo', config['horario-domingo']],
                ]"
                :key="i"
                class="flex justify-between gap-4 border-b border-lienzo/15 py-2.5 first:pt-0"
              >
                <span class="opacity-60">{{ h[0] }}</span><span>{{ h[1] }}</span>
              </li>
            </ul>
          </div>

          <div>
            <h3 class="mb-4 text-xs font-semibold tracking-[0.16em] uppercase opacity-60">
              {{ config["etiqueta-contacto"] || "Contacto" }}
            </h3>
            <!-- Cada dato se pinta solo si existe: un restaurante sin correo
                 no debe mostrar un renglón en blanco -->
            <p class="text-lg leading-snug">
              <a v-if="config['telefono']" :href="`tel:${config['telefono'].replace(/\s/g, '')}`" class="hover:underline">
                {{ config["telefono"] }}</a>
              <br v-if="config['telefono'] && config['correo']" />
              <a v-if="config['correo']" :href="`mailto:${config['correo']}`" class="hover:underline">
                {{ config["correo"] }}</a>
            </p>
          </div>

          <div>
            <h3 class="mb-4 text-xs font-semibold tracking-[0.16em] uppercase opacity-60">
              {{ config["etiqueta-como-llegar"] || "Cómo llegar" }}
            </h3>
            <MapaUbicacion
              :latitud="config['mapa-latitud']"
              :longitud="config['mapa-longitud']"
              :etiqueta="config['nombre-restaurante']"
            />
          </div>
        </div>

        <footer class="mt-16 border-t border-lienzo/15 pt-7">
          <p class="text-xs tracking-wide opacity-50">
            {{ config["texto-pie-sitio"] || config["nombre-restaurante"] }}
          </p>
        </footer>
      </div>
    </section>

    <!-- ===== Carrito flotante =====
         Va por encima de la barra de mesa/domicilio, que ocupa el borde de
         abajo (≈4,5 rem más el área segura del iPhone). -->
    <Transition
      enter-from-class="translate-y-6 opacity-0" leave-to-class="translate-y-6 opacity-0"
      enter-active-class="transition duration-300" leave-active-class="transition duration-300"
    >
      <button
        v-if="carrito.totalUnidades > 0 && fueraDelHero"
        @click="carritoAbierto = true"
        class="fixed bottom-[calc(5.25rem+env(safe-area-inset-bottom))] left-1/2 z-40 flex -translate-x-1/2 cursor-pointer items-center gap-2.5 rounded-full bg-marca px-6 py-4 text-[13px] font-medium tracking-[0.10em] text-lienzo uppercase shadow-[0_8px_24px_rgba(0,0,0,.18)]"
      >
        Ver pedido
        <span class="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-acento px-1.5 text-xs font-bold text-tinta">
          {{ carrito.totalUnidades }}
        </span>
      </button>
    </Transition>

    <!-- Aviso breve de la hoja (SPEC-026, H7). La región está siempre en la página para que
         el lector de pantalla anuncie el texto cuando aparece. -->
    <div
      role="status"
      class="pointer-events-none fixed inset-x-0 bottom-[calc(9.5rem+env(safe-area-inset-bottom))] z-40 flex justify-center px-6"
    >
      <Transition
        enter-from-class="translate-y-3 opacity-0" leave-to-class="translate-y-3 opacity-0"
        enter-active-class="transition duration-300" leave-active-class="transition duration-300"
      >
        <p
          v-if="avisoHoja"
          class="max-w-md rounded-2xl bg-marca px-5 py-3 text-center text-sm leading-snug text-lienzo shadow-lg"
        >{{ avisoHoja }}</p>
      </Transition>
    </div>

    <!-- La hoja de detalle de un plato o una promo (SPEC-026, etapa 5). Las clases de la
         transición «hoja» viven en HojaDetalle.vue. -->
    <Transition name="hoja" @after-leave="alSalirLaHoja">
      <PlatoDetalle
        v-if="platoAbierto"
        :key="platoAbierto.id"
        :plato="platoAbierto"
        :config="config"
        :cantidad="carrito.cantidadDe(platoAbierto.id)"
        :vista-inicial="String(route.query.vista ?? '')"
        @agregar="agregarDesdeHoja"
        @cerrar="cerrarHoja"
        @refrescar="refrescarDesdeLaHoja"
      />
    </Transition>

    <!-- Dónde está el cliente y cómo llamar al mesero (SPEC-027 §3 y §4).
         Siempre visible: en mesa ofrece llamar; en domicilio solo lo dice. -->
    <BarraMesa />

    <CarritoPanel
      v-if="carritoAbierto"
      :observaciones-rapidas="observacionesRapidas"
      :config="config"
      @cerrar="carritoAbierto = false"
    />
  </div>
</template>

<style scoped>
/* Halo de las promociones (SPEC-023, revisado 2026-09-16). Un anillo con el
   color de acento del tema que respira despacio: se nota sin gritar, y no
   parpadea ni cambia de tamaño. El anillo quieto va en la clase y la
   animación solo lo suaviza; con `prefers-reduced-motion` la regla global de
   style.css corta la animación y queda el anillo quieto, así la promo se
   sigue distinguiendo por el color. */
.promo-halo {
  box-shadow:
    0 0 0 2px var(--color-acento),
    0 0 14px 1px color-mix(in srgb, var(--color-acento) 45%, transparent);
  animation: respiro-promo 3.2s ease-in-out infinite alternate;
}
@keyframes respiro-promo {
  from {
    box-shadow:
      0 0 0 2px var(--color-acento),
      0 0 6px 0 color-mix(in srgb, var(--color-acento) 25%, transparent);
  }
  to {
    box-shadow:
      0 0 0 3px var(--color-acento),
      0 0 22px 4px color-mix(in srgb, var(--color-acento) 55%, transparent);
  }
}
</style>

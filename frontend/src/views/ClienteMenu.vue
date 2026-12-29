<script setup>
/**
 * Página del cliente — port del diseño de Fase 0 (`/prototipo`) a Vue con
 * Tailwind, consumiendo la API real.
 *
 * Estructura y reglas: [[Modelo de Pagina del Cliente]] y [[Sistema de Diseno]].
 * Hero a pantalla completa con parallax de recorrido largo, filtros pegajosos
 * con scroll-spy, menú en rejilla (lista en móvil), y "Encuéntranos" al final.
 *
 * El comensal suele estar con mala señal: la carta se vuelve a pedir sola si no
 * carga, y el pedido a medio armar sobrevive a una recarga (`stores/carrito`).
 */

import { h, ref, onMounted, onUnmounted, computed, nextTick, useTemplateRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { obtenerConfiguracionPublica } from "../api/configuracion";
import { listarCategorias, listarPlatos, listarObservacionesRapidas } from "../api/menu";
import { miVisita } from "../api/pedidos";
import { useCarritoStore } from "../stores/carrito";
import { detalleDelEnvio, useCarritoMesaStore } from "../stores/carritoMesa";
import { useMesaVivaStore } from "../stores/mesaViva";
import { aplicarTemaCliente, formatearMoneda } from "../lib/tema";
import { useHeroParallax } from "../lib/useHeroParallax";
import { prepararEntradaLateral } from "../lib/useEntradaLateral";
import CarritoPanel from "../components/CarritoPanel.vue";
import BarraMesa from "../components/BarraMesa.vue";
import DecoracionesFondo from "../components/DecoracionesFondo.vue";
import MapaUbicacion from "../components/MapaUbicacion.vue";
import PlatoDetalle from "../components/PlatoDetalle.vue";
import SinPase from "../components/SinPase.vue";
import { esPromocion, resumenComponentes, textoVigencia } from "../lib/promociones";
import { atrasEsLaPagina, consultaSinHoja } from "../lib/enlacePlato";
import { useHojaEnDireccion } from "../lib/hojaEnDireccion";
import { conLimite } from "../lib/conLimite";
import { coloresLegibles } from "../lib/contraste";

const route = useRoute();
const router = useRouter();
const carrito = useCarritoStore();
const deLaMesa = useCarritoMesaStore();
const vivo = useMesaVivaStore();

const config = ref({});
const categorias = ref([]);
const platos = ref([]);
const observacionesRapidas = ref([]);
const cargando = ref(true);
const error = ref(false);
const lento = ref(false); // la carta se demora: se dice, para que no parezca rota
const colores = ref({});
const { abierta: carritoAbierto, abrir: abrirCarrito, cerrar: cerrarCarrito } = useHojaEnDireccion("pedido");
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
  // Se conserva el MISMO objeto de cada plato y se le actualiza todo: el carrito
  // y la hoja abierta lo comparten, así que un precio nuevo, un agotado o el
  // modelo 3D recién publicado (SPEC-026, D24, A14) les llega también a ellos.
  const deAntes = new Map(platos.value.map((plato) => [plato.id, plato]));
  const lista = nuevos.map((nuevo) => {
    const plato = deAntes.get(nuevo.id);
    deAntes.delete(nuevo.id);
    return plato ? Object.assign(plato, nuevo) : nuevo;
  });
  // Lo que ya no viene: se borró, o la promo dejó de valer (SPEC-023). Se marca
  // no disponible porque puede estar en el carrito: ahí sale como agotado, en
  // vez de dejar que el pedido falle al generar el QR.
  for (const plato of deAntes.values()) plato.disponible = false;
  platos.value = lista;
}

const ESPERA_CARTA_MS = 30000;
let refrescando = null;

/** De a una: con la red a medias se apilaban, y la más vieja llegaba de última. */
function refrescarDisponibilidad() {
  refrescando ??= conLimite(listarPlatos(), ESPERA_CARTA_MS)
    .then(aplicarDisponibilidad)
    // El menú que ya está visible sigue siendo usable si una consulta falla.
    .catch(() => {})
    .finally(() => { refrescando = null; });
  return refrescando;
}

/** «Reintentar» del visor 3D (SPEC-026, A10): vuelve a pedir el menú y avisa al terminar. */
async function refrescarDesdeLaHoja(listo) {
  await refrescarDisponibilidad();
  listo?.();
}

/** El teléfono estuvo guardado: puede haber cambiado la carta, o el mesero ya
 *  confirmó el código, o el envío se quedó a medias al apagarse la pantalla. */
function alVolverAlMenu() {
  if (document.visibilityState !== "visible") return;
  refrescarDisponibilidad();
  carrito.revisarCodigos();
  retomarEnvio();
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

function etiquetaAgregar(p) {
  const n = carrito.cantidadDe(p.id);
  const yaVan = n ? `, ${n} ${config.value["texto-en-el-pedido"] || "en el pedido"}` : "";
  return `${p.nombre}: ${textoAgregar.value}${yaVan}`;
}

/** Lo que muestra el botón redondo: un «+» dibujado (el de la tipografía del
 *  restaurante baila según la fuente) o cuántos van. */
const MasOCantidad = ({ n }) => n
  ? String(n)
  : h("svg", { viewBox: "0 0 24 24", width: 20, height: 20, "aria-hidden": "true" },
      h("path", { d: "M12 5v14M5 12h14", stroke: "currentColor", "stroke-width": 2.4, "stroke-linecap": "round" }));
MasOCantidad.props = ["n"];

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
const atrasCierraLaHoja = () => atrasEsLaPagina(router, route);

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
  if (cerrandoHoja) return; // el segundo toque, con la hoja ya saliendo
  agregar(p);
  cerrarHoja();
}

/* --- Lo que va en el pedido: lo mío, o lo de toda la mesa (SPEC-029) ------------- */

const unidadesPedido = computed(() => (deLaMesa.compartido ? deLaMesa.unidades : carrito.totalUnidades));
const nombrePedido = computed(() => (deLaMesa.compartido ? "Pedido de la mesa" : "Ver pedido"));
const totalPedido = computed(() => (deLaMesa.compartido ? deLaMesa.total : carrito.totalPrecio));

// Sin pase para esa mesa: la hoja que lo explica. Se puede cerrar para mirar la
// carta, y vuelve al tratar de agregar algo.
const avisoSinPase = ref(false);
watch(() => vivo.sinPase, (motivo) => {
  avisoSinPase.value = !!motivo;
  if (motivo) cerrarCarrito();
}, { immediate: true });

let explicado = false; // una vez por ronda: en cada «+» cansaría

function agregar(p) {
  if (vivo.sinPase) {
    avisoSinPase.value = true;
    return;
  }
  carrito.agregar(p);
  if (deLaMesa.compartido && !explicado) {
    explicado = true;
    avisar("Agregado al pedido de la mesa. Todavía no se ha enviado a cocina.");
  }
}

async function irADomicilio() {
  avisoSinPase.value = false;
  vivo.sinPase = null;
  await router.replace({ name: "cliente-menu" });
  await nextTick();
  document.getElementById("menu")?.scrollIntoView({ behavior: sinMovimiento() ? "instant" : "smooth" });
  avisar("Escoja sus platos y se los llevamos. Al final le pedimos la dirección.");
}

function avisar(texto, ms = 6000) {
  clearTimeout(temporizadorAviso);
  avisoHoja.value = texto;
  temporizadorAviso = setTimeout(() => { avisoHoja.value = ""; }, ms);
}

/**
 * El mesero acaba de habilitar la mesa (SPEC-028 §C). Con el carrito abierto
 * lo dice el carrito; si ya venía habilitada al entrar, lo dice la barra.
 */
watch(() => ({ ...vivo.directo }), (ahora, antes) => {
  if (!antes.sabido || carritoAbierto.value) return;
  if (ahora.habilitado && !antes.habilitado) {
    avisar("¡Listo! Su mesa ya puede pedir. Cada quien agrega lo suyo y al final una sola persona envía el pedido de todos.");
  }
});

// Cerró el carrito mientras se enviaba: el resultado no puede quedarse sin decir.
watch(() => carrito.ultimoPedido, (pedido) => {
  explicado = false;
  if (pedido && !carritoAbierto.value) avisar("El pedido de la mesa ya está en cocina.");
});

// Los avisos flotan sobre la página, y una hoja abierta los taparía: esperan a
// que se cierre. Con el carrito abierto, los da el carrito.
const hojaEncima = computed(() => !!platoAbierto.value || !!route.query.ver || avisoSinPase.value);

let quitadosDichos = 0;

// Otra persona envió el de todos.
watch([() => deLaMesa.avisoEnvio, hojaEncima], ([aviso, tapado]) => {
  if (!aviso || tapado) return;
  explicado = false;
  const detalle = detalleDelEnvio(aviso);
  avisar(`${aviso.quien} ya envió el pedido de todos. ${detalle.join(" ") || "Usted no tiene que enviar nada."}`, detalle.length ? 20000 : 10000);
  quitadosDichos = deLaMesa.meQuitaron.length; // ya va en este mismo aviso
  deLaMesa.avisoEnvio = null;
});

// Le quitaron algo: que no se entere al llegar la comida.
watch([() => deLaMesa.meQuitaron.length, hojaEncima], ([cuantos, tapado]) => {
  if (carritoAbierto.value || cuantos < quitadosDichos) quitadosDichos = cuantos;
  if (tapado || cuantos <= quitadosDichos) return;
  quitadosDichos = cuantos;
  const ultimo = deLaMesa.meQuitaron.at(-1);
  avisar(`${deLaMesa.nombreDe(ultimo.por)} quitó ${ultimo.nombre} de su pedido. En «${nombrePedido.value}» puede devolverlo.`, 10000);
});

// Confirmaron el código con la hoja cerrada (la abierta lo dice ella misma).
watch(() => carrito.codigosLeidos, () => {
  if (carritoAbierto.value) return;
  avisar(carrito.totalUnidades
    ? "Su mesero ya recibió lo que le mostró. En «Ver pedido» queda lo que agregó después."
    : "Su mesero ya recibió su pedido.");
});

watch(() => carrito.falloEnvio, (fallo) => {
  if (!fallo) return;
  if (fallo.motivo === "no_habilitada") vivo.darPorCerrada();
  if (fallo.motivo === "agotado") refrescarDisponibilidad();
  if (carritoAbierto.value) return;
  avisar(fallo.motivo === "red"
    ? `Se fue la conexión y no sabemos si el pedido llegó. Abra «${nombrePedido.value}» y reinténtelo: no se repite.`
    : `El pedido no salió. Abra «${nombrePedido.value}» para revisarlo.`);
});

/**
 * Un envío que se quedó sin respuesta: con la misma clave no se duplica. Solo con
 * la página a la vista: un teléfono en el bolsillo, ya en la calle, no pide solo.
 */
function retomarEnvio() {
  if (!document.hidden && carrito.puedeReintentarSolo()) carrito.enviarACocina();
}

/** La página queda en la tarjeta del plato; sin animación con prefers-reduced-motion. */
function mostrarTarjeta(id) {
  document.getElementById(`plato-${id}`)?.scrollIntoView({ behavior: sinMovimiento() ? "instant" : "smooth" });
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

// Una categoría sin platos (recién creada, o todos en pausa) sería un título
// sobre un hueco y una ficha que no lleva a nada.
const categoriasConPlatos = computed(() =>
  categorias.value.filter((c) => platosPorCategoria.value.get(c.id).length));

// Papel tapiz del tema (SPEC-007): si el restaurante no lo configura,
// el menú simplemente queda liso.
const patronDeco = computed(() => config.value["deco-patron"] || "");

const fondoHero = computed(() => {
  const url = config.value["hero-imagen-fondo"];
  return url ? { backgroundImage: `url(${url})` } : {};
});

const sinMovimiento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function irACategoria(clave) {
  document.getElementById(`cat-${clave}`)?.scrollIntoView({ behavior: sinMovimiento() ? "instant" : "smooth" });
}

// La ficha de la sección que se está leyendo se trae a la vista: en el teléfono
// solo caben dos, y la marcada quedaba escondida a la derecha. Se corre la
// barra a mano: `scrollIntoView` frenaría el desplazamiento de la página.
watch(categoriaActiva, async (clave) => {
  await nextTick();
  const barra = barraFiltros.value;
  const ficha = barra?.querySelector(`[data-ficha="${clave}"]`);
  if (!ficha) return;
  barra.scrollTo({
    left: ficha.offsetLeft - barra.offsetLeft - (barra.clientWidth - ficha.offsetWidth) / 2,
    behavior: sinMovimiento() ? "instant" : "smooth",
  });
});

/** Scroll-spy: resalta solo el chip de la categoría que se está viendo. */
function activarScrollSpy() {
  const titulos = document.querySelectorAll("[data-categoria]");
  vigilante = new IntersectionObserver(
    (entradas) => {
      entradas.forEach((en) => {
        if (en.isIntersecting) categoriaActiva.value = en.target.dataset.categoria;
      });
    },
    { rootMargin: "-25% 0px -70% 0px", threshold: 0 }
  );
  titulos.forEach((t) => vigilante.observe(t));
}

let vigilante = null; // el scroll-spy
let desmontada = false;
let dejarDeGuardar = null; // la copia del pedido en la pestaña
let relojLento = null;
let relojReintento = null;
let intentos = 0;

/**
 * En qué mesa está (SPEC-029). Lo dice el servidor según el pase que dejó el QR:
 * la dirección `/mesa` no prueba nada por sí sola. Si no hay pase que sirva se ve
 * la carta y sale la hoja que manda a escanear.
 *
 * Si no se pudo preguntar por la red, no se adivina: la carta se vuelve a cargar.
 */
async function ubicarMesa() {
  if (route.name !== "cliente-mesa") {
    deLaMesa.olvidar();
    carrito.olvidarMesa();
    vivo.sinPase = null;
    return;
  }
  try {
    const mesa = await miVisita();
    carrito.fijarMesa(mesa.codigo, mesa.nombre, mesa.zona);
    vivo.sinPase = null;
  } catch (e) {
    if (e.response?.status !== 403) throw e;
    vivo.terminar(route.query.aviso || "visita");
  }
}

async function cargar() {
  clearTimeout(relojReintento);
  clearTimeout(relojLento);
  cargando.value = true;
  error.value = false;
  lento.value = false;
  relojLento = setTimeout(() => { lento.value = true; }, 6000);
  try {
    const [cfg, cats, pls, obs] = await conLimite(Promise.all([
      obtenerConfiguracionPublica(),
      listarCategorias(),
      listarPlatos(),
      // Son una comodidad: sin ellas se puede pedir igual.
      listarObservacionesRapidas().catch(() => []),
      ubicarMesa(),
    ]), ESPERA_CARTA_MS);
    if (desmontada) return;

    // El tema se aplica ANTES de pintar el menú: evita el salto de paleta
    // por defecto que advertía ADR-006.
    aplicarTemaCliente(cfg);
    colores.value = coloresLegibles();
    pintarNavegador(colores.value["--color-marca"]);

    config.value = cfg;
    categorias.value = cats;
    platos.value = pls;
    observacionesRapidas.value = obs;
    if (pls.some(esPromocion)) categoriaActiva.value = "promociones";
    else categoriaActiva.value = String(categoriasConPlatos.value[0]?.id ?? "");

    // Con los platos de ESTA carta: precio y disponibilidad son los de ahora.
    const faltan = carrito.retomar(platos.value);
    dejarDeGuardar?.();
    dejarDeGuardar = carrito.$subscribe(() => {
      carrito.guardar();
      deLaMesa.programar();
    });
    deLaMesa.conCarta((id) => platos.value.find((p) => p.id === id));
    if (faltan.length) avisar(`Ya no ${faltan.length > 1 ? "están" : "está"} en la carta: ${faltan.join(", ")}.`);

    // Mientras `cargando`, los cambios de dirección no abren ni cierran nada.
    // Recargar con el carrito abierto lo deja abierto, salvo que ya no haya nada.
    if (carritoAbierto.value && !unidadesPedido.value && !carrito.envio) {
      await router.replace({ query: consultaSinHoja(route.query) });
    }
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
    temporizadorDisponibilidad = setInterval(() => { if (!document.hidden) refrescarDisponibilidad(); }, 60000);
    document.addEventListener("visibilitychange", alVolverAlMenu);

    // Quien recargó con un pedido a medias ya vio la portada: vuelve a la carta.
    if (carrito.items.length && !hojaPorEnlace && window.scrollY < window.innerHeight) {
      document.getElementById("menu")?.scrollIntoView({ behavior: "instant" });
    }

    // Recargó mientras se enviaba a cocina: se retoma a la vista, para que sepa
    // en qué quedó antes de tocar nada.
    if (carrito.envio) {
      abrirCarrito();
      retomarEnvio();
    }
    carrito.revisarCodigos();
  } catch (e) {
    if (desmontada) return;
    console.error(e);
    error.value = true;
    cargando.value = false;
    // Se vuelve a intentar solo, cada vez con más calma.
    intentos += 1;
    relojReintento = setTimeout(cargar, Math.min(5000 * intentos, 30000));
  } finally {
    clearTimeout(relojLento);
  }
}

/** Volvió la señal: lo que quedó pendiente sale sin esperar al reloj. */
function alVolverLaRed() {
  if (error.value) cargar();
  else if (!cargando.value) {
    refrescarDisponibilidad();
    retomarEnvio();
  }
}

/** Atrás devolvió esta página congelada, y el pedido siguió en otra. */
function alDescongelar(evento) {
  if (evento.persisted && !cargando.value && !carrito.estaAlDia()) location.reload();
}

/** La barra del navegador, del color de la marca. Las pantallas internas tienen el suyo. */
const colorNavegador = document.querySelector('meta[name="theme-color"]');
const colorDeAntes = colorNavegador?.content;
const pintarNavegador = (color) => { if (colorNavegador) colorNavegador.content = color; };

onMounted(() => {
  window.addEventListener("online", alVolverLaRed);
  window.addEventListener("pageshow", alDescongelar);
  cargar();
});

onUnmounted(() => {
  desmontada = true;
  deLaMesa.sinCarta();
  pintarNavegador(colorDeAntes);
  window.removeEventListener("pageshow", alDescongelar);
  clearInterval(temporizadorDisponibilidad);
  clearTimeout(temporizadorAviso);
  clearTimeout(relojLento);
  clearTimeout(relojReintento);
  vigilante?.disconnect();
  dejarDeGuardar?.();
  window.removeEventListener("online", alVolverLaRed);
  document.removeEventListener("visibilitychange", alVolverAlMenu);
});
</script>

<template>
  <!-- `isolate` acota el papel tapiz (-z-10) a esta caja: sin él se iría
       detrás del fondo del documento y no se vería. -->
  <div class="pagina-cliente relative isolate min-h-screen overflow-x-clip bg-lienzo font-sans text-tinta" :style="colores">
    <!-- Papel tapiz sobre TODO el fondo beige de la página. El hero y la
         sección "Encuéntranos" tienen fondo propio opaco, así que lo tapan
         en sus tramos — el tapiz solo asoma donde el fondo es beige. -->
    <DecoracionesFondo :patron="patronDeco" />

    <!-- ===== Barra superior ===== -->
    <header
      class="fixed inset-x-0 top-0 z-50 flex h-14 items-center md:h-[72px] border-b transition-colors duration-500"
      :class="fueraDelHero
        || error
        ? 'border-tinta/12 bg-lienzo'
        : 'border-transparent bg-transparent'"
    >
      <div class="mx-auto flex w-full max-w-[1360px] items-center justify-between gap-4 px-5 md:px-6">
        <span
          translate="no"
          class="min-w-0 truncate font-display text-2xl transition-colors duration-500"
          :class="fueraDelHero || error ? 'text-marca' : 'text-white'"
        >{{ config["nombre-restaurante"] || "…" }}</span>

        <a
          v-if="!error"
          href="#encuentranos"
          class="inline-flex min-h-11 shrink-0 items-center rounded-full bg-acento px-5 text-[0.9375rem] font-semibold text-(--sobre-acento) transition-transform active:scale-[0.97]"
        >{{ config["etiqueta-encuentranos"] || "Encuéntranos" }}</a>
      </div>
    </header>

    <!-- ===== Hero: contenedor alto que da el recorrido del parallax ===== -->
    <!-- Sin movimiento el hero no se queda fijo: el recorrido largo sería una
         pantalla vacía. -->
    <div v-show="!error" ref="contenedor" class="relative h-[200vh] bg-neutral-900 motion-reduce:h-[100lvh]">
      <section class="hero-fijo flex items-center justify-center overflow-hidden pb-16">
        <div
          ref="fondo"
          class="absolute inset-x-0 -top-[8%] h-[118%] bg-cover bg-center"
          :style="fondoHero"
        ></div>
        <div class="absolute inset-0 bg-gradient-to-b from-black/55 via-black/25 to-black/75"></div>

        <div ref="contenido" class="relative z-10 min-w-0 max-w-3xl px-6 text-center text-white">
          <p
            v-if="carrito.mesaNombre"
            class="mb-6 inline-block rounded-full bg-acento [@media(max-height:480px)]:mb-3 px-4 py-1.5 text-[1rem] font-semibold text-(--sobre-acento)"
          >{{ carrito.mesaNombre }}</p>

          <h1 class="font-display text-[clamp(28px,min(15vw,19vh),132px)] break-words leading-[0.92] font-light tracking-tight">
            {{ config["hero-titulo"] || config["nombre-restaurante"] || "" }}
          </h1>

          <p class="mx-auto mt-6 max-w-md text-lg [@media(max-height:480px)]:mt-3 leading-relaxed text-white/90">
            {{ config["hero-subtitulo"] }}
          </p>

          <a
            href="#menu"
            class="mt-10 inline-flex [@media(max-height:480px)]:mt-4 [@media(max-height:480px)]:py-3 items-center gap-2.5 rounded-full bg-lienzo px-8 py-4 text-[1.0625rem] font-semibold text-marca transition-transform active:scale-[0.97]"
          >
            {{ config["hero-texto-boton"] || "Ver el menú" }}
            <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true">
              <path d="M12 5v14M12 19l-6-6M12 19l6-6" stroke="currentColor" stroke-width="2.2"
                    stroke-linecap="round" stroke-linejoin="round" fill="none" />
            </svg>
          </a>
        </div>

        <!-- Señal de que hay más contenido abajo -->
        <div
          class="absolute bottom-[calc(var(--alto-barra,4rem)+1.5rem)] left-1/2 z-10 -translate-x-1/2 text-white/80 transition-opacity duration-500"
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
    <main id="menu" class="scroll-mt-14 md:scroll-mt-[72px]">
      <!-- Cargando: la forma de lo que viene, para que la espera se entienda. -->
      <div v-if="cargando" class="mx-auto max-w-[1360px] px-5 pt-8 pb-32 md:px-6" role="status">
        <p class="mb-6 text-[1rem] text-(--texto-2)">
          {{ lento ? "La señal está lenta. Seguimos trayendo la carta…" : "Cargando la carta…" }}
        </p>
        <div aria-hidden="true" class="grid gap-x-6 md:grid-cols-3 md:gap-y-10 xl:grid-cols-4">
          <div v-for="n in 6" :key="n" class="grid animate-pulse grid-cols-[1fr_112px] gap-4 border-b border-tinta/12 py-5 md:flex md:flex-col-reverse md:border-b-0 md:py-0">
            <div class="grid content-start gap-2.5">
              <div class="h-5 w-3/4 rounded-full bg-tinta/12"></div>
              <div class="h-4 rounded-full bg-tinta/8"></div>
              <div class="h-4 w-1/2 rounded-full bg-tinta/8"></div>
            </div>
            <div class="aspect-square rounded-[14px] bg-tinta/8 md:aspect-[4/3] md:rounded-foto"></div>
          </div>
        </div>
      </div>

      <!-- Sin carta: se dice en la primera pantalla, no debajo de una foto que
           tampoco cargó. -->
      <div v-else-if="error" class="grid min-h-[100svh] place-content-center px-6 pb-20 text-center" role="alert">
        <h1 class="font-display text-[2rem] leading-tight font-light text-balance text-marca">No pudimos traer la carta</h1>
        <p class="mx-auto mt-3 max-w-80 text-[1rem] leading-relaxed text-(--texto-2)">
          Revise su conexión. Lo intentamos de nuevo cada pocos segundos.
        </p>
        <button
          type="button" @click="cargar"
          class="mx-auto mt-7 min-h-13 cursor-pointer rounded-full bg-marca px-8 text-[1rem] font-semibold text-lienzo transition-transform active:scale-[0.97]"
        >Intentar ahora</button>
      </div>

      <template v-else>
        <!-- Filtros pegajosos -->
        <div class="sticky top-14 z-30 border-b border-tinta/12 md:top-[72px] bg-lienzo">
          <div
            ref="barraFiltros"
            class="mx-auto flex max-w-[1360px] gap-2 overflow-x-auto px-5 py-2 md:px-6 md:py-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          >
            <!-- Primer chip, con el acento del tema: señala que hay promos
                 aunque la sección todavía no esté en pantalla. -->
            <button
              v-if="promociones.length"
              type="button" data-ficha="promociones"
              :aria-current="categoriaActiva === 'promociones' ? 'true' : undefined"
              @click="irACategoria('promociones')"
              class="shrink-0 cursor-pointer rounded-full border px-4 text-[0.9375rem] font-semibold transition-colors"
              :class="categoriaActiva === 'promociones'
                ? 'border-marca bg-marca text-lienzo'
                : 'border-acento bg-acento text-(--sobre-acento) hover:border-marca'"
            >★ {{ tituloPromociones }}</button>
            <button
              v-for="cat in categoriasConPlatos"
              :key="cat.id"
              type="button" :data-ficha="cat.id"
              :aria-current="categoriaActiva === String(cat.id) ? 'true' : undefined"
              @click="irACategoria(cat.id)"
              class="shrink-0 cursor-pointer rounded-full border px-4 text-[0.9375rem] font-semibold transition-colors"
              :class="categoriaActiva === String(cat.id)
                ? 'border-marca bg-marca text-lienzo'
                : 'border-tinta/25 text-marca hover:border-marca'"
            >{{ cat.nombre }}</button>
          </div>
        </div>

        <section class="relative mx-auto max-w-[1360px] overflow-x-clip px-5 pt-8 pb-32 md:px-6 md:pt-10">
          <div ref="rejilla" class="grid grid-cols-1 gap-x-6 gap-y-0 md:grid-cols-3 md:gap-y-10 xl:grid-cols-4">
            <!-- ===== Promociones (SPEC-023, revisado 2026-09-16) =====
                 Mismo fondo, mismo título y misma tarjeta que un plato: el autor
                 descartó la franja de color. Las distingue la insignia "Promo" y
                 un halo de acento que respira despacio alrededor de la foto. Si hay
                 una sola, en pantallas anchas va acostada: de pie dejaba el resto
                 de la fila vacío. -->
            <template v-if="promociones.length">
              <h2
                id="cat-promociones" data-categoria="promociones"
                class="col-span-full scroll-mt-[136px] md:scroll-mt-[164px] border-tinta/12 pt-9 font-display text-[clamp(min(34px,12vw),4.4vw,52px)] wrap-anywhere leading-none font-light text-balance text-marca first:pt-0 md:border-t md:pt-10 md:first:border-t-0 md:first:pt-0"
              >{{ tituloPromociones }}</h2>

              <article
                v-for="p in promociones" :key="p.id"
                :id="`plato-${p.id}`"
                class="grid scroll-mt-[136px] md:scroll-mt-[164px] grid-cols-1 gap-4 min-[18rem]:grid-cols-[1fr_112px] border-b border-tinta/12 py-5 md:flex md:flex-col md:border-b-0 md:py-0"
                :class="{ agotado: !p.disponible, 'md:gap-0': promociones.length > 1, 'md:col-span-2 md:flex-row md:items-center md:gap-6': promociones.length === 1 }"
              >
                <figure
                  class="relative order-2 aspect-square w-[112px] rounded-[14px] bg-lienzo-alt md:order-none md:aspect-[4/3] md:rounded-foto"
                  :class="{ 'promo-halo': p.disponible,
                    'md:mb-4 md:w-full': promociones.length > 1,
                    'md:w-[calc(50%-0.75rem)] md:shrink-0': promociones.length === 1 }"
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
                    <span v-else class="grid h-full w-full place-items-center bg-marca-suave font-display text-5xl font-light text-(--inicial)">
                      {{ p.nombre.charAt(0) }}
                    </span>
                  </button>

                  <span
                    class="pointer-events-none absolute top-1.5 left-1.5 rounded-full bg-acento px-2.5 py-0.5 text-[0.8125rem] font-bold text-(--sobre-acento) md:top-3 md:left-3 md:px-3 md:py-1"
                  >★ {{ config["texto-insignia-promo"] || "Promo" }}</span>

                  <div v-if="!p.disponible" class="pointer-events-none absolute inset-0 grid place-items-center rounded-[inherit] bg-lienzo/75">
                    <span class="rounded-full bg-marca px-3 py-1.5 text-center text-[0.8125rem] leading-tight font-semibold text-lienzo md:px-4 md:py-2 md:text-[0.9375rem]">
                      {{ config["texto-plato-agotado"] || "Agotado hoy" }}
                    </span>
                  </div>

                  <button
                    v-if="p.disponible"
                    type="button"
                    @click="agregar(p)"
                    :aria-label="etiquetaAgregar(p)"
                    class="absolute right-1.5 bottom-1.5 grid size-11 cursor-pointer place-items-center rounded-full text-[1.0625rem] font-bold shadow-[0_2px_8px_rgba(0,0,0,.22)] transition-transform active:scale-90 md:right-2.5 md:bottom-2.5"
                    :class="carrito.cantidadDe(p.id) ? 'bg-marca text-lienzo' : 'bg-acento text-(--sobre-acento)'"
                  ><MasOCantidad :n="carrito.cantidadDe(p.id)" /></button>
                </figure>

                <div class="order-1 min-w-0 md:order-none md:flex-1">
                  <div class="flex flex-wrap items-start justify-between gap-x-3.5 gap-y-1">
                    <!-- El nombre abre la hoja (decisión 5). Sigue siendo el encabezado de la
                         tarjeta; el botón mide 44 px por relleno y margen negativo. -->
                    <h3 class="min-w-0 flex-1 basis-20 text-[1.0625rem] leading-tight font-semibold md:text-[1.125rem]">
                      <button
                        type="button" aria-haspopup="dialog"
                        @click="abrirPlato(p)"
                        class="-mx-1 -my-3 block min-w-11 cursor-pointer px-1 py-3 text-left wrap-anywhere transition-colors hover:text-marca"
                      >{{ p.nombre }}</button>
                    </h3>
                    <span class="shrink-0 text-[1rem] leading-[1.35] font-semibold whitespace-nowrap text-marca">
                      {{ moneda.format(p.precio) }}
                    </span>
                  </div>

                  <!-- Lo que incluye va en lugar de la descripción: es lo que decide la compra -->
                  <p class="mt-1.5 text-[0.9375rem] leading-snug text-(--texto-2)">
                    {{ resumenComponentes(p) }}
                  </p>
                  <p v-if="p.disponible && textoVigencia(p, prefijoVigencia)" class="mt-1.5 text-[0.875rem] font-semibold text-marca">
                    {{ textoVigencia(p, prefijoVigencia) }}
                  </p>

                  <button
                    type="button" aria-haspopup="dialog"
                    @click="abrirPlato(p)"
                    class="-ml-1 mt-1 inline-flex min-h-11 cursor-pointer items-center px-1 text-[0.9375rem] font-semibold text-marca underline decoration-acento decoration-2 underline-offset-4"
                  >{{ config["texto-ver-promo"] || "Ver qué incluye" }}</button>
                </div>
              </article>
            </template>

            <p v-if="!promociones.length && !categoriasConPlatos.length" class="col-span-full py-12 text-center text-[1.0625rem] leading-relaxed text-(--texto-2)">
              Todavía no hay platos en la carta. Pregunte a alguien del equipo qué hay para hoy.
            </p>

            <template v-for="cat in categoriasConPlatos" :key="cat.id">
              <h2
                :id="`cat-${cat.id}`"
                :data-categoria="String(cat.id)"
                class="col-span-full scroll-mt-[136px] md:scroll-mt-[164px] border-tinta/12 pt-9 font-display text-[clamp(min(34px,12vw),4.4vw,52px)] wrap-anywhere leading-none font-light text-balance text-marca first:pt-0 md:border-t md:pt-10 md:first:border-t-0 md:first:pt-0"
              >{{ cat.nombre }}</h2>

              <article
                v-for="p in platosPorCategoria.get(cat.id)"
                :key="p.id"
                :id="`plato-${p.id}`"
                class="grid scroll-mt-[136px] md:scroll-mt-[164px] grid-cols-1 gap-4 min-[18rem]:grid-cols-[1fr_112px] border-b border-tinta/12 py-5 md:flex md:flex-col md:gap-0 md:border-b-0 md:py-0"
                :class="{ agotado: !p.disponible }"
              >
                <!-- Foto: cuadrada, radio 20px, sin sombra (Sistema de Diseño) -->
                <figure
                  class="relative order-2 aspect-square w-[112px] overflow-hidden rounded-[14px] bg-lienzo-alt md:order-none md:mb-4 md:aspect-[4/3] md:w-full md:rounded-foto"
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
                    <span v-else class="grid h-full w-full place-items-center bg-marca-suave font-display text-5xl font-light text-(--inicial)">
                      {{ p.nombre.charAt(0) }}
                    </span>
                  </button>

                  <div v-if="p.etiquetas?.length" class="pointer-events-none absolute inset-x-1.5 top-1.5 flex flex-wrap gap-1 md:inset-x-3 md:top-3 md:gap-1.5">
                    <span
                      v-for="et in p.etiquetas" :key="et"
                       class="rounded-full inline-block max-w-full truncate first-letter:uppercase bg-lienzo px-2.5 py-0.5 text-[0.8125rem] font-semibold text-marca md:px-3 md:py-1"
                    >{{ et }}</span>
                  </div>

                  <div v-if="!p.disponible" class="pointer-events-none absolute inset-0 grid place-items-center bg-lienzo/75">
                    <span class="rounded-full bg-marca px-3 py-1.5 text-center text-[0.8125rem] leading-tight font-semibold text-lienzo md:px-4 md:py-2 md:text-[0.9375rem]">
                       {{ config["texto-plato-agotado"] || "Agotado hoy" }}
                    </span>
                  </div>

                  <button
                    v-if="p.disponible"
                    type="button"
                    @click="agregar(p)"
                    :aria-label="etiquetaAgregar(p)"
                    class="absolute right-1.5 bottom-1.5 grid size-11 cursor-pointer place-items-center rounded-full text-[1.0625rem] font-bold shadow-[0_2px_8px_rgba(0,0,0,.22)] transition-transform active:scale-90 md:right-2.5 md:bottom-2.5"
                    :class="carrito.cantidadDe(p.id)
                      ? 'bg-marca text-lienzo'
                      : 'bg-lienzo text-marca md:hover:bg-acento'"
                  ><MasOCantidad :n="carrito.cantidadDe(p.id)" /></button>
                </figure>

                <div class="order-1 min-w-0 md:order-none">
                  <div class="flex flex-wrap items-start justify-between gap-x-3.5 gap-y-1">
                    <!-- El nombre abre la hoja (decisión 5) y es el control accesible (D13).
                         Sigue siendo el encabezado de la tarjeta; el botón mide 44 px por
                         relleno y margen negativo (SPEC-022, regla 4). -->
                    <h3 class="min-w-0 flex-1 basis-20 text-[1.0625rem] leading-tight font-semibold md:text-[1.125rem]">
                      <button
                        type="button" aria-haspopup="dialog"
                        @click="abrirPlato(p)"
                        class="-mx-1 -my-3 block min-w-11 cursor-pointer px-1 py-3 text-left wrap-anywhere transition-colors hover:text-marca"
                      >{{ p.nombre }}</button>
                    </h3>
                    <span class="shrink-0 text-[1rem] leading-[1.35] font-semibold whitespace-nowrap text-marca">
                      {{ moneda.format(p.precio) }}
                    </span>
                  </div>

                  <!-- La descripción es la lista de ingredientes, no una frase publicitaria -->
                  <p class="mt-1.5 text-[0.9375rem] leading-snug text-(--texto-2)">
                    {{ p.descripcion }}
                  </p>

                  <p v-if="p.alergenos" class="mt-1.5 text-[0.875rem] leading-snug text-(--texto-2)">
                    {{ p.alergenos }}
                  </p>

                  <div v-if="p.estadisticas?.length" class="mt-2.5 flex flex-wrap gap-x-4 gap-y-1">
                    <div v-for="(dato, i) in p.estadisticas" :key="i" class="flex items-baseline gap-1">
                      <b class="text-[0.875rem] font-semibold text-tinta">{{ dato[0] }}</b>
                      <span class="text-[0.875rem] text-(--texto-2)">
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
    <section v-show="!error" id="encuentranos" class="scroll-mt-14 bg-marca px-5 pt-20 pb-[calc(var(--alto-barra,4rem)+3.25rem)] text-lienzo md:scroll-mt-[72px] md:px-6 md:pt-24">
      <div class="mx-auto max-w-[1360px]">
        <p class="mb-5 inline-block rounded-full bg-acento px-4 py-1.5 text-[0.9375rem] font-semibold text-(--sobre-acento)">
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
            <figcaption class="absolute bottom-3.5 left-3.5 rounded-full bg-lienzo px-3 py-1 text-[0.875rem] font-semibold text-tinta">
              {{ img.pie }}
            </figcaption>
          </figure>
        </div>

        <div class="grid grid-cols-1 gap-8 border-t border-lienzo/20 pt-12 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <h3 class="mb-3 text-[0.9375rem] font-semibold">
              {{ config["etiqueta-direccion"] || "Dirección" }}
            </h3>
            <p class="text-lg leading-snug">
              {{ config["direccion-linea1"] }}<br />{{ config["direccion-linea2"] }}
            </p>
          </div>

          <div>
            <h3 class="mb-3 text-[0.9375rem] font-semibold">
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
                <span>{{ h[0] }}</span><span>{{ h[1] }}</span>
              </li>
            </ul>
          </div>

          <div>
            <h3 class="mb-3 text-[0.9375rem] font-semibold">
              {{ config["etiqueta-contacto"] || "Contacto" }}
            </h3>
            <!-- Cada dato se pinta solo si existe: un restaurante sin correo
                 no debe mostrar un renglón en blanco -->
            <p class="text-lg leading-snug">
              <a v-if="config['telefono']" :href="`tel:${config['telefono'].replace(/\s/g, '')}`" class="inline-flex min-h-11 items-center break-all underline underline-offset-4">
                {{ config["telefono"] }}</a>
              <br v-if="config['telefono'] && config['correo']" />
              <a v-if="config['correo']" :href="`mailto:${config['correo']}`" class="inline-flex min-h-11 items-center break-all underline underline-offset-4">
                {{ config["correo"] }}</a>
            </p>
          </div>

          <div>
            <h3 class="mb-3 text-[0.9375rem] font-semibold">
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
          <p class="text-[0.875rem]">
            {{ config["texto-pie-sitio"] || config["nombre-restaurante"] }}
          </p>
        </footer>
      </div>
    </section>

    <!-- ===== Carrito flotante =====
         Va por encima de la barra de mesa/domicilio, que ella misma dice cuánto
         mide: con la letra grande del teléfono crece, y le quedaba encima. -->
    <Transition
      enter-from-class="translate-y-6 opacity-0" leave-to-class="translate-y-6 opacity-0"
      enter-active-class="transition duration-300" leave-active-class="transition duration-300"
    >
      <button
        v-if="(unidadesPedido > 0 || carrito.envio || deLaMesa.meQuitaron.length) && !cargando && !error"
        type="button" aria-haspopup="dialog"
        @click="abrirCarrito"
        class="fixed inset-x-0 bottom-[calc(var(--alto-barra,4rem)+0.75rem)] z-40 mx-auto flex min-h-13 w-fit max-w-[calc(100%-1.5rem)] cursor-pointer flex-wrap items-center justify-center gap-x-2.5 gap-y-1 rounded-[1.75rem] py-1.5 bg-marca px-5 text-[1rem] font-semibold whitespace-nowrap text-lienzo shadow-[0_0_0_2px_var(--color-lienzo),0_8px_24px_rgba(0,0,0,.28)] active:scale-[0.97]"
      >
        {{ nombrePedido }}
        <span v-if="unidadesPedido" class="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-acento px-1.5 text-[0.875rem] font-bold text-(--sobre-acento)">
          {{ unidadesPedido }}
        </span>
        <span v-if="unidadesPedido" class="tabular-nums">{{ moneda.format(totalPedido) }}</span>
      </button>
    </Transition>

    <!-- Aviso breve de la hoja (SPEC-026, H7). La región está siempre en la página para que
         el lector de pantalla anuncie el texto cuando aparece. -->
    <div
      role="status"
      class="pointer-events-none fixed inset-x-0 bottom-[calc(var(--alto-barra,4rem)+5.5rem)] z-40 flex justify-center px-6"
    >
      <Transition
        enter-from-class="translate-y-3 opacity-0" leave-to-class="translate-y-3 opacity-0"
        enter-active-class="transition duration-300" leave-active-class="transition duration-300"
      >
        <p
          v-if="avisoHoja"
          class="max-w-md rounded-2xl bg-tinta px-5 py-3 text-center text-[0.9375rem] leading-snug text-lienzo shadow-lg"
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
         Siempre visible: en mesa ofrece llamar; en domicilio solo lo dice.
         Mientras no se sabe en qué mesa está no aparece: a quien acababa de leer
         el QR, sin señal, le decía «Domicilio». -->
    <BarraMesa v-if="carrito.mesaCodigo || (!cargando && !error)" @sin-pase="avisoSinPase = true" />

    <Transition name="panel">
      <SinPase v-if="avisoSinPase && !cargando && !error" @cerrar="avisoSinPase = false" @domicilio="irADomicilio" />
    </Transition>

    <!-- Las clases de la transición «panel» viven en HojaInferior.vue. -->
    <Transition name="panel">
      <CarritoPanel
        v-if="carritoAbierto && !cargando && !error"
        :observaciones-rapidas="observacionesRapidas"
        :config="config"
        @cerrar="cerrarCarrito"
        @refrescar="refrescarDisponibilidad"
      />
    </Transition>
  </div>
</template>

<style scoped>
/* Agotado: la foto se apaga, pero el texto se sigue leyendo. Atenuar toda la
   tarjeta dejaba el nombre y el precio por debajo del contraste mínimo. */
.agotado figure {
  opacity: 0.85;
}

/* Halo de las promociones (SPEC-023, revisado 2026-09-16). Un anillo con el
   color de acento del tema que respira despacio: se nota sin gritar, y no
   parpadea ni cambia de tamaño. El anillo va quieto en la clase y lo que
   respira es otro, encima, que solo cambia de opacidad: animar la sombra
   obligaba al teléfono a repintarla sin parar. Con `prefers-reduced-motion`
   la regla global de style.css corta la animación y queda el anillo. */
.promo-halo {
  box-shadow:
    0 0 0 2px var(--color-acento),
    0 0 6px 0 color-mix(in srgb, var(--color-acento) 25%, transparent);
}
.promo-halo::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  box-shadow:
    0 0 0 3px var(--color-acento),
    0 0 22px 4px color-mix(in srgb, var(--color-acento) 55%, transparent);
  animation: respiro-promo 3.2s ease-in-out infinite alternate;
}
@keyframes respiro-promo {
  from { opacity: 0; }
}
</style>

<style>
/* El foco del teclado, visible sobre el lienzo y sobre la marca: un aro de cada
   color. Va sin `scoped` para alcanzar también las hojas. Los campos tienen el
   suyo. */
.pagina-cliente :is(a, button, summary):focus-visible {
  outline: 3px solid var(--color-marca);
  outline-offset: 2px;
  box-shadow: 0 0 0 7px var(--color-lienzo);
}
/* Dos toques rápidos en «+» suman dos: que el navegador no los tome por zoom. */
.pagina-cliente :is(a, button, summary) {
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;
}
</style>

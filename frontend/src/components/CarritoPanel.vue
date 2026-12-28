<script setup>
/**
 * Vista previa del pedido antes de generar el QR (SPEC-002/003), en una hoja
 * que sube desde abajo.
 *
 * De cada plato se ve lo que se revisa antes de pedir: qué es, cómo lo quiere,
 * cuántos y cuánto vale. Las etiquetas y la nota se abren con «Indicaciones»,
 * de a un plato: abiertas todas, cada uno llenaba la pantalla del teléfono y el
 * pedido no se alcanzaba a leer.
 *
 * Con el pedido directo encendido (SPEC-028 §C) la mesa no genera QR: el pie
 * dice «Llame al mesero para que le habilite el pedido» hasta que la habiliten
 * y desde ahí es «Enviar a cocina». Con el modo apagado, o en domicilio, sale
 * el código como siempre.
 *
 * Habilitada, el pedido es de toda la mesa (SPEC-029): lo de cada comensal
 * aparte, el total de todos y un solo «Enviar».
 */
import { ref, computed, nextTick, onMounted, onUnmounted, useTemplateRef, watch } from "vue";
import { MAX_OBSERVACION, useCarritoStore } from "../stores/carrito";
import { useCarritoMesaStore } from "../stores/carritoMesa";
import { useMesaVivaStore } from "../stores/mesaViva";
import { firmarPedido } from "../api/pedidos";
import { conLimite } from "../lib/conLimite";
import { formatearMoneda, nombreRestaurante } from "../lib/tema";
import HojaInferior from "./HojaInferior.vue";
import QRCode from "qrcode";

const props = defineProps({
  observacionesRapidas: { type: Array, default: () => [] },
  // La configuración pública del restaurante: nombre y número de WhatsApp
  // vienen de la base (SPEC-007), nunca escritos a mano.
  config: { type: Object, default: () => ({}) },
});
// `refrescar`: el servidor dijo que algo se agotó; la carta tiene que saberlo.
const emit = defineEmits(["cerrar", "refrescar"]);

const carrito = useCarritoStore();
const moneda = { format: formatearMoneda };

/**
 * Datos de entrega del domicilio (SPEC-002, revisado 2026-08-26).
 *
 * Antes un pedido "a distancia" se anclaba en una mesa virtual llamada
 * "Domicilio", porque `Pedido.mesa` era obligatorio. Ya no: el domicilio
 * va SIN mesa, y por eso no puede ensuciar el salón (SPEC-012).
 *
 * Los datos se guardan en el navegador del propio cliente para que la
 * próxima vez el formulario venga lleno. No se envían a ningún lado salvo
 * dentro del mensaje de WhatsApp que él mismo manda.
 *
 * La DIRECCIÓN no viaja en el QR a propósito: va en el mensaje, que es
 * donde la persona del restaurante la va a leer de todos modos, y así no
 * gasta capacidad del código.
 */
const CLAVE_CACHE_ENTREGA = "datos-entrega";

function leerDatosEntrega() {
  try {
    const crudo = localStorage.getItem(CLAVE_CACHE_ENTREGA);
    if (!crudo) return { nombre: "", telefono: "", direccion: "" };
    const { nombre = "", telefono = "", direccion = "" } = JSON.parse(crudo);
    return { nombre, telefono, direccion };
  } catch {
    // Ventana privada, almacenamiento bloqueado o JSON corrupto: el
    // formulario arranca vacío. Nunca debe tumbar el carrito.
    return { nombre: "", telefono: "", direccion: "" };
  }
}

function guardarDatosEntrega(datos) {
  try {
    localStorage.setItem(CLAVE_CACHE_ENTREGA, JSON.stringify(datos));
  } catch {
    // Si no se puede guardar solo se pierde la comodidad de autocompletar.
  }
}

const generando = ref(false);
const error = ref(null);
const qrDataUrl = ref(null);
const qrArchivo = ref(null); // el mismo File que se ofrece a compartir
const modo = ref(null); // "lugar" | "distancia" — cuál botón se pulsó
// El domicilio pasa primero por el formulario; "en el lugar" no.
const pidiendoDatos = ref(false);
const entrega = ref(leerDatosEntrega());
// Con cada letra y no solo al enviar: si el teléfono recarga la página a mitad
// del formulario, no hay que volver a escribir la dirección.
watch(entrega, guardarDatosEntrega, { deep: true });
const errorEntrega = ref({}); // { nombre, telefono, direccion }: qué falta en cada uno
const compartiendo = ref(false);
const avisoCompartir = ref(null);
const deLaMesa = useCarritoMesaStore();
const compartido = computed(() => deLaMesa.compartido);
const totalUnidades = computed(() => (compartido.value ? deLaMesa.unidades : carrito.totalUnidades));
const totalPrecio = computed(() => (compartido.value ? deLaMesa.total : carrito.totalPrecio));
const nombresAgotados = computed(() =>
  [...new Set([...carrito.nombresAgotados, ...deLaMesa.agotadosDeOtros.map((r) => r.nombre)])]);
const tieneAgotados = computed(() => nombresAgotados.value.length > 0);
// Si el navegador puede de verdad compartir un archivo. Antes se mostraba
// el botón sin comprobarlo, y en un contexto no seguro (http:// que no sea
// localhost — el caso real de probar por el hotspot del teléfono) el Web
// Share API existe pero SIEMPRE rechaza compartir archivos: el botón
// prometía algo que nunca podía cumplir. Se comprueba con el archivo real,
// apenas se genera, no con una prueba aparte que podría responder distinto.
const compartirDisponible = ref(false);

/**
 * "A distancia" no genera el QR de una: primero pide los datos de entrega.
 * "Estoy en el lugar" sigue siendo un solo toque, como antes.
 */
function elegirModo(modoElegido) {
  modo.value = modoElegido;
  if (modoElegido === "distancia") {
    pidiendoDatos.value = true;
    return;
  }
  generarQr(modoElegido);
}

async function confirmarDatosEntrega() {
  const nombre = entrega.value.nombre.trim();
  const telefono = entrega.value.telefono.trim();
  const direccion = entrega.value.direccion.trim();
  // El largo se revisa por lo bajo: exigir 10 dígitos rechazaría fijos y
  // extranjeros, y dejar a alguien sin poder pedir por una validación nuestra
  // es peor que guardar un número raro (SPEC-019).
  const digitos = telefono.replace(/\D/g, "").length;
  const faltas = {};
  if (!nombre) faltas.nombre = "Escriba a nombre de quién va el pedido.";
  if (!telefono) faltas.telefono = "Escriba un teléfono para poder llamarle.";
  else if (digitos < 7) faltas.telefono = "Ese teléfono se ve muy corto. Revíselo, por favor.";
  if (!direccion) faltas.direccion = "Escriba la dirección a donde lo llevamos.";
  errorEntrega.value = faltas;

  const [primera] = Object.keys(faltas);
  if (primera) {
    await nextTick();
    document.getElementById(`entrega-${primera}`)?.focus();
    return;
  }
  entrega.value = { nombre, telefono, direccion };
  await generarQr("distancia");
  // Si falló, los datos siguen a la vista con el error debajo.
  if (qrDataUrl.value) pidiendoDatos.value = false;
}

const ESPERA_FIRMA_MS = 20000;

/** La imagen del código. Un pedido enorme no cabe con la corrección de siempre. */
async function dibujarQr(texto) {
  // El margen blanco va en la imagen: sin él, sobre un fondo oscuro o reenviado
  // por WhatsApp, a la cámara le cuesta leerlo.
  try {
    return await QRCode.toDataURL(texto, { errorCorrectionLevel: "M", scale: 8 });
  } catch {
    return QRCode.toDataURL(texto, { errorCorrectionLevel: "L", scale: 8 }).catch(() => {
      throw new Error("muy largo");
    });
  }
}

async function generarQr(modoElegido) {
  if (generando.value) return;
  error.value = null;
  avisoLeido.value = "";
  carrito.falloEnvio = null;
  generando.value = true;
  modo.value = modoElegido;
  try {
    const esDomicilio = modoElegido === "distancia";
    // Un domicilio va sin mesa. El nombre sí viaja: el campo ya existía en
    // el QR, así que no cuesta nada y le da al mesero a quién pertenece.
    // Teléfono y dirección viajan DENTRO del QR firmado desde SPEC-019: así
    // el mesero no tiene que teclear nada al confirmar, y el cliente los
    // escribe una sola vez en su vida (su navegador los recuerda).
    const datos = [
      esDomicilio ? "" : carrito.mesaCodigo,
      esDomicilio ? entrega.value.nombre : carrito.nombreCliente,
      carrito.aItemsParaFirmar(),
      esDomicilio,
      esDomicilio ? entrega.value.telefono : "",
      esDomicilio ? entrega.value.direccion : "",
      carrito.comentario.trim(),
    ];
    // Cerrar y volver a abrir, o recargar, muestra el MISMO código: con otro,
    // un pedido que el mesero ya leyó podría entrar dos veces.
    const huella = JSON.stringify(datos);
    let texto = carrito.qrVigente(huella);
    if (!texto) {
      // Mostró otro código antes de cambiar algo y el mesero ya lo confirmó: lo
      // de ese sale del carrito (`codigosLeidos`) y aquí no va repetido.
      if (carrito.codigos.length && await carrito.revisarCodigos(4000)) return;
      texto = await conLimite(firmarPedido(...datos), ESPERA_FIRMA_MS);
      carrito.recordarQr(huella, texto);
    }
    textoQr = texto;
    qrDataUrl.value = await dibujarQr(texto);

    const blob = await (await fetch(qrDataUrl.value)).blob();
    qrArchivo.value = new File([blob], "pedido.png", { type: "image/png" });
    try {
      compartirDisponible.value = !!navigator.canShare?.({ files: [qrArchivo.value] });
    } catch {
      compartirDisponible.value = false;
    }
    await nextTick();
    tituloPaso.value?.focus({ preventScroll: true });
  } catch (e) {
    error.value = e.message === "muy largo"
      ? "Es demasiado para un solo código. Quite algunas indicaciones, o genere un código con una parte y después otro con el resto."
      : e.response?.data?.detalle
      || "No pudimos generar el código. Revise su conexión e inténtelo de nuevo. Su pedido sigue aquí.";
    if (e.response) emit("refrescar"); // quizás un plato se acaba de agotar
  } finally {
    generando.value = false;
  }
}

/** Del código de vuelta a la lista, para agregar o cambiar algo. */
function cambiarPedido() {
  qrDataUrl.value = null;
  modo.value = null;
  avisoCompartir.value = null;
}

// El mesero leyó el código, o el cliente ya lo mandó por WhatsApp y lo dice con
// el botón. Se vacía al cerrar y no antes, por si fue un toque sin querer. Sin
// esto, la segunda ronda volvía a pedir la primera.
const entregado = ref(false);
// Lo confirmó el servidor y no el cliente: no hay código al que volver.
const confirmadoPorMesero = ref(false);
const avisoLeido = ref("");

/* Mientras el código está a la vista se pregunta si ya lo confirmaron: casi nadie
   se acuerda de tocar «Ya lo escanearon», y el pedido quedaba listo para repetirse. */
let relojCodigo = null;
let textoQr = ""; // lo que dice el código a la vista
const CADA_CODIGO_MS = 5000;

async function vigilarCodigo() {
  clearTimeout(relojCodigo);
  if (!qrDataUrl.value || entregado.value) return;
  if (!document.hidden) {
    const leidosAntes = carrito.codigosLeidos;
    await carrito.revisarCodigos();
    if (carrito.codigosLeidos !== leidosAntes) return; // lo leyeron: lo dice el aviso de abajo
    // Sigue a la vista pero el carrito ya lo olvidó: venció.
    if (qrDataUrl.value && !entregado.value && !carrito.codigos.some((c) => c.texto === textoQr)) {
      cambiarPedido();
      error.value = "Ese código venció. Genere uno nuevo: su pedido sigue aquí.";
      return;
    }
  }
  if (qrDataUrl.value && !entregado.value) relojCodigo = setTimeout(vigilarCodigo, CADA_CODIGO_MS);
}
watch([qrDataUrl, entregado], vigilarCodigo);

watch(() => carrito.codigosLeidos, async () => {
  if (enCocina.value) return;
  clearTimeout(relojCodigo);
  confirmando.value = false;
  pidiendoDatos.value = false;
  if (carrito.items.length) {
    // Había agregado algo después de mostrarlo: queda solo eso.
    cambiarPedido();
    avisoLeido.value = "Su mesero ya recibió lo que le mostró antes. Aquí queda lo que falta por pedir.";
    return;
  }
  modo.value ??= carrito.mesaCodigo ? "lugar" : "distancia";
  confirmadoPorMesero.value = true;
  await marcarEntregado();
});

async function marcarEntregado() {
  entregado.value = true;
  await nextTick();
  tituloPaso.value?.focus({ preventScroll: true });
}

const cerrar = () => emit("cerrar");

// Al desmontar y no en «Volver a la carta»: el botón atrás también la cierra.
onUnmounted(() => {
  clearTimeout(relojCodigo);
  if (entregado.value) carrito.vaciar();
});

/**
 * `whatsapp-mensaje` es una PLANTILLA, no una frase fija (SPEC-007): se
 * rellena con lo que el cliente escribió en el formulario.
 *
 * Una variable desconocida se deja tal cual, sin borrarla: si el
 * administrador escribe `{telefono}` (que no existe), lo ve en el mensaje y
 * lo corrige. Borrarla en silencio dejaría una frase rota sin pista de por
 * qué.
 */
function rellenarPlantilla(plantilla, valores) {
  return plantilla.replace(/\{(\w+)\}/g, (original, clave) =>
    Object.prototype.hasOwnProperty.call(valores, clave) ? valores[clave] : original
  );
}

const mensajeWhatsApp = computed(() => {
  const plantilla =
    props.config["whatsapp-mensaje"] ||
    `Hola, quiero confirmar mi pedido a domicilio en ${nombreRestaurante() || "el restaurante"}.`;
  return rellenarPlantilla(plantilla, {
    nombre: entrega.value.nombre,
    direccion: entrega.value.direccion,
  });
});

/**
 * Enlace wa.me al número del restaurante (parámetro `numero-whatsapp`):
 * abre el chat con el texto ya cargado. La API de enlace de WhatsApp solo
 * admite TEXTO — la imagen la adjunta el cliente a mano.
 */
const enlaceWhatsApp = computed(() => {
  const numero = props.config["numero-whatsapp"];
  if (!numero) return null;
  // Se codifica aquí, sobre el mensaje ya relleno — nunca sobre la plantilla.
  return `https://wa.me/${numero}?text=${encodeURIComponent(mensajeWhatsApp.value)}`;
});

/**
 * Descarga el QR como imagen para adjuntarlo a mano en WhatsApp: la API de
 * enlace de WhatsApp solo admite texto, así que la imagen la pega el
 * cliente. En Android funciona directo; en iPhone Safari a veces ignora la
 * descarga, y por eso además se muestra la instrucción de mantener
 * presionada la imagen.
 */
function descargarQr() {
  const enlace = document.createElement("a");
  enlace.href = qrDataUrl.value;
  enlace.download = `pedido-${nombreRestaurante() || "restaurante"}.png`;
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
}

/**
 * Atajo: el panel nativo para compartir del teléfono adjunta la imagen solo.
 * No existe forma de enviarla automáticamente a un número fijo — eso exigiría
 * la API de WhatsApp Business (integración pagada y verificada por Meta).
 * Solo se ofrece si `compartirDisponible` dio verdadero.
 */
async function compartirPorWhatsApp() {
  avisoCompartir.value = null;
  compartiendo.value = true;
  try {
    const texto = mensajeWhatsApp.value;

    if (compartirDisponible.value) {
      await navigator.share({
        files: [qrArchivo.value],
        text: texto,
        title: `Pedido ${nombreRestaurante() || "restaurante"}`,
      });
    } else {
      avisoCompartir.value =
        "Su navegador no permite adjuntar la imagen. Descargue el código y adjúntelo en el chat.";
    }
  } catch (e) {
    // El usuario cerró el panel de compartir sin elegir nada: no es un error.
    if (e?.name !== "AbortError") {
      avisoCompartir.value = "No se pudo abrir el panel para compartir. Descargue el código y adjúntelo en el chat.";
    }
  } finally {
    compartiendo.value = false;
  }
}

/* --- Pedido directo desde la mesa (SPEC-028 §C) ------------------------------- */

const vivo = useMesaVivaStore();
const directo = computed(() => !!carrito.mesaCodigo && vivo.directo.activo);
const habilitada = computed(() => directo.value && vivo.directo.habilitado);
// Se mandó y no se supo si llegó: solo queda reintentar ESE mismo envío.
const sinRespuesta = computed(() => !carrito.enviando && !!carrito.envio?.incierto);
// Mientras se envía, o sin saber si llegó, la lista no se toca: lo que se
// reintenta es lo que se mandó.
const listaFija = computed(() => !!carrito.envio);

// La mesa todavía no contestó cómo se pide aquí. Se espera un momento en vez de
// ofrecer un código que en un segundo cambia por «Enviar a cocina».
const averiguando = computed(() => (habilitada.value && !compartido.value)
  || (!!carrito.mesaCodigo && !vivo.directo.sabido && !vivo.directoSinRespuesta));

const confirmando = ref(false);
const recienHabilitada = ref(false);
const enCocina = ref(null); // { pedido, mesa, total }
const cajaConfirmar = useTemplateRef("cajaConfirmar");
const tituloPaso = useTemplateRef("tituloPaso");

const unidades = (n) => `${n} ${n === 1 ? "plato" : "platos"}`;

watch(habilitada, (si) => {
  recienHabilitada.value = si;
  confirmando.value = false;
  if (si) carrito.falloEnvio = null;
});

/**
 * Por qué no salió. Sale del carrito y no de `enviar`: el envío también se
 * reintenta solo al volver la señal o al recargar.
 */
const errorEnvio = computed(() => {
  const { motivo, detalle } = carrito.falloEnvio ?? {};
  if (motivo === "no_habilitada" && !directo.value) {
    return "Ya no se puede enviar directo a cocina. Genere el código y muéstreselo a su mesero: su pedido sigue aquí.";
  }
  if (motivo === "no_habilitada") return "Su mesa ya no está habilitada para pedir. Su pedido sigue aquí guardado.";
  // Los agotados quedan marcados en la lista, con su aviso; aquí solo se dice
  // algo si el servidor nombró uno que no está en ella.
  if (motivo === "agotado") return detalle;
  if (motivo === "cambio") return "Alguien de su mesa acaba de cambiar el pedido. Revíselo y envíelo.";
  if (motivo === "guardar") return detalle || "No pudimos guardar lo último que agregó. Revise su conexión e inténtelo de nuevo.";
  if (motivo === "otro") return detalle || "No se pudo enviar el pedido. Inténtelo de nuevo o llame al mesero.";
  return "";
});

/** Un paso breve antes de enviar: a cocina no hay cómo devolverse solo. */
async function pedirConfirmacion() {
  carrito.falloEnvio = null;
  avisoLeido.value = "";
  confirmando.value = true;
  emit("refrescar"); // que confirme con los precios de este momento
  await nextTick();
  cajaConfirmar.value?.focus({ preventScroll: true });
}

// Abierta un buen rato, la carta de fondo puede ir hasta un minuto atrasada.
onMounted(() => emit("refrescar"));

async function enviar() {
  const r = await carrito.enviarACocina();
  if (r) confirmando.value = false;
}

async function mostrarEnCocina(pedido) {
  recienHabilitada.value = false;
  confirmando.value = false;
  carrito.falloEnvio = null;
  enCocina.value = pedido;
  await nextTick();
  tituloPaso.value?.focus({ preventScroll: true });
}
watch(() => carrito.ultimoPedido, (pedido) => { if (pedido) mostrarEnCocina(pedido); });

/* --- El carrito de la mesa (SPEC-029) ------------------------------------------ */

// Otra persona lo envió: aquí se dice, para que nadie lo mande otra vez.
watch(() => deLaMesa.avisoEnvio, (aviso) => {
  if (!aviso) return;
  mostrarEnCocina(aviso);
  deLaMesa.avisoEnvio = null;
}, { immediate: true });

// Alguien cambió algo con la pregunta a la vista: lo que iba a confirmar ya no es
// lo que hay. Se cierra y se dice, y el toque que venía en camino no envía.
watch(() => [deLaMesa.firmaAjena, deLaMesa.datos?.ultimo_envio?.pedido].join(), () => {
  if (!confirmando.value || carrito.enviando) return;
  confirmando.value = false;
  if (!enCocina.value) carrito.fallar("cambio");
}, { flush: "sync" });

const moviendo = ref(null); // el renglón de otra persona que va por la red

async function quitarDeOtro(comensal, renglon) {
  if (moviendo.value) return;
  moviendo.value = renglon.id;
  if (await deLaMesa.mover("quitar", renglon.id)) {
    recordarQuitado({ nombre: `${renglon.nombre}, de ${comensal.nombre}`, renglon: renglon.id });
  }
  moviendo.value = null;
}

async function quitarAgotados() {
  for (const r of deLaMesa.agotadosDeOtros) await deLaMesa.mover("quitar", r.id);
  carrito.quitarAgotados();
}

const observacionDe = (r) => [...r.observaciones, r.nota].filter(Boolean).join(", ");

/* --- La lista ------------------------------------------------------------------ */

const abierto = ref(null); // el plato con las indicaciones a la vista
const noCabe = ref(false); // ya no le caben más indicaciones a ese plato
watch(abierto, () => { noCabe.value = false; });

function alternarObservacion(item, texto) {
  noCabe.value = !carrito.alternarObservacion(item.plato.id, texto);
}

/** Lo que le queda a la nota, contando las etiquetas que ya van. */
const largoNota = (item) =>
  Math.min(80, MAX_OBSERVACION - item.observaciones.join(", ").length - (item.observaciones.length ? 2 : 0));

const etiquetasDe = (item) => item.plato.observaciones ?? props.observacionesRapidas;
const resumenDe = (item) => [...item.observaciones, item.nota.trim()].filter(Boolean).join(", ");

// Con uno solo, «−» lo saca de la lista: se puede deshacer por si fue sin querer.
const quitado = ref(null); // { nombre, item, indice } lo mío, o { nombre, renglon } lo de otro
let relojQuitado = null;

function recordarQuitado(que) {
  clearTimeout(relojQuitado);
  quitado.value = que;
  relojQuitado = setTimeout(() => { quitado.value = null; }, 8000);
}

function restar(item) {
  if (item.cantidad > 1) return carrito.cambiarCantidad(item.plato.id, -1);
  const indice = carrito.items.indexOf(item);
  carrito.quitar(item.plato.id);
  recordarQuitado({ nombre: item.plato.nombre, item, indice });
}

function deshacerQuitar() {
  clearTimeout(relojQuitado);
  const { item, indice, renglon } = quitado.value;
  if (item) carrito.devolver(item, indice);
  else deLaMesa.mover("devolver", renglon);
  quitado.value = null;
}

onUnmounted(() => clearTimeout(relojQuitado));

const hayLista = computed(() =>
  !qrDataUrl.value && !pidiendoDatos.value && !enCocina.value && !entregado.value);

/** Qué va a pasar al tocar el botón. Va al final de la lista, no en el pie:
 *  ahí le quitaba al pedido la cuarta parte de la pantalla. */
const ayudaFinal = computed(() => {
  if (carrito.envio || averiguando.value) return "";
  if (!carrito.mesaCodigo) {
    return "Sigue con los datos de entrega. Después envía el código por WhatsApp para confirmar su domicilio.";
  }
  if (!directo.value) return "Su mesero escanea el código en la mesa y el pedido pasa a la cocina.";
  return habilitada.value ? "El pedido de todos pasa directo a la cocina y le avisamos a su mesero." : "";
});

/** Para la hoja: cada vez que cambia, los botones del pie son otros. */
const paso = computed(() => [
  !!enCocina.value, entregado.value, !!qrDataUrl.value, pidiendoDatos.value,
  confirmando.value, carrito.enviando, sinRespuesta.value, averiguando.value, directo.value, habilitada.value,
].map(Number).join(""));

// El botón que se tocó ya no está: sin esto el foco se cae al fondo y quien usa
// teclado o lector de pantalla queda perdido en la mitad del pedido.
const tituloHoja = useTemplateRef("tituloHoja");
watch(paso, () => {
  if (document.activeElement === document.body) tituloHoja.value?.focus({ preventScroll: true });
}, { flush: "post" });

const titulo = computed(() => {
  if (enCocina.value) return "Pedido enviado";
  if (compartido.value) return "El pedido de la mesa";
  if (pidiendoDatos.value) return "¿A dónde lo llevamos?";
  return "Su pedido";
});
</script>

<template>
  <HojaInferior titulo-id="carrito-titulo" ancho="680px" :paso="paso" @cerrar="cerrar">
    <template #cabecera>
      <header class="flex items-center justify-between gap-4 border-b border-tinta/12 px-5 pt-2.5 pb-3 sm:px-7 sm:pt-5 sm:pb-4">
        <div class="min-w-0">
          <!-- Mesa o domicilio: el cliente sabe desde el título a dónde va su pedido. -->
          <p class="text-[0.8125rem] font-semibold text-(--texto-2)">{{ carrito.mesaNombre || "Domicilio" }}</p>
          <h2 id="carrito-titulo" ref="tituloHoja" tabindex="-1" class="outline-none mt-0.5 font-display text-[1.625rem] leading-[1.05] font-light text-marca sm:text-[2rem]">{{ titulo }}</h2>
        </div>
        <button
          type="button" aria-label="Cerrar" @click="cerrar"
          class="pulsa grid size-11 shrink-0 cursor-pointer place-items-center rounded-full bg-tinta/8 text-tinta"
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none" />
          </svg>
        </button>
      </header>
    </template>

    <div class="px-5 pb-5 sm:px-7 sm:pb-6">
      <!-- Pedido directo: ya está en cocina -->
      <div v-if="enCocina" class="py-8 text-center">
        <span class="sello mx-auto grid size-20 place-items-center rounded-full bg-marca text-lienzo" aria-hidden="true">
          <svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
        </span>
        <h3 ref="tituloPaso" tabindex="-1" class="mt-5 font-display text-[1.875rem] leading-tight font-light text-marca outline-none">
          {{ enCocina.quien ? `${enCocina.quien} ya envió el pedido de todos` : "El pedido de la mesa ya está en cocina" }}
        </h3>
        <p v-if="enCocina.quien" class="mx-auto mt-2.5 max-w-80 text-[1rem] leading-snug text-(--texto-2)">
          <template v-if="enCocina.pendientes.length">
            Esto no alcanzó a ir: <strong class="font-semibold text-tinta">{{ enCocina.pendientes.join(", ") }}</strong>.
            Quedó en el carrito para enviarlo en otro pedido.
          </template>
          <template v-else>
            <template v-if="enCocina.iba">Lo suyo también va. </template><strong class="font-semibold text-tinta">Usted no tiene que enviar nada.</strong>
            Si quiere algo más, agréguelo y será otro pedido de la mesa.
          </template>
        </p>
        <p v-else class="mx-auto mt-2.5 max-w-80 text-[1rem] leading-snug text-(--texto-2)">
          Va lo de todos y su mesero ya lo sabe. Si quieren algo más, pueden volver a pedir desde aquí.
        </p>
        <p v-if="enCocina.total != null" class="mt-4 text-[1.0625rem] font-semibold text-tinta">
          <template v-if="enCocina.pedido">Pedido #{{ enCocina.pedido }} · </template>{{ moneda.format(enCocina.total) }}
        </p>
        <p v-if="enCocina.total != null && enCocina.total !== enCocina.esperado" class="mx-auto mt-1.5 max-w-80 text-[0.9375rem] leading-snug text-(--texto-2)">
          Un precio cambió mientras pedía: este es el total de ahora. Si no está de acuerdo, dígale a su mesero.
        </p>
      </div>

      <!-- Ya lo leyó el mesero, o ya se mandó por WhatsApp -->
      <div v-else-if="entregado" class="py-8 text-center">
        <span class="sello mx-auto grid size-20 place-items-center rounded-full bg-marca text-lienzo" aria-hidden="true">
          <svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
        </span>
        <h3 ref="tituloPaso" tabindex="-1" class="mt-5 font-display text-[1.875rem] leading-tight font-light text-marca outline-none">
          Todo listo
        </h3>
        <p class="mx-auto mt-2.5 max-w-80 text-[1rem] leading-snug text-(--texto-2)">
          {{ modo === "lugar"
            ? "Su mesero tiene su pedido. Si quiere algo más, puede armar otro."
            : "El restaurante le confirma por WhatsApp. Si quiere algo más, puede armar otro pedido." }}
        </p>
      </div>

      <!-- QR generado -->
      <div v-else-if="qrDataUrl" class="py-5 text-center">
        <h3 ref="tituloPaso" tabindex="-1" class="mx-auto max-w-80 text-[1.125rem] leading-snug font-semibold text-balance text-tinta outline-none">
          {{ modo === "lugar"
            ? "Muestre este código a su mesero para que lo escanee"
            : "Guarde el código y envíelo por WhatsApp" }}
        </h3>
        <img
          :src="qrDataUrl" alt="Código QR de su pedido"
          class="mx-auto mt-4 rounded-foto bg-white [image-rendering:pixelated]"
          :class="modo === 'lugar' ? 'w-full max-w-[min(100%,55dvh,380px)]' : 'size-52'"
        />

        <!-- Domicilio: dos pasos numerados. WhatsApp solo admite texto en
             su enlace, así que la imagen la adjunta el cliente — por eso
             el orden importa y se muestra como una secuencia, no como dos
             botones sueltos entre los que hay que adivinar. -->
        <template v-if="modo !== 'lugar'">
          <p class="mx-auto mt-3 max-w-80 text-[0.9375rem] leading-snug text-(--texto-2)">
            Sus datos ya van escritos en el mensaje.
          </p>
          <div class="mx-auto mt-4 grid max-w-80 gap-2.5">
            <button type="button" @click="descargarQr" class="boton-claro">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                <path d="M12 3v12m0 0l-4.5-4.5M12 15l4.5-4.5" stroke-linecap="round" stroke-linejoin="round" />
                <path d="M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" stroke-linecap="round" />
              </svg>
              1. Descargar el código
            </button>

            <a v-if="enlaceWhatsApp" :href="enlaceWhatsApp" target="_blank" rel="noopener" class="boton-directo">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
                <path d="M12 2a10 10 0 00-8.5 15.2L2 22l4.9-1.5A10 10 0 1012 2zm5.4 14.2c-.2.6-1.3 1.2-1.8 1.3-.5.1-1 .1-3.3-.7-2.8-1.1-4.6-4-4.7-4.2-.1-.2-1.1-1.5-1.1-2.9 0-1.4.7-2 1-2.3.2-.3.5-.3.7-.3h.5c.2 0 .4 0 .6.5.2.5.7 1.8.8 1.9.1.1.1.3 0 .5-.1.2-.2.3-.3.5-.2.2-.3.3-.1.6.2.3.9 1.5 2 2.4 1.4 1.2 2.5 1.6 2.8 1.7.3.1.5.1.7-.1.2-.2.8-.9 1-1.2.2-.3.4-.2.7-.1.3.1 1.8.9 2.1 1 .3.1.5.2.6.3.1.2.1.9-.1 1.5z" />
              </svg>
              2. Enviar por WhatsApp
            </a>

            <!-- El panel nativo adjunta la imagen solo, pero únicamente
                 existe sobre HTTPS. Se ofrece como atajo cuando el
                 navegador de verdad puede cumplirlo — nunca como el
                 camino principal, que debe funcionar siempre. -->
            <button
              v-if="compartirDisponible"
              type="button" @click="compartirPorWhatsApp" :disabled="compartiendo"
              class="min-h-11 cursor-pointer text-[0.9375rem] font-semibold text-marca underline underline-offset-4 disabled:opacity-50"
            >
              {{ compartiendo ? "Abriendo…" : "O comparta el código directamente" }}
            </button>
          </div>

          <p class="mx-auto mt-3 max-w-80 text-[0.875rem] leading-snug text-(--texto-2)">
            Si la descarga no funciona en su teléfono, mantenga presionada la imagen para
            guardarla y adjúntela en el chat.
          </p>
          <p v-if="avisoCompartir" role="alert" class="mx-auto mt-3 max-w-80 text-[0.875rem] leading-snug font-semibold text-tinta">{{ avisoCompartir }}</p>
        </template>
      </div>

      <!-- Formulario de entrega: va ANTES del QR (SPEC-002). Sin nombre,
           teléfono y dirección no hay domicilio posible. Quedan guardados en
           este teléfono para la próxima. -->
      <form v-else-if="pidiendoDatos" id="datos-entrega" novalidate class="grid gap-4 py-5" @submit.prevent="confirmarDatosEntrega">
        <div>
          <label for="entrega-nombre" class="rotulo">Nombre de quien recibe</label>
          <input
            id="entrega-nombre" name="nombre" v-model="entrega.nombre" type="text" maxlength="80"
            autocomplete="name" class="campo"
            :aria-invalid="!!errorEntrega.nombre" aria-describedby="falta-nombre"
          />
          <p id="falta-nombre" class="falta">{{ errorEntrega.nombre }}</p>
        </div>

        <div>
          <label for="entrega-telefono" class="rotulo">Teléfono</label>
          <input
            id="entrega-telefono" name="telefono" v-model="entrega.telefono" type="tel" maxlength="20"
            autocomplete="tel" inputmode="tel" class="campo"
            :aria-invalid="!!errorEntrega.telefono" aria-describedby="falta-telefono ayuda-telefono"
          />
          <p id="falta-telefono" class="falta">{{ errorEntrega.telefono }}</p>
          <p id="ayuda-telefono" class="mt-1.5 text-[0.875rem] leading-snug text-(--texto-2)">
            Para llamarle si no encontramos la dirección.
          </p>
        </div>

        <div>
          <label for="entrega-direccion" class="rotulo">Dirección exacta</label>
          <textarea
            id="entrega-direccion" name="direccion" v-model="entrega.direccion" maxlength="200" rows="3"
            autocomplete="street-address" placeholder="Calle, número, barrio, apartamento, punto de referencia…"
            class="campo resize-y leading-snug"
            @keydown.ctrl.enter="confirmarDatosEntrega" @keydown.meta.enter="confirmarDatosEntrega"
            :aria-invalid="!!errorEntrega.direccion" aria-describedby="falta-direccion"
          ></textarea>
          <p id="falta-direccion" class="falta">{{ errorEntrega.direccion }}</p>
        </div>

        <!-- Desde SPEC-019 estos datos SÍ se guardan en el servidor del
             restaurante. La Ley 1581 exige informarlo al titular; antes no
             hacía falta porque no salían de este navegador. -->
        <p class="text-[0.875rem] leading-snug text-(--texto-2)">
          Guardamos su nombre, teléfono y dirección para que no tenga que escribirlos la próxima
          vez. Puede pedir que los borremos cuando quiera.
        </p>
      </form>

      <template v-else>
        <template v-if="compartido">
          <p class="mt-4 rounded-2xl bg-marca-suave px-4 py-3 text-[0.9375rem] leading-snug text-(--sobre-suave)">
            <strong class="font-semibold">Este carrito es de toda la mesa.</strong>
            Cada quien agrega lo suyo desde su celular y al final <strong class="font-semibold">una sola persona</strong> lo envía.
          </p>

          <div v-if="deLaMesa.meQuitaron.length" role="status" class="mt-3 rounded-2xl bg-tinta/8 px-4 pt-3 pb-1.5 text-[0.9375rem] leading-snug">
            <div v-for="q in deLaMesa.meQuitaron" :key="q.id" class="flex flex-wrap items-center justify-between gap-x-3">
              <span class="min-w-0 flex-1 basis-40">{{ deLaMesa.nombreDe(q.por) }} quitó <strong class="font-semibold">{{ q.nombre }}</strong> de lo suyo.</span>
              <button type="button" @click="deLaMesa.mover('devolver', q.id)" class="min-h-11 cursor-pointer font-semibold text-marca underline underline-offset-4">Volver a agregarlo</button>
            </div>
            <button type="button" @click="deLaMesa.darPorVistos()" class="min-h-11 cursor-pointer font-semibold text-(--texto-2)">Está bien así</button>
          </div>

          <h3 class="mt-5 text-[1rem] font-bold text-marca">{{ deLaMesa.miNombre }}</h3>
          <p v-if="!carrito.items.length" class="mt-1 text-[0.9375rem] leading-snug text-(--texto-2)">
            Todavía no ha agregado nada. Escoja en la carta con el botón +
          </p>
        </template>

        <div v-if="!carrito.items.length && !compartido" class="py-12 text-center">
          <b class="mb-2 block font-display text-2xl font-light text-marca">Su pedido está vacío</b>
          <p class="text-[1rem] text-(--texto-2)">Agregue platos de la carta con el botón +</p>
          <button type="button" @click="cerrar" class="boton-claro mx-auto mt-6 max-w-60">Ver la carta</button>
        </div>

        <ul v-else-if="carrito.items.length" :inert="listaFija" :class="{ 'opacity-60': listaFija }">
          <li
            v-for="item in carrito.items"
            :key="item.plato.id"
            class="border-b border-tinta/12 py-3.5 last:border-b-0"
          >
            <div class="grid gap-x-3.5 gap-y-2 min-[18rem]:grid-cols-[60px_1fr] sm:grid-cols-[72px_1fr]">
              <img
                v-if="item.plato.foto" :src="item.plato.foto" alt=""
                class="size-[60px] rounded-[14px] object-cover sm:size-[72px]"
                :class="{ 'opacity-70 grayscale-[0.75]': !item.plato.disponible }"
              />
              <div v-else aria-hidden="true" class="grid size-[60px] place-items-center rounded-[14px] bg-marca-suave font-display text-2xl text-(--inicial) sm:size-[72px]">
                {{ item.plato.nombre.charAt(0) }}
              </div>

              <div class="min-w-0">
                <div class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                  <h3 class="min-w-0 flex-1 basis-24 text-[1rem] leading-tight font-semibold break-words text-tinta">{{ item.plato.nombre }}</h3>
                  <span class="shrink-0 text-[1rem] leading-tight font-semibold whitespace-nowrap text-tinta tabular-nums">
                    {{ moneda.format(item.plato.precio * item.cantidad) }}
                  </span>
                </div>
                <p v-if="!item.plato.disponible" class="mt-1 text-[0.875rem] font-semibold text-alerta">
                  {{ config["texto-plato-agotado"] || "Agotado hoy" }}
                </p>
                <p v-if="resumenDe(item) && abierto !== item.plato.id" class="mt-1 text-[0.875rem] leading-snug break-words text-(--texto-2)">
                  {{ resumenDe(item) }}
                </p>

                <div class="mt-1 flex flex-wrap items-center justify-between gap-2">
                  <!-- `-ml-2`: el texto queda en la línea del nombre y el toque, de 44 px. -->
                  <button
                    type="button"
                    :aria-expanded="abierto === item.plato.id"
                    :aria-controls="`indicaciones-${item.plato.id}`"
                    :aria-label="`Indicaciones de ${item.plato.nombre}`"
                    @click="abierto = abierto === item.plato.id ? null : item.plato.id"
                    class="pulsa -ml-2 inline-flex min-h-11 cursor-pointer items-center gap-1 rounded-full px-2 text-[0.875rem] font-semibold text-marca"
                  >
                    Indicaciones
                    <svg
                      viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"
                      class="transition-transform duration-200" :class="{ 'rotate-180': abierto === item.plato.id }"
                    ><path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none" /></svg>
                  </button>

                  <div class="inline-flex items-center rounded-full bg-tinta/8" role="group" :aria-label="`Cantidad de ${item.plato.nombre}`">
                    <button
                      type="button" @click="restar(item)"
                      :aria-label="item.cantidad > 1 ? `Quitar uno de ${item.plato.nombre}` : `Quitar ${item.plato.nombre} del pedido`"
                      class="pulsa grid size-11 cursor-pointer place-items-center rounded-full text-tinta"
                    >
                      <svg v-if="item.cantidad > 1" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M5 12h14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" /></svg>
                      <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.5h9.4L17.5 7M10 11v5M14 11v5" /></svg>
                    </button>
                    <span class="min-w-6 text-center text-[1rem] font-semibold tabular-nums" aria-live="polite">{{ item.cantidad }}</span>
                    <button
                      type="button" @click="carrito.cambiarCantidad(item.plato.id, 1)"
                      :disabled="!item.plato.disponible"
                      :aria-label="`Agregar uno de ${item.plato.nombre}`"
                      class="pulsa grid size-11 cursor-pointer place-items-center rounded-full text-tinta disabled:opacity-40"
                    >
                      <svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M5 12h14M12 5v14" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" /></svg>
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- Etiquetas rápidas: dan datos limpios a las estaciones. -->
            <div v-if="abierto === item.plato.id" :id="`indicaciones-${item.plato.id}`" class="abre pt-2.5 pb-1">
              <div v-if="etiquetasDe(item).length" class="flex flex-wrap gap-2" role="group" :aria-label="`Cómo quiere ${item.plato.nombre}`">
                <button
                  v-for="obs in etiquetasDe(item)" :key="obs.id"
                  type="button"
                  :aria-pressed="item.observaciones.includes(obs.texto)"
                  @click="alternarObservacion(item, obs.texto)"
                  class="pulsa inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-4 text-[0.875rem] font-semibold"
                  :class="item.observaciones.includes(obs.texto)
                    ? 'border-marca bg-marca text-lienzo'
                    : 'border-tinta/35 text-tinta'"
                >
                  <svg v-if="item.observaciones.includes(obs.texto)" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M5 12l5 5L20 7" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  {{ obs.texto }}
                </button>
              </div>
              <label :for="`nota-${item.plato.id}`" class="rotulo mt-3">Otra indicación</label>
              <input :id="`nota-${item.plato.id}`" v-model="item.nota" type="text" :maxlength="largoNota(item)" enterkeyhint="done" autocomplete="off" class="campo" @keydown.enter="$event.target.blur()" />
              <p v-if="noCabe" role="status" class="mt-1.5 text-[0.875rem] leading-snug text-(--texto-2)">
                A este plato ya no le caben más indicaciones. Quite una, o escríbalo en el comentario para la cocina.
              </p>
            </div>
          </li>
        </ul>

        <!-- Lo que escogieron los demás. Se puede quitar, no cambiar: cómo lo
             quiere lo sabe cada quien. -->
        <section v-for="c in deLaMesa.otros" :key="c.id" class="mt-5" :inert="listaFija" :class="{ 'opacity-60': listaFija }">
          <h3 class="text-[1rem] font-bold text-marca">{{ c.nombre }}</h3>
          <ul>
            <li v-for="r in c.renglones" :key="r.id" class="flex flex-wrap items-center gap-x-2 border-b border-tinta/12 py-1.5 last:border-b-0">
              <div class="min-w-0 flex-1 basis-32">
                <p class="text-[1rem] leading-tight font-semibold break-words text-tinta">{{ r.cantidad }} × {{ r.nombre }}</p>
                <p v-if="observacionDe(r)" class="mt-0.5 text-[0.875rem] leading-snug break-words text-(--texto-2)">{{ observacionDe(r) }}</p>
                <p v-if="!r.disponible" class="mt-0.5 text-[0.875rem] font-semibold text-alerta">{{ config["texto-plato-agotado"] || "Agotado hoy" }}</p>
              </div>
              <span class="ml-auto shrink-0 text-[1rem] font-semibold whitespace-nowrap text-tinta tabular-nums">{{ moneda.format(r.precio * r.cantidad) }}</span>
              <button
                type="button" @click="quitarDeOtro(c, r)" :disabled="!!moviendo"
                :aria-label="`Quitar ${r.nombre}, de ${c.nombre}`"
                class="pulsa grid size-11 shrink-0 cursor-pointer place-items-center rounded-full bg-tinta/8 text-tinta disabled:opacity-50"
              >
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.5h9.4L17.5 7M10 11v5M14 11v5" /></svg>
              </button>
            </li>
          </ul>
          <p v-if="c.comentario" class="mt-1 text-[0.875rem] leading-snug break-words text-(--texto-2)">Para la cocina: {{ c.comentario }}</p>
        </section>

        <div v-if="quitado" role="status" class="mt-2 flex items-center justify-between gap-3 rounded-2xl bg-tinta/8 py-1 pr-2 pl-4 text-[0.9375rem]">
          <span class="min-w-0 truncate">Quitó {{ quitado.nombre }}</span>
          <button type="button" @click="deshacerQuitar" class="min-h-11 shrink-0 cursor-pointer px-3 font-semibold text-marca underline underline-offset-4">Deshacer</button>
        </div>

        <div v-if="tieneAgotados && !listaFija" role="status" class="mt-3 rounded-2xl bg-alerta/10 px-4 py-3 text-[0.9375rem] leading-snug text-tinta">
          <strong class="font-semibold text-alerta">Se agotó: {{ nombresAgotados.join(", ") }}.</strong>
          <button type="button" @click="quitarAgotados" class="boton-claro mt-2.5">
            {{ nombresAgotados.length > 1 ? "Quitarlos" : "Quitarlo" }} y seguir con lo demás
          </button>
        </div>

        <!-- Sin platos se deja si ya había escrito algo: si no, no habría cómo borrarlo. -->
        <div v-if="(carrito.items.length || (compartido && (carrito.comentario || deLaMesa.baseComentario))) && !listaFija" class="mt-2 border-t border-tinta/12 pt-4">
          <label for="comentario" class="rotulo">{{ compartido ? "Su comentario para la cocina" : "Comentario para la cocina" }}</label>
          <textarea
            id="comentario" v-model="carrito.comentario" maxlength="200" rows="2"
            placeholder="Alergias, preferencias, algo que debamos saber…"
            class="campo resize-y leading-snug"
          ></textarea>
          <!-- El contador solo cuando importa: cerca del tope. -->
          <p v-if="carrito.comentario.length > 150" class="mt-1 text-right text-[0.8125rem] text-(--texto-2)">{{ carrito.comentario.length }} de 200</p>
        </div>

        <p v-if="avisoLeido" role="status" class="mt-4 rounded-2xl bg-marca-suave px-4 py-3 text-[0.9375rem] leading-snug font-semibold text-(--sobre-suave)">{{ avisoLeido }}</p>

        <p v-if="deLaMesa.error || deLaMesa.sinSubir" role="alert" class="mt-4 text-[0.9375rem] leading-snug font-semibold text-alerta">
          {{ deLaMesa.error || "Sin conexión: lo último que cambió todavía no lo ven los demás. Se guarda solo cuando vuelva la señal." }}
        </p>

        <p v-if="totalUnidades && ayudaFinal" class="mt-4 text-[0.875rem] leading-snug text-(--texto-2)">{{ ayudaFinal }}</p>
      </template>
    </div>

    <!-- ===== Pie: lo que sigue, siempre a la vista ===== -->
    <template #pie>
      <div v-if="!hayLista || totalUnidades || carrito.envio" class="border-t border-tinta/12 px-5 pt-3 pb-[calc(0.875rem+env(safe-area-inset-bottom))] sm:px-7 sm:pt-4 sm:pb-5">
        <button v-if="enCocina || entregado" type="button" @click="cerrar" class="boton-directo">Volver a la carta</button>
        <button v-if="entregado && !confirmadoPorMesero" type="button" @click="entregado = false" class="mt-1 min-h-11 w-full cursor-pointer text-[0.9375rem] font-semibold text-marca">
          No, volver al código
        </button>

        <div v-if="!enCocina && !entregado && qrDataUrl" class="grid grid-cols-2 gap-2.5">
          <button type="button" @click="cambiarPedido" class="boton-claro">Cambiar algo</button>
          <!-- En domicilio lo principal es enviarlo por WhatsApp, arriba. -->
          <button type="button" @click="marcarEntregado" :class="modo === 'lugar' ? 'boton-directo' : 'boton-claro'">
            {{ modo === "lugar" ? "Ya lo escanearon" : "Ya lo envié" }}
          </button>
        </div>

        <template v-else-if="!enCocina && pidiendoDatos">
          <p v-if="error" role="alert" class="aviso-error">{{ error }}</p>
          <div class="grid grid-cols-[1fr_1.8fr] gap-2.5">
            <button type="button" @click="pidiendoDatos = false; modo = null; error = null" class="boton-claro">Volver</button>
            <button type="submit" form="datos-entrega" :disabled="generando" class="boton-directo">
              <span v-if="generando" class="giro" aria-hidden="true"></span>
              {{ generando ? "Generando…" : "Generar el código" }}
            </button>
          </div>
        </template>

        <template v-else-if="hayLista && (totalUnidades || carrito.envio)">
          <div v-if="!carrito.envio" class="mb-2.5 flex items-baseline justify-between gap-3">
            <span class="text-[0.9375rem] text-(--texto-2)">{{ compartido ? "Total de la mesa" : "Total" }}, {{ unidades(totalUnidades) }}</span>
            <b class="text-[1.375rem] leading-none font-semibold text-tinta tabular-nums">{{ moneda.format(totalPrecio) }}</b>
          </div>

          <!-- No se supo si llegó: reintentar manda lo mismo, sin duplicar. Va
               primero que todo: mientras no se resuelva, no hay otro pedido. -->
          <template v-if="sinRespuesta">
            <p role="alert" class="mb-3 rounded-2xl bg-alerta/10 px-4 py-3 text-[0.9375rem] leading-snug text-tinta">
              <strong class="block text-[1rem] font-semibold text-alerta">Se fue la conexión al enviar</strong>
              El pedido de la mesa está guardado. Toque «Reintentar»: si ya había llegado, no se repite.
            </p>
            <button type="button" @click="enviar" class="boton-directo">
              Reintentar · {{ moneda.format(carrito.envio.total) }}
            </button>
          </template>

          <template v-else-if="carrito.enviando">
            <button type="button" disabled class="boton-directo boton-directo--ocupado" aria-live="polite">
              <span class="giro" aria-hidden="true"></span>
              Enviando a cocina…
            </button>
            <p class="mt-2.5 text-center text-[0.875rem] leading-snug text-(--texto-2)">Con poca señal puede tardar unos segundos.</p>
          </template>

          <button v-else-if="averiguando" type="button" disabled class="boton-directo boton-directo--ocupado">
            <span class="giro" aria-hidden="true"></span>
            Un momento…
          </button>

          <!-- ===== Pedido directo desde la mesa (SPEC-028 §C) ===== -->
          <template v-else-if="directo">
            <p v-if="errorEnvio" role="alert" class="aviso-error">{{ errorEnvio }}</p>

            <!-- Mesa sin habilitar: se dice y se resuelve ahí mismo. -->
            <div v-if="!habilitada">
              <div role="status" class="mb-3">
                <p class="text-[1.0625rem] leading-snug font-semibold text-tinta">
                  {{ vivo.fase === "nada" ? "Llame al mesero para que le habilite el pedido" : vivo.textoFase }}
                </p>
                <p class="mt-0.5 text-[0.875rem] leading-snug text-(--texto-2)">
                  {{ vivo.fase === "nada"
                    ? "Lo que escogió queda guardado aquí mientras tanto."
                    : "Cuando le habilite el pedido, aquí mismo podrá enviarlo a cocina." }}
                </p>
              </div>
              <p v-if="vivo.errorLlamado" role="alert" class="aviso-error">{{ vivo.errorLlamado }}</p>
              <button
                v-if="vivo.fase === 'nada'"
                type="button" @click="vivo.llamar('atencion')" :disabled="!!vivo.llamando"
                class="boton-directo"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
                {{ vivo.llamando ? "Avisando…" : "Llamar al mesero" }}
              </button>
            </div>

            <!-- Última mirada antes de enviar. -->
            <div
              v-else-if="confirmando"
              ref="cajaConfirmar" tabindex="-1" role="group" aria-labelledby="confirmar-envio"
              class="outline-none"
            >
              <p id="confirmar-envio" class="text-[1.0625rem] leading-snug font-semibold text-tinta">¿Ya terminaron todos?</p>
              <p class="mt-1 mb-3 text-[0.9375rem] leading-snug text-(--texto-2)">
                Va a enviar el pedido de <strong class="font-semibold text-tinta">toda la mesa</strong>:
                {{ unidades(totalUnidades) }}<template v-if="deLaMesa.personas > 1"> de {{ deLaMesa.personas }} personas</template>.
                Se envía una sola vez, no uno por celular.
              </p>
              <div class="grid grid-cols-[1fr_1.6fr] gap-2.5">
                <button type="button" @click="confirmando = false" class="boton-claro">Todavía no</button>
                <button type="button" @click="enviar" :disabled="tieneAgotados" class="boton-directo">Enviar el de todos</button>
              </div>
            </div>

            <template v-else>
              <p v-if="recienHabilitada" role="status" class="mb-3 rounded-2xl bg-marca-suave px-4 py-2.5 text-[0.9375rem] leading-snug font-semibold text-(--sobre-suave)">
                ¡Listo! Su mesa ya puede pedir. Cuando todos terminen, envíelo.
              </p>
              <button type="button" @click="pedirConfirmacion" :disabled="tieneAgotados" class="boton-directo">Enviar el pedido de todos</button>
            </template>
          </template>

          <!-- Ya no se pregunta «en el local o a distancia» (SPEC-027 §3): lo
               dice por dónde entró. Por el QR de una mesa → el código para el
               mesero, de un toque. Por el enlace general → domicilio: primero
               los datos de entrega, luego el código y WhatsApp. -->
          <template v-else>
            <p v-if="error || errorEnvio" role="alert" class="aviso-error">{{ error || errorEnvio }}</p>
            <button
              type="button"
              @click="elegirModo(carrito.mesaCodigo ? 'lugar' : 'distancia')"
              :disabled="generando || tieneAgotados"
              class="boton-directo"
            >
              <template v-if="generando"><span class="giro" aria-hidden="true"></span>Generando…</template>
              <template v-else>{{ carrito.mesaCodigo ? "Generar el código" : "Continuar con la entrega" }}</template>
            </button>
          </template>
        </template>
      </div>
    </template>
  </HojaInferior>
</template>

<style scoped>
/* El botón principal: el mismo en cada paso, para que el cliente siempre sepa
   dónde está lo que sigue. */
.boton-directo,
.boton-claro {
  display: flex;
  width: 100%;
  min-height: 3.25rem;
  align-items: center;
  justify-content: center;
  gap: 0.625rem;
  border-radius: 9999px;
  padding: 0.375rem 0.75rem;
  text-align: center;
  line-height: 1.2;
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  transition: transform 100ms ease-out, opacity 150ms;
}
.boton-directo {
  background: var(--color-marca);
  color: var(--color-lienzo);
}
.boton-claro {
  border: 1.5px solid var(--color-marca);
  background: var(--color-lienzo);
  color: var(--color-marca);
}
:is(.boton-directo, .boton-claro):active:not(:disabled) {
  transform: scale(0.98);
}
:is(.boton-directo, .boton-claro):disabled {
  cursor: default;
}
.boton-directo:disabled:not(.boton-directo--ocupado) {
  opacity: 0.45;
}

.pulsa {
  transition: transform 100ms ease-out, background-color 150ms, color 150ms;
}
.pulsa:active:not(:disabled) {
  transform: scale(0.94);
}

.rotulo {
  display: block;
  margin-bottom: 0.375rem;
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--color-tinta);
}
/* 16 px de letra: con menos, el iPhone amplía la página al tocar el campo. */
.campo {
  width: 100%;
  border: 1px solid color-mix(in srgb, var(--color-tinta) 50%, transparent);
  border-radius: 14px;
  background: var(--campo, #fff);
  padding: 0.6875rem 0.875rem;
  font-size: 1rem;
  color: var(--color-tinta);
  outline: none;
  transition: border-color 150ms, box-shadow 150ms;
}
.campo::placeholder {
  color: var(--texto-2);
  opacity: 1;
}
.campo:focus {
  border-color: var(--color-marca);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-marca) 30%, transparent);
}
.campo[aria-invalid="true"] {
  border-color: var(--color-alerta);
}
.falta:not(:empty) {
  margin-top: 0.375rem;
  font-size: 0.875rem;
  line-height: 1.35;
  font-weight: 600;
  color: var(--color-alerta);
}
.aviso-error {
  margin-bottom: 0.75rem;
  border-radius: 1rem;
  background: color-mix(in srgb, var(--color-alerta) 10%, transparent);
  padding: 0.625rem 1rem;
  font-size: 0.9375rem;
  line-height: 1.35;
  font-weight: 600;
  color: var(--color-alerta);
}

/* Las indicaciones aparecen donde se tocó, sin empujar de golpe la lectura. */
.abre {
  animation: abre 220ms var(--ease-suave);
}
@keyframes abre {
  from { opacity: 0; transform: translateY(-6px); }
}
/* El único festejo de la página: el pedido quedó hecho. */
.sello {
  animation: sello 420ms var(--ease-resorte);
}
@keyframes sello {
  from { opacity: 0; transform: scale(0.6); }
}
.giro {
  width: 1.125rem;
  height: 1.125rem;
  border: 2.5px solid color-mix(in srgb, currentColor 35%, transparent);
  border-top-color: currentColor;
  border-radius: 50%;
  animation: giro 800ms linear infinite;
}
@keyframes giro {
  to { transform: rotate(1turn); }
}
</style>

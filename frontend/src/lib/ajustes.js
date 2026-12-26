/**
 * Ajustes del panel (SPEC-027 §6): qué secciones hay, dónde cae cada
 * parámetro del sitio y el borrador de cambios con un solo «Guardar».
 *
 * Vive aparte de las vistas porque lo comparten tres capas: la columna de
 * secciones (el punto de «cambios sin guardar»), cada sección (su borrador)
 * y el diálogo que pregunta al salir.
 */
import { computed, onBeforeUnmount, reactive, ref, watchEffect } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import {
  actualizarParametro, listarParametros, subirImagenParametro,
} from "../api/configuracion";
import { aplicarTemaCliente } from "./tema";
import { PERMISOS_AJUSTES, cumple } from "./permisos";

/* --- Secciones -------------------------------------------------------- */

/** Trazos SVG (24×24, de línea) de cada sección. */
const ICONOS = {
  cobro: "M3 7h18v10H3zM3 11h18M7 15h3",
  contacto: "M12 21s-7-6.5-7-12a7 7 0 0 1 14 0c0 5.5-7 12-7 12zM12 11.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  personal: "M16 19v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1M9.5 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM21 19v-1a4 4 0 0 0-3-3.9M16 3.1a3.5 3.5 0 0 1 0 6.8",
  roles: "M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6zM9 12l2 2 4-4",
  menu: "M4 6h16M4 12h16M4 18h10",
  zonas: "M3 10h18M5 10v9M19 10v9M8 10V6h8v4",
  estaciones: "M6 3v8a3 3 0 0 0 6 0V3M9 3v18M17 3c-1.7 1.5-2 4-2 6s1 3 2 3v9",
  impresoras: "M7 8V3h10v5M7 17H4v-6a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v6h-3M7 14h10v7H7zM16.5 11h.01",
  identidad: "M12 3a9 9 0 1 0 0 18c1 0 1.5-.7 1.5-1.5 0-1.2-1-1.5-1-2.5 0-.8.7-1.5 1.5-1.5H16a5 5 0 0 0 5-5c0-4.1-4-7.5-9-7.5zM7.5 11.5h.01M10 7.5h.01M15 7.5h.01",
  portada: "M3 5h18v14H3zM3 15l5-5 4 4 3-3 6 6",
  textos: "M4 6V4h16v2M9 20h6M12 4v16",
  "realidad-aumentada": "M12 2l9 5v10l-9 5-9-5V7zM12 22V12M21 7l-9 5-9-5",
  operacion: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4",
  turnos: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
};

/**
 * Cada sección con su nombre, una frase que dice qué se hace ahí y el tono
 * de su cuadrito. Los tonos se repiten por familia (dinero, cara al cliente,
 * técnico) para que el ojo agrupe antes de leer.
 */
export const SECCIONES = {
  cobro: { nombre: "Cobro y pagos", resumen: "Quién cobra, propina, impuesto, medios de pago con su saldo y en qué se gasta.", tono: ["#E6EFE9", "#00473C"] },
  contacto: { nombre: "Horario y contacto", resumen: "Lo que el cliente ve para encontrarlo, escribirle y saber cuándo está abierto.", tono: ["#E4ECFB", "#2450B0"] },
  personal: { nombre: "Personal", resumen: "Quién trabaja aquí, qué rol tiene cada persona y su clave de entrada.", tono: ["#F3E8FB", "#7A3BAA"] },
  roles: { nombre: "Roles y permisos", resumen: "Cree roles a la medida y encienda solo lo que cada uno necesita ver y hacer.", tono: ["#FDE9E4", "#B4401F"] },
  menu: { nombre: "Menú", resumen: "Platos, categorías, promociones y observaciones de la carta.", tono: ["#FFF1D6", "#8A5A00"] },
  zonas: { nombre: "Zonas y mesas", resumen: "Organice el local por pisos o áreas y tenga a mano el QR de cada mesa.", tono: ["#E6EFE9", "#00473C"] },
  estaciones: { nombre: "Estaciones", resumen: "Cocina, bar, postres: a dónde llega cada plato para prepararse.", tono: ["#FFF1D6", "#8A5A00"] },
  impresoras: { nombre: "Impresoras", resumen: "Qué impresora usa cada lugar —cocina, bar, postres, caja— y qué papeles salen solos.", tono: ["#FFF1D6", "#8A5A00"] },
  identidad: { nombre: "Identidad", resumen: "Nombre, logo, colores y tipografías del restaurante.", tono: ["#E4ECFB", "#2450B0"] },
  portada: { nombre: "Portada y galería", resumen: "La primera impresión de la página del restaurante: portada, fotos del local y decoración.", tono: ["#E4ECFB", "#2450B0"] },
  textos: { nombre: "Textos", resumen: "Cada palabra que ve el cliente, por si quiere decirla a su manera.", tono: ["#F0F0EB", "#5F625C"] },
  "realidad-aumentada": { nombre: "Realidad aumentada", resumen: "Ver los platos en 3D y sobre la mesa desde el celular del cliente.", tono: ["#F0F0EB", "#5F625C"] },
  operacion: { nombre: "Operación", resumen: "Cómo piden los clientes en la mesa, moneda, vigencia del QR y tiempos de la cocina.", tono: ["#F0F0EB", "#5F625C"] },
  turnos: { nombre: "Turnos", resumen: "Historial de turnos de caja con su cuadre: qué faltó, qué sobró y quién cerró.", tono: ["#F0F0EB", "#5F625C"] },
};
for (const [id, s] of Object.entries(SECCIONES)) {
  s.id = id;
  s.icono = ICONOS[id];
  s.ruta = `admin-${id}`;
  s.permiso = PERMISOS_AJUSTES[id];
}

export const GRUPOS_AJUSTES = [
  { nombre: "Negocio", secciones: ["cobro", "contacto", "personal", "roles"] },
  { nombre: "Carta y salón", secciones: ["menu", "zonas", "estaciones", "impresoras"] },
  { nombre: "Apariencia", secciones: ["identidad", "portada", "textos"] },
  { nombre: "Avanzado", secciones: ["realidad-aumentada", "operacion", "turnos"] },
].map((g) => ({ ...g, secciones: g.secciones.map((id) => SECCIONES[id]) }));

export const PRIMERA_SECCION = GRUPOS_AJUSTES[0].secciones[0];

/**
 * Los grupos de Ajustes con solo las secciones que el rol permite (SPEC-027
 * §2); un grupo que se queda vacío no aparece. Quien solo tiene «Menú» ve
 * una columna con una sola sección, no trece que lo rebotan.
 */
export function gruposAjustesDe(permisos) {
  return GRUPOS_AJUSTES
    .map((g) => ({ ...g, secciones: g.secciones.filter((s) => cumple(permisos, s.permiso)) }))
    .filter((g) => g.secciones.length > 0);
}

/* --- Dónde cae cada parámetro ---------------------------------------- */

/**
 * El orden de los bloques dentro de cada sección de parámetros. Un bloque
 * que no esté aquí (un grupo nuevo del backend) se agrega al final: ningún
 * parámetro se queda sin pantalla.
 */
const BLOQUES = {
  cobro: [
    { titulo: "Quién cobra, propina e impuesto" },
  ],
  contacto: [
    { titulo: "Dónde y cómo contactarlo" },
    { titulo: "Pedidos a domicilio por WhatsApp", ayuda: "El cliente arma el pedido en la página y se lo manda por WhatsApp con este mensaje." },
    { titulo: "Ubicación en el mapa", ayuda: "En Google Maps, haga clic derecho sobre el local: el primer número es la latitud y el segundo, la longitud." },
    { titulo: "Horario de atención" },
  ],
  identidad: [
    { titulo: "Nombre y logo" },
    { titulo: "Colores", ayuda: "Los cambios se ven al instante en la vista previa. Nadie más los ve hasta que los guarde." },
    { titulo: "Tipografías", ayuda: "El nombre exacto de una familia de Google Fonts, por ejemplo «Nunito» o «Playfair Display»." },
  ],
  portada: [
    { titulo: "Portada" },
    { titulo: "Galería del local" },
    { titulo: "Decoración del fondo", ayuda: "Imágenes PNG con fondo transparente que adornan el menú." },
  ],
  textos: [
    { titulo: "Títulos de la página" },
    { titulo: "Botones y avisos" },
    { titulo: "Promociones" },
    { titulo: "Tiquete y pie de página" },
    { titulo: "Otros textos" },
  ],
  "realidad-aumentada": [
    { titulo: "Encendido" },
    { titulo: "Textos del visor 3D", ayuda: "Lo que ve y oye el cliente al mirar un plato en 3D o sobre su mesa." },
  ],
  operacion: [
    { titulo: "Pedido desde la mesa", ayuda: "Encendido, el cliente ve la carta al leer el QR de la mesa, pero solo puede pedir cuando un mesero le habilita la mesa desde Salón. Apagado, todo sigue como siempre: el cliente muestra un código y el mesero lo lee." },
    { titulo: "Moneda y formato" },
    { titulo: "Pedidos y cocina" },
    { titulo: "Otros ajustes", ayuda: "Parámetros nuevos que todavía no tienen una sección propia." },
  ],
};

/** Secciones que se arman solo con parámetros (las demás tienen su vista). */
export const SECCIONES_DE_PARAMETROS = Object.keys(BLOQUES);

const IDENTIDAD_VISUAL = new Set(["nombre-restaurante", "logo-tiquete"]);
const TIQUETE = new Set(["nit", "formato-tiquete", "mensaje-pie-tiquete", "texto-pie-sitio"]);

/**
 * [sección, bloque] de un parámetro, según su `grupo` del backend y, dentro
 * de «identidad», según su clave: ese grupo mezcla la marca (colores,
 * tipografías) con casi todos los textos de la página, y juntos eran una
 * lista de 30 filas donde nadie encontraba nada.
 */
export function ubicarParametro(p) {
  const clave = p.clave;
  switch (p.grupo) {
    case "cobro":
      return ["cobro", "Quién cobra, propina e impuesto"];
    case "contacto":
      if (clave.startsWith("mapa-")) return ["contacto", "Ubicación en el mapa"];
      if (clave.includes("whatsapp")) return ["contacto", "Pedidos a domicilio por WhatsApp"];
      return ["contacto", "Dónde y cómo contactarlo"];
    case "horario":
      return ["contacto", "Horario de atención"];
    case "identidad":
      if (IDENTIDAD_VISUAL.has(clave)) return ["identidad", "Nombre y logo"];
      if (p.tipo === "color") return ["identidad", "Colores"];
      if (clave.startsWith("fuente-")) return ["identidad", "Tipografías"];
      if (TIQUETE.has(clave)) return ["textos", "Tiquete y pie de página"];
      if (clave.startsWith("etiqueta-") || clave.startsWith("titulo-")) return ["textos", "Títulos de la página"];
      if (clave.includes("promo")) return ["textos", "Promociones"];
      if (clave.startsWith("texto-")) return ["textos", "Botones y avisos"];
      return ["textos", "Otros textos"];
    case "hero":
      return ["portada", "Portada"];
    case "galeria":
      return ["portada", "Galería del local"];
    case "decoracion":
      return ["portada", "Decoración del fondo"];
    case "realidad-aumentada":
      return ["realidad-aumentada", p.tipo === "booleano" ? "Encendido" : "Textos del visor 3D"];
    case "operacion":
      if (clave === "pedido-directo-en-mesa") return ["operacion", "Pedido desde la mesa"];
      if (clave === "moneda" || clave === "locale") return ["operacion", "Moneda y formato"];
      return ["operacion", "Pedidos y cocina"];
    default:
      return ["operacion", "Otros ajustes"];
  }
}

/** Los bloques de una sección, con sus parámetros, en orden y sin vacíos. */
export function bloquesDe(seccion, parametros) {
  const definidos = BLOQUES[seccion] ?? [];
  const mapa = new Map(definidos.map((b) => [b.titulo, { ...b, parametros: [] }]));
  for (const p of parametros) {
    const [s, titulo] = ubicarParametro(p);
    if (s !== seccion) continue;
    if (!mapa.has(titulo)) mapa.set(titulo, { titulo, parametros: [] });
    mapa.get(titulo).parametros.push(p);
  }
  return [...mapa.values()].filter((b) => b.parametros.length);
}

/**
 * Cómo se presenta cada parámetro cuando el tipo solo no basta: el sufijo
 * de un porcentaje, el teclado numérico del celular, un texto largo que
 * pide varias líneas, o una lista cerrada de valores. Las etiquetas que se
 * reescriben aquí venían en jerga («umbral», «locale») o sin tildes.
 */
export const PISTAS = {
  "propina-porcentaje": { sufijo: "%", teclado: "decimal", corto: true },
  "impuesto-porcentaje": { sufijo: "%", teclado: "decimal", corto: true },
  "qr-vigencia-horas": { sufijo: "horas", teclado: "numeric", corto: true, etiqueta: "Vigencia del QR de un pedido", ayuda: "Pasado este tiempo, el cliente tiene que generar un QR nuevo." },
  "umbral-cronometro-amarillo": { sufijo: "min", teclado: "numeric", corto: true, etiqueta: "Comanda en amarillo después de", ayuda: "Minutos desde que llega la comanda a la estación." },
  "umbral-cronometro-rojo": { sufijo: "min", teclado: "numeric", corto: true, etiqueta: "Comanda en rojo después de", ayuda: "Minutos desde que llega la comanda: ya va tarde." },
  "pedido-directo-en-mesa": { etiqueta: "Pedido directo desde la mesa", ayuda: "El mesero habilita la mesa y el cliente envía a cocina sin mostrar un código." },
  moneda: { corto: true, mayusculas: true, ayuda: "Código de tres letras: COP, USD, MXN…" },
  locale: { corto: true, etiqueta: "Formato regional", ayuda: "Cómo se escriben números y fechas: es-CO (Colombia), es-MX (México), en-US…" },
  "mapa-latitud": { teclado: "decimal", corto: true },
  "mapa-longitud": { teclado: "decimal", corto: true, etiqueta: "Longitud de la sede" },
  "numero-whatsapp": { teclado: "numeric", tipo: "tel" },
  telefono: { tipo: "tel" },
  correo: { tipo: "email" },
  "whatsapp-mensaje": { largo: true },
  "hero-subtitulo": { largo: true },
  "mensaje-pie-tiquete": { largo: true },
  "texto-pie-sitio": { largo: true },
  "formato-tiquete": { opciones: [["rollo", "Rollo térmico (80 mm)"], ["carta", "Hoja carta"]], ayuda: "El tamaño de papel en que se imprime el comprobante." },
};

/* --- Parámetros: una sola copia para todas las secciones --------------- */

/**
 * La lista se pide una vez y la comparten las secciones: saltar de
 * Identidad a Textos no vuelve a pedir 90 filas, y lo que una guarda lo ve
 * la otra (la vista previa de Portada usa los colores de Identidad).
 */
const parametros = ref([]);
let pidiendo = null;

export function useParametros() {
  const cargando = ref(!parametros.value.length);
  const error = ref("");
  async function cargar(forzar = false) {
    if (parametros.value.length && !forzar) {
      cargando.value = false;
      return;
    }
    cargando.value = true;
    error.value = "";
    try {
      pidiendo ??= listarParametros();
      parametros.value = await pidiendo;
    } catch {
      error.value = "No se pudieron cargar los ajustes. Revise la conexión y vuelva a intentarlo.";
    } finally {
      pidiendo = null;
      cargando.value = false;
    }
  }
  return { parametros, cargando, error, cargar };
}

/** Lo mismo que lee el servidor como «sí» (`Parametro.valor_resuelto`). */
const VALORES_SI = ["1", "true", "si", "sí"];
export const esSi = (valor) => VALORES_SI.includes(String(valor ?? "").trim().toLowerCase());

/* --- Cambios sin guardar ---------------------------------------------- */

/** Cuántos cambios sin guardar tiene cada sección (el punto de la lista). */
export const cambiosPorSeccion = reactive({});

/**
 * El diálogo de «¿salir sin guardar?». Uno solo para todo Ajustes, que lo
 * pinta el marco; las secciones lo piden y esperan la respuesta.
 */
export const dialogo = ref(null);

export function preguntar({ titulo, texto, aceptar, cancelar = "Seguir editando", peligro = true }) {
  return new Promise((resolver) => {
    dialogo.value = {
      titulo, texto, aceptar, cancelar, peligro,
      responder(si) {
        dialogo.value = null;
        resolver(si);
      },
    };
  });
}

const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
export const textoCambios = (n) => `${plural(n, "cambio", "cambios")} sin guardar`;

/**
 * Pregunta antes de salir de una sección con cambios: al cambiar de
 * sección o de pantalla (guardia del enrutador) y al cerrar o recargar la
 * pestaña (`beforeunload`, el único aviso que el navegador permite ahí).
 */
export function useAvisoAlSalir(seccion, cantidad) {
  function alDescargar(evento) {
    if (!cantidad.value) return;
    evento.preventDefault();
    evento.returnValue = "";
  }
  window.addEventListener("beforeunload", alDescargar);
  onBeforeUnmount(() => window.removeEventListener("beforeunload", alDescargar));

  onBeforeRouteLeave(async () => {
    const n = cantidad.value;
    if (!n) return true;
    return preguntar({
      titulo: "¿Salir sin guardar?",
      texto: `Tiene ${textoCambios(n)} en «${SECCIONES[seccion]?.nombre ?? "esta sección"}». Si sale ahora, se pierden.`,
      aceptar: "Salir sin guardar",
    });
  });
}

/* --- Borrador de una sección ------------------------------------------ */

/** Los guardados van de a cuatro: sin saturar el servidor ni el celular. */
async function enTandas(tareas, ancho = 4) {
  const resultados = new Array(tareas.length);
  let siguiente = 0;
  async function trabajador() {
    while (siguiente < tareas.length) {
      const i = siguiente++;
      try {
        resultados[i] = { ok: true, valor: await tareas[i]() };
      } catch (motivo) {
        resultados[i] = { ok: false, motivo };
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(ancho, tareas.length) }, trabajador));
  return resultados;
}

function mensajeDeError(e) {
  const datos = e?.response?.data;
  if (datos && typeof datos === "object") {
    const primero = datos.valor ?? datos.imagen ?? datos.detalle ?? Object.values(datos)[0];
    if (primero) return Array.isArray(primero) ? String(primero[0]) : String(primero);
  }
  if (e?.response?.status === 403) return "Su usuario no tiene permiso para cambiar esto.";
  return "No se pudo guardar. Revise la conexión e intente de nuevo.";
}

/**
 * El borrador de una sección (SPEC-027 §6): lo que se toca queda aquí y no
 * llega al servidor hasta «Guardar cambios». Así un administrador puede
 * probar colores en la vista previa sin que el cliente vea cada intento, y
 * deshacer todo con «Descartar».
 *
 * La API guarda de a un parámetro, así que «Guardar» manda solo los que
 * cambiaron, de a cuatro, y deja el error al lado del campo que falló; los
 * que sí se guardaron no se repiten en el siguiente intento.
 */
export function useBorrador(seccion, lista) {
  const valores = reactive({}); // id → valor de texto pendiente
  const archivos = reactive({}); // id → { archivo, url } de una imagen pendiente
  const errores = reactive({}); // id → mensaje del servidor
  const guardando = ref(false);
  const resultado = ref(null); // { guardados, fallidos } del último intento

  const porId = computed(() => new Map(lista.value.map((p) => [p.id, p])));

  function valor(p) {
    return p.id in valores ? valores[p.id] : p.valor;
  }

  /**
   * Valor por clave, con el borrador encima: lo usa la vista previa. Busca
   * en TODOS los parámetros, no solo los de la sección: la portada se ve
   * con los colores de Identidad aunque se esté editando otra cosa.
   */
  function valorDeClave(clave) {
    const p = parametros.value.find((x) => x.clave === clave);
    if (!p) return "";
    if (p.tipo === "imagen") return archivos[p.id]?.url ?? p.valor_resuelto ?? "";
    return valor(p);
  }

  function poner(p, nuevo) {
    delete errores[p.id];
    resultado.value = null;
    const igual = p.tipo === "booleano" ? esSi(nuevo) === esSi(p.valor) : nuevo === p.valor;
    if (igual) delete valores[p.id];
    else valores[p.id] = nuevo;
  }

  function ponerArchivo(p, archivo) {
    delete errores[p.id];
    resultado.value = null;
    if (archivos[p.id]) URL.revokeObjectURL(archivos[p.id].url);
    if (archivo) archivos[p.id] = { archivo, url: URL.createObjectURL(archivo) };
    else delete archivos[p.id];
  }

  const cambiados = computed(() => {
    const ids = new Set([...Object.keys(valores), ...Object.keys(archivos)].map(Number));
    return [...ids].map((id) => porId.value.get(id)).filter(Boolean);
  });
  const cantidad = computed(() => cambiados.value.length);

  function descartar() {
    for (const id of Object.keys(valores)) delete valores[id];
    for (const [id, a] of Object.entries(archivos)) {
      URL.revokeObjectURL(a.url);
      delete archivos[id];
    }
    for (const id of Object.keys(errores)) delete errores[id];
    resultado.value = null;
  }

  async function guardar() {
    if (guardando.value || !cantidad.value) return;
    guardando.value = true;
    resultado.value = null;
    const lote = cambiados.value;
    const tareas = lote.map((p) => () => (
      archivos[p.id]
        ? subirImagenParametro(p.id, archivos[p.id].archivo)
        : actualizarParametro(p.id, { valor: valores[p.id] })
    ));
    const respuestas = await enTandas(tareas);
    let guardados = 0;
    respuestas.forEach((r, i) => {
      const p = lote[i];
      if (r.ok) {
        guardados++;
        // Se actualiza la copia compartida: las demás secciones y la vista
        // previa ven el valor nuevo sin volver a pedir la lista.
        Object.assign(p, r.valor);
        delete valores[p.id];
        if (archivos[p.id]) {
          URL.revokeObjectURL(archivos[p.id].url);
          delete archivos[p.id];
        }
        delete errores[p.id];
      } else {
        errores[p.id] = mensajeDeError(r.motivo);
      }
    });
    resultado.value = { guardados, fallidos: lote.length - guardados };
    guardando.value = false;
    if (guardados) reaplicarTema();
    if (!resultado.value.fallidos) {
      // El «Cambios guardados» se queda un momento y se va solo.
      setTimeout(() => {
        if (resultado.value && !resultado.value.fallidos && !cantidad.value) resultado.value = null;
      }, 2600);
    }
  }

  // El punto de «cambios sin guardar» en la columna de secciones.
  watchEffect(() => {
    if (cantidad.value) cambiosPorSeccion[seccion] = cantidad.value;
    else delete cambiosPorSeccion[seccion];
  });
  onBeforeUnmount(() => {
    delete cambiosPorSeccion[seccion];
    for (const a of Object.values(archivos)) URL.revokeObjectURL(a.url);
  });

  useAvisoAlSalir(seccion, cantidad);

  return {
    valor, valorDeClave, poner, ponerArchivo, archivos, errores,
    cambiados, cantidad, guardando, resultado, guardar, descartar,
  };
}

/**
 * El panel interno también lleva el nombre y las tipografías del
 * restaurante (MarcoInterno): al guardar Identidad se reaplica sin recargar.
 */
function reaplicarTema() {
  const config = {};
  for (const p of parametros.value) config[p.clave] = p.valor_resuelto;
  aplicarTemaCliente(config);
}

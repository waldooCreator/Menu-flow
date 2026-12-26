<script setup>
/**
 * Vista de salón (SPEC-012), por zonas y con llamados (SPEC-027).
 *
 * La regla de oro de la spec manda sobre todo lo demás: **el mesero manda,
 * el sistema nunca espera ni adivina**. Por eso aquí no hay temporizadores
 * que liberen mesas solas, no hay diálogos de confirmación (confirmar es
 * hacer esperar) y ninguna acción queda bloqueada por el estado de un
 * pedido — liberar funciona incluso con comida en el fuego, porque el caso
 * real es el cliente que empacó y se fue.
 *
 * Liberar la mesa NO cierra el pedido: son dos cosas independientes.
 *
 * SPEC-027: las mesas van zona por zona («Primer piso», «Terraza»…), una
 * debajo de otra, con un filtro arriba para quien solo atiende una. Una mesa
 * que llama o pide la cuenta se ve como tal — «Llamando», «Pide la cuenta» —
 * y además sube como aviso rojo arriba de todo: lo urgente primero. Esos dos
 * estados NO se guardan en la mesa: salen de su llamado pendiente, así que
 * se apagan solos al atenderlo y nunca pisan libre/apartada/ocupada.
 *
 * SPEC-028: cada mesa tiene su mesero (se ve en la ficha y se puede tomar la
 * de otro), el llamado pasa por «Voy en camino» antes de «Ya los atendí», y
 * con el pedido directo encendido se habilita aquí la mesa que va a pedir sola.
 *
 * Se diseña primero para teléfono (360–430 px) y tablet: fichas compactas,
 * hoja de acciones abajo, al alcance del pulgar. En PC la rejilla se abre a
 * lo ancho.
 */
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  listarSalon, cambiarEstadoMesa, listarPedidosActivos, cambiarDestino, entregarPedido,
  habilitarPedidoDirecto, tomarMesa,
} from "../../api/pedidos";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import AvisosTelefono from "../../components/AvisosTelefono.vue";
import { useAuthStore } from "../../stores/auth";
import { bloquearScroll, liberarScroll } from "../../lib/bloqueoScroll";
import {
  llamados as misLlamados, irEnCamino, cerrarLlamado, esperando, esMiLlamado, loLlevo,
  soyYo, emitir,
} from "../../lib/llamados";
import { formatearMoneda } from "../../lib/tema";

const router = useRouter();
const auth = useAuthStore();
const moneda = { format: formatearMoneda };
const zonas = ref([]); // [{ id, nombre, mesas: [...] }]
const domicilios = ref([]);
// Si el local usa el pedido directo desde la mesa (SPEC-028 §C, en Ajustes).
const pedidoDirecto = ref(false);
const cargando = ref(true);
// Se guarda el CÓDIGO y no el objeto: el sondeo reemplaza las mesas cada
// pocos segundos y la hoja abierta tiene que mostrar la versión fresca.
const codigoAbierto = ref(null);
const ahora = ref(Date.now());
// Hoja «Avisos en este teléfono» (SPEC-027 §5): activar el Web Push aquí,
// en el salón, que es donde el mesero vive el turno.
const avisosAbiertos = ref(false);

// Todas las mesas, planas. Son los MISMOS objetos de `zonas`: cambiar una
// aquí la cambia en su zona.
const mesas = computed(() => zonas.value.flatMap((z) => z.mesas));
const mesaAbierta = computed(() => mesas.value.find((m) => m.codigo === codigoAbierto.value) ?? null);

/**
 * Permisos a la medida (SPEC-027 §2). El backend es quien de verdad decide;
 * esto solo evita ofrecer un botón que va a fallar. La guardia de rutas ya
 * dejó el perfil al día, con su lista de permisos.
 */
const puedeCambiar = computed(() => auth.puede("servicio.salon.cambiar"));
// «Cobrar» lleva a Cuentas, que cobra con `caja.cobrar`; quien solo toma
// pedidos ve la cuenta, pero cobrarla le toca a otro.
const puedeCobrar = computed(() => auth.puede("caja.cobrar"));
// Quien solo vigila el salón ve los llamados, pero atenderlos es de quien sirve.
const puedeAtender = computed(() => auth.puede("servicio.llamados"));
const puedeVerCuentas = computed(() => auth.puede("servicio.pedidos", "caja.cobrar"));
// Tomar una mesa y dejarla pedir sola es de quien toma pedidos.
const puedePedidos = computed(() => auth.puede("servicio.pedidos"));

/* --- Estados ------------------------------------------------------------- */

// Cada estado se distingue por color Y por texto — nunca solo por color,
// que dejaría fuera a quien no lo distingue (SPEC-027 §7). «Ocupada» deja de
// ser roja: el rojo queda reservado para la mesa que llama, que es lo único
// que de verdad pide correr.
const ESTILOS = {
  libre: {
    etiqueta: "Libre", singular: "libre", plural: "libres",
    ficha: "bg-white text-panel-tinta ring-1 ring-black/8",
    punto: "bg-emerald-500",
  },
  apartada: {
    etiqueta: "Apartada", singular: "apartada", plural: "apartadas",
    ficha: "bg-amber-50 text-amber-900 ring-1 ring-amber-400/45",
    punto: "bg-amber-500",
  },
  ocupada: {
    etiqueta: "Ocupada", singular: "ocupada", plural: "ocupadas",
    ficha: "bg-panel-marca text-white",
    punto: "bg-emerald-200",
  },
  cuenta: {
    etiqueta: "Pide la cuenta", singular: "pide la cuenta", plural: "piden la cuenta",
    ficha: "bg-blue-50 text-blue-900 ring-2 ring-blue-600",
    punto: "bg-blue-600",
  },
  llamando: {
    etiqueta: "Llamando", singular: "llama", plural: "llaman",
    ficha: "bg-white text-alerta ring-2 ring-alerta",
    punto: "bg-alerta",
  },
  // Alguien ya respondió: deja de ser rojo, que es para lo que nadie ha visto.
  encamino: {
    etiqueta: "En camino", singular: "en camino", plural: "en camino",
    ficha: "bg-emerald-50 text-emerald-900 ring-2 ring-emerald-700",
    punto: "bg-emerald-700",
  },
};

const estilo = (estado) => ESTILOS[estado] ?? ESTILOS.libre;

/** Lo que se ve: el llamado sin cerrar manda sobre el estado guardado. */
function estadoVisible(m) {
  if (m.llamado && !esperando(m.llamado)) return "encamino";
  if (m.llamado) return m.llamado.motivo === "cuenta" ? "cuenta" : "llamando";
  return m.estado;
}

/** «Mesa 12» se ve como «12» en la ficha: cabe en un teléfono de 360 px. */
function nombreCorto(nombre) {
  return nombre.replace(/^mesa\s+/i, "");
}

const resumen = computed(() => {
  const c = { libre: 0, apartada: 0, ocupada: 0, cuenta: 0, llamando: 0, encamino: 0 };
  for (const m of mesas.value) {
    // Libres/apartadas/ocupadas cuentan lo físico (la pregunta de lejos es
    // «¿cuántas libres?»); los llamados se cuentan aparte, encima.
    if (c[m.estado] !== undefined) c[m.estado] += 1;
    if (m.llamado) c[estadoVisible(m)] += 1;
  }
  // Libres y ocupadas siempre; lo demás solo cuando hay algo que contar.
  return Object.keys(c)
    .filter((e) => c[e] > 0 || e === "libre" || e === "ocupada")
    .map((e) => ({ estado: e, texto: `${c[e]} ${c[e] === 1 ? ESTILOS[e].singular : ESTILOS[e].plural}` }));
});

/* --- Filtro por zona ------------------------------------------------------ */

// Se recuerda en este aparato: quien atiende solo la terraza no quiere
// elegirla cada vez que abre el salón.
const CLAVE_FILTRO = "menuflow_salon_zona";
const filtro = ref(leerFiltro());

function leerFiltro() {
  try {
    return localStorage.getItem(CLAVE_FILTRO) || "todas";
  } catch {
    return "todas";
  }
}

watch(filtro, (valor) => {
  try {
    localStorage.setItem(CLAVE_FILTRO, valor);
  } catch {
    // Sin almacenamiento solo se pierde la comodidad de recordarlo.
  }
});

const filtros = computed(() => [
  { id: "todas", nombre: "Todas", n: mesas.value.length },
  ...zonas.value.map((z) => ({ id: String(z.id), nombre: z.nombre, n: z.mesas.length })),
]);

const zonasVisibles = computed(() => {
  const elegida = zonas.value.find((z) => String(z.id) === filtro.value);
  // Una zona recordada que ya no existe (se desactivó) no deja el salón vacío.
  return elegida ? [elegida] : zonas.value;
});

/** Todo lo que la ficha dice por escrito, para el lector de pantalla. */
function descripcionDe(m) {
  return [
    m.nombre,
    estilo(estadoVisible(m)).etiqueta,
    m.mesero && (soyYo(m.mesero) ? "la atiendes tú" : `la atiende ${m.mesero.nombre}`),
    m.pedido_habilitado && "puede pedir desde su celular",
  ].filter(Boolean).join(", ");
}

function libresDe(zona) {
  return zona.mesas.filter((m) => m.estado === "libre").length;
}

/* --- Tiempos ------------------------------------------------------------- */

function minutosDesde(iso) {
  if (!iso) return null;
  return Math.floor((ahora.value - new Date(iso).getTime()) / 60000);
}

function tiempoLegible(iso) {
  const min = minutosDesde(iso);
  if (min === null || min < 1) return null;
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  return `${h} h ${min % 60} min`;
}

function haceCuanto(iso) {
  const t = tiempoLegible(iso);
  return t ? `hace ${t}` : "ahora mismo";
}

/** Lo de abajo de la ficha: cuánto lleva y cuánto va, sin tener que entrar. */
function pieDe(m) {
  if (m.estado === "libre") return "";
  const partes = [];
  const t = tiempoLegible(m.estado_desde);
  if (t) partes.push(t);
  if (m.cuenta_total > 0) partes.push(moneda.format(m.cuenta_total));
  return partes.join(" · ");
}

/* --- Carga y sondeo -------------------------------------------------------- */

// Mientras una acción del mesero va por la red, el sondeo no pisa la
// pantalla: traería el estado de ANTES y la ficha parpadearía hacia atrás.
let enVuelo = 0;
// Sube al empezar y al terminar cada acción: una consulta que salió antes y
// llega después de que la acción terminó también trae lo de antes.
let version = 0;
// Llamados ya atendidos desde esta pantalla: una consulta que salió antes de
// atenderlos los traería de vuelta por un instante.
const atendidos = new Set();

async function cargar() {
  const v = version;
  try {
    const salon = await listarSalon();
    if (enVuelo > 0 || v !== version) return;
    // Sin `zonas` (API anterior a SPEC-027) todo cabe en una sola zona.
    const nuevas = salon.zonas ?? [{ id: 0, nombre: "Salón", mesas: salon.mesas }];
    for (const z of nuevas) {
      for (const m of z.mesas) if (m.llamado && atendidos.has(m.llamado.id)) m.llamado = null;
    }
    zonas.value = nuevas;
    domicilios.value = salon.domicilios;
    pedidoDirecto.value = !!salon.pedido_directo;
  } catch {
    // El salón que ya está pintado sigue sirviendo si una consulta falla.
  } finally {
    cargando.value = false;
  }
}

function alVolver() {
  if (!document.hidden) cargar();
}

/** Una acción sobre una mesa: aparta el sondeo mientras va y recarga al volver. */
async function conAccion(tarea) {
  enVuelo += 1;
  version += 1;
  try {
    return await tarea();
  } finally {
    enVuelo -= 1;
    version += 1;
    cargar();
  }
}

/* --- Llamados (SPEC-027 §4, SPEC-028 B) -------------------------------------- */

// Primero lo que nadie ha visto, del que más lleva esperando al más nuevo;
// después los que ya tienen a alguien en camino.
const llamados = computed(() =>
  mesas.value
    .filter((m) => m.llamado)
    .sort((a, b) =>
      esperando(b.llamado) - esperando(a.llamado)
      || new Date(a.llamado.creado) - new Date(b.llamado.creado)),
);

// El salón trae los llamados de TODAS las mesas; cuáles son míos lo dice la
// lista de llamados del aviso flotante, que se consulta cada 3 s.
const mio = (m) => misLlamados.value.find((l) => l.id === m.llamado?.id);
const loLlevoYo = (m) => !!mio(m) && loLlevo(mio(m));
const meLlama = (m) => !!mio(m) && esMiLlamado(mio(m));

function tituloLlamado(m) {
  if (!esperando(m.llamado)) {
    if (loLlevoYo(m)) return `Vas en camino a ${m.nombre}`;
    return `${m.llamado.destinatario_nombre || "Alguien"} va en camino a ${m.nombre}`;
  }
  if (m.llamado.motivo === "cuenta") return `${m.nombre} pide la cuenta`;
  return meLlama(m) ? `${m.nombre} te está llamando` : `${m.nombre} está llamando`;
}

function paraQuien(m) {
  if (!esperando(m.llamado)) return m.llamado.motivo === "cuenta" ? "pidió la cuenta" : "el cliente ya lo sabe";
  if (meLlama(m)) return "para ti";
  return m.llamado.destinatario_nombre ? `para ${m.llamado.destinatario_nombre}` : "sin mesero disponible";
}

function detalleLlamado(m) {
  return `${m.zona_nombre} · ${paraQuien(m)} · ${haceCuanto(m.llamado.creado)}`;
}

/**
 * «Voy en camino» y «Ya los atendí». Optimista como todo lo demás: la pantalla
 * cambia ya. Si otro mesero llegó primero (409) se avisa y se recarga — la
 * mesa ya tiene quien la atienda, que es lo que importa.
 */
function responder(m, accion) {
  const llamado = m.llamado;
  if (!llamado) return;
  return conAccion(async () => {
    const r = await accion({
      ...llamado, mesa_codigo: m.codigo, mesa_nombre: m.nombre, zona_nombre: m.zona_nombre,
    });
    if (r.ok) return;
    if (!r.conflicto) m.llamado = llamado;
    avisar(r.conflicto ? `${m.nombre}: ${r.mensaje}` : r.mensaje, r.conflicto ? "bien" : "mal");
  });
}

/** Aviso corto arriba de la pantalla; lo pinta AvisoLlamados, en el marco. */
function avisar(texto, tipo = "mal") {
  emitir("menuflow:aviso", { texto, tipo });
}

// La alerta (AvisoLlamados) y este salón responden con las mismas funciones:
// responder en uno cambia el otro sin esperar al siguiente sondeo, y un
// llamado nuevo recarga el salón de inmediato.
function alCambiarLlamado({ detail: { id, estado } }) {
  version += 1;
  if (estado === "atendido") atendidos.add(id);
  else atendidos.delete(id);
  const mesa = mesas.value.find((m) => m.llamado?.id === id);
  if (mesa) mesa.llamado = estado === "atendido" ? null : { ...mesa.llamado, estado };
  // Volvió atrás (no hubo red) y ya se había quitado: se pide otra vez.
  else if (estado !== "atendido") cargar();
}

/* --- Mesero de la mesa y pedido directo (SPEC-028, C y D) ----------------------- */

/**
 * Habilitar deja que la mesa mande su pedido a cocina desde su celular. El
 * backend la liga a quien la habilita y cierra su llamado: si el mesero ya
 * está ahí, no tiene que atenderlo aparte.
 */
function cambiarPedidoDirecto(m, habilitado) {
  const antes = { pedido_habilitado: m.pedido_habilitado, llamado: m.llamado };
  m.pedido_habilitado = habilitado;
  if (habilitado) m.llamado = null;
  return conAccion(async () => {
    try {
      await habilitarPedidoDirecto(m.codigo, habilitado);
    } catch (e) {
      Object.assign(m, antes);
      avisar(e.response?.data?.detalle || `No se pudo cambiar ${m.nombre}. Revisa la conexión e inténtalo de nuevo.`);
    }
  });
}

function tomar(m) {
  return conAccion(async () => {
    try {
      await tomarMesa(m.codigo);
      avisar(`${m.nombre} ahora es tuya`, "bien");
    } catch (e) {
      avisar(e.response?.data?.detalle || `No se pudo tomar ${m.nombre}. Revisa la conexión e inténtalo de nuevo.`);
    }
  });
}

/* --- Domicilios ------------------------------------------------------------- */

/**
 * Marcar entregado (SPEC-012). Es lo ÚNICO que saca un domicilio de la zona:
 * cobrarlo no lo retira, porque se puede pagar por anticipado o al recibir.
 */
async function entregar(dom) {
  domicilios.value = domicilios.value.filter((d) => d.pedido_id !== dom.pedido_id);
  try {
    await entregarPedido(dom.pedido_id);
  } catch {
    await cargar();
  }
}

function minutosDeDomicilio(iso) {
  return Math.max(0, Math.floor((ahora.value - new Date(iso).getTime()) / 60000));
}

/* --- Al liberar con pedido en curso: preguntar, no dejar huérfano -------- */

/**
 * Atajarlo en el origen (SPEC-011). Antes, liberar una mesa con un pedido
 * en cocina dejaba la tarjeta de la estación apuntando a una mesa donde ya
 * hay otra gente — y el mesero tenía que ir a buscar después ese pedido sin
 * mesa. Es más barato preguntar en el momento.
 *
 * No traba nada: "se queda" es un toque.
 */
const pedidoHuerfano = ref(null); // { mesa, pedidos: [...] }

async function pedidosDeLaMesa(codigo) {
  try {
    const activos = await listarPedidosActivos();
    return activos.filter((p) => p.mesa_codigo === codigo);
  } catch {
    return [];
  }
}

async function liberar(mesa) {
  // La hoja se cierra YA; la consulta de pedidos no hace esperar al mesero.
  codigoAbierto.value = null;
  const enCurso = await pedidosDeLaMesa(mesa.codigo);
  await aplicar(mesa.codigo, "libre");
  if (enCurso.length) pedidoHuerfano.value = { mesa, pedidos: enCurso };
}

async function reubicar(pedido, destino) {
  await cambiarDestino(pedido.id, destino);
  pedidoHuerfano.value = null;
  await cargar();
}

/* --- Deshacer: recuadro abajo, 5 segundos (SPEC-012) ----------------------- */

const revertir = ref(null); // { codigo, nombre, estadoAnterior }
let temporizadorRevertir = null;

function ofrecerRevertir(mesa, estadoAnterior) {
  clearTimeout(temporizadorRevertir);
  revertir.value = { codigo: mesa.codigo, nombre: mesa.nombre, estadoAnterior };
  temporizadorRevertir = setTimeout(() => (revertir.value = null), 5000);
}

async function aplicarReversion() {
  const r = revertir.value;
  if (!r) return;
  revertir.value = null;
  clearTimeout(temporizadorRevertir);
  await aplicar(r.codigo, r.estadoAnterior, { ofrecerDeshacer: false });
}

/* --- Acciones ------------------------------------------------------------ */

async function aplicar(codigo, estado, { ofrecerDeshacer = true } = {}) {
  const mesa = mesas.value.find((m) => m.codigo === codigo);
  codigoAbierto.value = null;
  if (!mesa) return;
  const anterior = mesa.estado;
  // Tocar el estado en el que ya está no hace nada (ni ofrece deshacer).
  if (anterior === estado) return;

  // Optimista: la pantalla responde ya. Si la llamada falla se revierte.
  // Hacer esperar al mesero por la red es la misma falta que hacerlo
  // esperar por un diálogo.
  mesa.estado = estado;
  mesa.estado_desde = new Date().toISOString();

  enVuelo += 1;
  version += 1;
  try {
    const actualizada = await cambiarEstadoMesa(codigo, estado);
    // Solo lo que esta llamada sabe; el llamado y la cuenta los trae el salón.
    mesa.estado = actualizada?.estado ?? estado;
    mesa.estado_desde = actualizada?.estado_desde ?? mesa.estado_desde;
    // Liberar suelta al mesero y cierra el pedido desde la mesa (SPEC-028 C6).
    if (estado === "libre") {
      mesa.mesero = null;
      mesa.pedido_habilitado = false;
    }
    if (ofrecerDeshacer) ofrecerRevertir(mesa, anterior);
  } catch {
    mesa.estado = anterior;
  } finally {
    enVuelo -= 1;
    version += 1;
  }
}

function hacerPedido(mesa) {
  // El Camino B de SPEC-004, con la mesa ya elegida.
  router.push({ name: "mesero-pedido", query: { mesa: mesa.codigo } });
}

const BOTONES_ESTADO = [
  { estado: "libre", texto: "Liberar" },
  { estado: "apartada", texto: "Apartar" },
  { estado: "ocupada", texto: "Ocupar" },
];

/** Los tres, siempre, en cualquier estado: el mesero decide (SPEC-012). */
function ponerEstado(mesa, estado) {
  if (estado === "libre" && mesa.estado !== "libre") liberar(mesa);
  else aplicar(mesa.codigo, estado);
}

/* --- Hojas ------------------------------------------------------------------ */

// Mientras una hoja está abierta la página de atrás no se desplaza con el
// dedo (en iPhone se iba el salón entero por debajo).
let bloqueada = false;
watch([codigoAbierto, pedidoHuerfano, avisosAbiertos], ([codigo, huerfano, avisos]) => {
  const abierta = !!codigo || !!huerfano || avisos;
  if (abierta && !bloqueada) bloquearScroll();
  if (!abierta && bloqueada) liberarScroll();
  bloqueada = abierta;
});

// Si la mesa abierta desaparece del salón (la desactivaron), la hoja se va.
watch(mesaAbierta, (m) => {
  if (!m && codigoAbierto.value) codigoAbierto.value = null;
});

function alTeclado(e) {
  if (e.key !== "Escape") return;
  codigoAbierto.value = null;
  pedidoHuerfano.value = null;
  avisosAbiertos.value = false;
}

let reloj = null;
let sondeo = null;
onMounted(() => {
  cargar();
  // Solo mueve el "hace X min" de las fichas; no dispara ninguna acción.
  reloj = setInterval(() => (ahora.value = Date.now()), 30000);
  // Lo que cambian los demás meseros llega solo; los llamados nuevos llegan
  // antes, por el aviso (cada 3 s). Con la pestaña escondida no se consulta.
  sondeo = setInterval(() => {
    if (!document.hidden) cargar();
  }, 8000);
  document.addEventListener("visibilitychange", alVolver);
  document.addEventListener("keydown", alTeclado);
  window.addEventListener("menuflow:llamado-nuevo", cargar);
  window.addEventListener("menuflow:salon-cambio", cargar);
  window.addEventListener("menuflow:llamado", alCambiarLlamado);
});
onUnmounted(() => {
  clearInterval(reloj);
  clearInterval(sondeo);
  clearTimeout(temporizadorRevertir);
  document.removeEventListener("visibilitychange", alVolver);
  document.removeEventListener("keydown", alTeclado);
  window.removeEventListener("menuflow:llamado-nuevo", cargar);
  window.removeEventListener("menuflow:salon-cambio", cargar);
  window.removeEventListener("menuflow:llamado", alCambiarLlamado);
  if (bloqueada) liberarScroll();
});
</script>

<template>
  <MarcoInterno titulo="Salón" ancho="max-w-[1400px]">
    <template #acciones>
      <!-- La tarjeta de avisos es grande: en la cabecera va solo su botón,
           y la tarjeta se abre en una hoja. -->
      <button
        @click="avisosAbiertos = true"
        aria-label="Avisos en este teléfono" title="Avisos en este teléfono"
        class="pulsa grid size-11 cursor-pointer place-items-center rounded-full bg-black/5 text-panel-marca"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="6" y="2.5" width="12" height="19" rx="2.5" />
          <path d="M10.5 18.5h3" />
        </svg>
      </button>
      <NotificacionesBurbuja />
    </template>

    <!-- Cabecera translúcida: resumen y filtro por zona se quedan a mano
         mientras el salón pasa por debajo. Va pegada justo bajo la barra del
         marco (≈69 px: 44 del botón + 24 de relleno + 1 de borde). -->
    <div class="vidrio sticky top-[68px] z-30 -mx-5 -mt-3 mb-5 border-b border-black/6 px-5 pt-3 pb-3">
      <div class="flex flex-wrap gap-2" aria-label="Resumen del salón">
        <span
          v-for="r in resumen" :key="r.estado"
          class="inline-flex min-h-8 items-center gap-2 rounded-full bg-white px-3 text-[13px] font-bold text-panel-tinta ring-1 ring-black/7"
        >
          <span class="size-2.5 rounded-full" :class="estilo(r.estado).punto"></span>
          {{ r.texto }}
        </span>
      </div>

      <!-- Filtro segmentado. Si las zonas no caben se desplaza de lado DENTRO
           de sí mismo: la página nunca. -->
      <div
        v-if="zonas.length > 1"
        class="segmentado mt-3 flex gap-1 overflow-x-auto rounded-[14px] bg-black/6 p-1"
        role="tablist" aria-label="Zonas"
      >
        <button
          v-for="f in filtros" :key="f.id"
          role="tab" :aria-selected="filtro === f.id"
          @click="filtro = f.id"
          class="pulsa min-h-11 flex-none cursor-pointer rounded-[10px] px-3.5 text-[14px] font-bold whitespace-nowrap text-panel-tinta"
          :class="filtro === f.id ? 'bg-white shadow-[0_1px_3px_rgba(0,0,0,.12)]' : 'bg-transparent'"
        >{{ f.nombre }} <span class="font-semibold opacity-55">{{ f.n }}</span></button>
      </div>
    </div>

    <p v-if="cargando" class="py-14 text-center text-panel-tinta/50">Cargando el salón…</p>

    <p
      v-else-if="mesas.length === 0"
      class="rounded-3xl border-2 border-dashed border-black/10 py-14 text-center text-[14px] font-medium text-panel-tinta/45"
    >
      No hay mesas configuradas todavía.
    </p>

    <div v-else class="flex flex-col gap-7">
      <!-- Llamados: lo urgente primero, encima de todas las zonas (y de todo
           filtro: una mesa de otra zona que llama también hay que verla). -->
      <TransitionGroup
        v-if="llamados.length" tag="section" name="aviso"
        aria-label="Mesas que llaman" class="flex flex-col gap-2"
      >
        <div
          v-for="m in llamados" :key="m.llamado.id"
          class="flex flex-wrap items-center gap-3 rounded-[18px] bg-white p-3.5 sm:gap-3.5 sm:px-4"
          :class="esperando(m.llamado)
            ? 'shadow-[0_0_0_2px_#B00020,0_8px_24px_rgba(176,0,32,.12)]'
            : 'shadow-[0_0_0_1.5px_#047857]'"
        >
          <span
            class="grid size-10 flex-none place-items-center rounded-xl text-white"
            :class="esperando(m.llamado) ? 'bg-alerta' : 'bg-emerald-700'" aria-hidden="true"
          >
            <svg v-if="!esperando(m.llamado)" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h15M13 6l6 6-6 6" /></svg>
            <svg v-else-if="m.llamado.motivo === 'cuenta'" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
            <svg v-else width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
          </span>
          <span class="min-w-0 flex-1 basis-40">
            <span class="block text-[17px] leading-tight font-extrabold text-panel-tinta">{{ tituloLlamado(m) }}</span>
            <span class="mt-0.5 block text-[14px] text-panel-tinta/65">{{ detalleLlamado(m) }}</span>
          </span>
          <button
            v-if="puedeAtender && esperando(m.llamado)"
            @click="responder(m, irEnCamino)"
            class="pulsa min-h-11 w-full flex-none cursor-pointer rounded-xl bg-alerta px-5 font-extrabold text-white sm:w-auto"
          >Voy en camino</button>
          <button
            v-else-if="puedeAtender && loLlevoYo(m)"
            @click="responder(m, cerrarLlamado)"
            class="pulsa min-h-11 w-full flex-none cursor-pointer rounded-xl bg-panel-marca px-5 font-extrabold text-white sm:w-auto"
          >Ya los atendí</button>
        </div>
      </TransitionGroup>

      <section v-for="z in zonasVisibles" :key="z.id" :aria-label="z.nombre">
        <div class="mx-0.5 mb-2.5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 class="text-[22px] leading-tight font-extrabold tracking-[-0.01em] text-panel-tinta">{{ z.nombre }}</h2>
          <span class="text-[14px] font-semibold text-panel-tinta/55">
            {{ libresDe(z) }} {{ libresDe(z) === 1 ? "libre" : "libres" }} de {{ z.mesas.length }}
          </span>
        </div>

        <p v-if="!z.mesas.length" class="rounded-2xl border border-dashed border-black/12 px-4 py-5 text-[14px] text-panel-tinta/45">
          Esta zona no tiene mesas activas.
        </p>

        <div v-else class="rejilla">
          <button
            v-for="m in z.mesas" :key="m.codigo"
            @click="codigoAbierto = m.codigo"
            :aria-label="descripcionDe(m)"
            class="ficha pulsa cursor-pointer"
            :class="[estilo(estadoVisible(m)).ficha, { llama: estadoVisible(m) === 'llamando' }]"
          >
            <span class="max-w-full text-[20px] leading-[1.1] font-extrabold tracking-[-0.01em] break-words">{{ nombreCorto(m.nombre) }}</span>
            <span class="inline-flex items-center gap-1.5 text-[13px] leading-tight font-extrabold">
              <span class="size-2 flex-none rounded-full" :class="estilo(estadoVisible(m)).punto"></span>
              {{ estilo(estadoVisible(m)).etiqueta }}
            </span>
            <!-- De quién es la mesa: se lee al pasar, sin abrirla -->
            <span v-if="m.mesero" class="flex max-w-full items-center gap-1 text-[13px] leading-tight font-bold">
              <svg class="flex-none" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4" /><path d="M4.5 20.5c1-4 4-6 7.5-6s6.5 2 7.5 6" /></svg>
              <span class="truncate">{{ soyYo(m.mesero) ? "Tú" : m.mesero.nombre }}</span>
            </span>
            <!-- Mesa habilitada: lo dice con palabras; el borde solo la acompaña -->
            <span
              v-if="m.pedido_habilitado"
              class="max-w-full rounded-full px-2 py-[3px] text-[12px] leading-tight font-extrabold ring-[1.5px] ring-current ring-inset"
            >Puede pedir</span>
            <span v-if="pieDe(m)" class="mt-auto text-[12px] font-semibold opacity-70">{{ pieDe(m) }}</span>
          </button>
        </div>
      </section>

      <!-- ===== Zona de domicilios (SPEC-012) =====
           Aparte de las mesas, porque no ocupan ninguna. Es una LISTA que
           crece, no una rejilla de puestos fijos: un viernes con 30 domicilios
           no debería quedarse sin dónde ponerlos. -->
      <section v-if="domicilios.length" aria-label="Domicilios">
        <div class="mx-0.5 mb-2.5 flex items-center gap-2.5">
          <h2 class="text-[22px] leading-tight font-extrabold tracking-[-0.01em] text-panel-tinta">Domicilios</h2>
          <span class="rounded-full bg-panel-marca px-2.5 py-0.5 text-[12px] font-bold text-white">
            {{ domicilios.length }}
          </span>
        </div>

        <!-- `grid-cols-1` explicito: sin el, la columna implicita se dimensiona al
             contenido y la tarjeta media 449px en una pantalla de 375 (SPEC-022 A1) -->
        <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          <article
            v-for="d in domicilios" :key="d.pedido_id"
            class="rounded-2xl p-4"
            :class="d.cobrada ? 'bg-emerald-50 ring-1 ring-emerald-300' : 'bg-white ring-1 ring-black/8'"
          >
            <div class="flex items-start justify-between gap-3">
              <div class="min-w-0">
                <strong class="line-clamp-2 block text-[16px] leading-snug font-bold text-panel-tinta">
                  {{ d.cliente || "Sin nombre" }}
                </strong>
                <p class="mt-0.5 text-[12px] font-semibold text-panel-tinta/50">
                  Pedido #{{ d.pedido_id }} · hace {{ minutosDeDomicilio(d.creado) }} min
                </p>
              </div>
              <span class="shrink-0 text-[16px] font-bold text-panel-marca">
                {{ moneda.format(d.total) }}
              </span>
            </div>

            <!-- Cobrado y entregado son independientes: quien reparte necesita
                 saber de un vistazo si este ya está pago o si cobra al llegar. -->
            <p
              class="mt-2.5 inline-block rounded-full px-3 py-1 text-[11px] font-bold tracking-[0.08em] uppercase"
              :class="d.cobrada ? 'bg-emerald-600 text-white' : 'bg-amber-100 text-amber-900'"
            >
              {{ d.cobrada ? "Pagado" : "Cobrar al entregar" }}
            </p>

            <div class="mt-3.5 flex gap-2">
              <button
                v-if="!d.cobrada && puedeCobrar"
                @click="router.push({ name: 'mesero-cuentas' })"
                class="pulsa min-h-12 flex-1 cursor-pointer rounded-xl bg-black/5 text-[14px] font-bold text-panel-marca"
              >Cobrar</button>
              <button
                @click="entregar(d)"
                class="pulsa min-h-12 flex-1 cursor-pointer rounded-xl bg-panel-marca text-[14px] font-bold text-white"
              >Marcar entregado</button>
            </div>
          </article>
        </div>
      </section>
    </div>

    <!-- ===== Hoja de la mesa: sube desde abajo y se va por el mismo camino =====
         Tres botones de estado, siempre los tres, en cualquier estado: el
         mesero decide, el sistema no le cierra puertas. -->
    <Transition name="velo">
      <div v-if="mesaAbierta" class="fixed inset-0 z-50 bg-[rgba(20,24,20,.32)]" @click="codigoAbierto = null"></div>
    </Transition>
    <Transition name="hoja">
      <div
        v-if="mesaAbierta"
        role="dialog" aria-modal="true" :aria-label="mesaAbierta.nombre"
        class="fixed inset-x-0 bottom-0 z-50 mx-auto max-h-[90dvh] w-full max-w-[520px] overflow-y-auto rounded-t-3xl bg-white px-5 pt-2.5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-[0_-10px_40px_rgba(0,0,0,.18)]"
      >
        <div class="mx-auto mb-3.5 h-[5px] w-10 rounded-full bg-black/15" aria-hidden="true"></div>

        <div class="mb-1 flex items-center gap-3">
          <h2 class="min-w-0 flex-1 text-[26px] leading-tight font-extrabold tracking-[-0.02em] text-panel-tinta">
            {{ mesaAbierta.nombre }}
          </h2>
          <span
            class="inline-flex flex-none items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-extrabold"
            :class="estilo(estadoVisible(mesaAbierta)).ficha"
          >
            <span class="size-2 rounded-full" :class="estilo(estadoVisible(mesaAbierta)).punto"></span>
            {{ estilo(estadoVisible(mesaAbierta)).etiqueta }}
          </span>
        </div>
        <p class="mb-4 text-[15px] text-panel-tinta/65">
          {{ mesaAbierta.zona_nombre }}
          <template v-if="mesaAbierta.estado !== 'libre' && tiempoLegible(mesaAbierta.estado_desde)">
            · hace {{ tiempoLegible(mesaAbierta.estado_desde) }}
          </template>
          <template v-if="mesaAbierta.cuenta_total > 0"> · va {{ moneda.format(mesaAbierta.cuenta_total) }}</template>
        </p>

        <!-- De quién es la mesa y, si es de otro, cómo pasarla a mi nombre -->
        <div class="mb-3 flex min-h-[52px] flex-wrap items-center gap-x-3 gap-y-1 rounded-[14px] bg-black/4 py-1 pr-1 pl-4">
          <span class="min-w-0 flex-1 basis-36 py-1.5 text-[15px] leading-snug font-bold text-panel-tinta">
            <template v-if="!mesaAbierta.mesero">Todavía sin mesero</template>
            <template v-else-if="soyYo(mesaAbierta.mesero)">La atiendes tú</template>
            <template v-else>La atiende {{ mesaAbierta.mesero.nombre }}</template>
          </span>
          <button
            v-if="puedePedidos && mesaAbierta.mesero && !soyYo(mesaAbierta.mesero)"
            @click="tomar(mesaAbierta)"
            class="pulsa min-h-11 flex-none cursor-pointer rounded-[11px] bg-white px-4 text-[14px] font-extrabold text-panel-marca shadow-[0_1px_3px_rgba(0,0,0,.14)]"
          >Tomar esta mesa</button>
        </div>

        <!-- El llamado de la mesa, si lo hay: responderlo es un toque -->
        <div
          v-if="mesaAbierta.llamado"
          class="mb-3 rounded-2xl p-3.5 ring-2"
          :class="esperando(mesaAbierta.llamado) ? 'bg-alerta/6 ring-alerta' : 'bg-emerald-50 ring-emerald-700'"
        >
          <span
            class="block text-[17px] leading-tight font-extrabold"
            :class="esperando(mesaAbierta.llamado) ? 'text-alerta' : 'text-emerald-900'"
          >{{ tituloLlamado(mesaAbierta) }}</span>
          <span class="mt-0.5 block text-[14px] text-panel-tinta/70 first-letter:uppercase">
            {{ paraQuien(mesaAbierta) }} · {{ haceCuanto(mesaAbierta.llamado.creado) }}
          </span>
          <div
            v-if="puedeAtender && (esperando(mesaAbierta.llamado) || loLlevoYo(mesaAbierta))"
            class="mt-3 flex flex-wrap gap-2"
          >
            <button
              v-if="esperando(mesaAbierta.llamado)"
              @click="responder(mesaAbierta, irEnCamino)"
              class="pulsa min-h-12 flex-1 basis-36 cursor-pointer rounded-xl bg-alerta px-4 text-[15px] font-extrabold text-white"
            >Voy en camino</button>
            <button
              @click="responder(mesaAbierta, cerrarLlamado)"
              class="pulsa min-h-12 flex-1 basis-36 cursor-pointer rounded-xl px-4 text-[15px] font-extrabold"
              :class="esperando(mesaAbierta.llamado) ? 'bg-white text-panel-tinta ring-1 ring-black/15' : 'bg-panel-marca text-white'"
            >Ya los atendí</button>
          </div>
        </div>

        <!-- Pedido directo (SPEC-028 §C): solo si el local lo tiene encendido -->
        <div v-if="pedidoDirecto && puedePedidos" class="mb-3">
          <button
            v-if="!mesaAbierta.pedido_habilitado"
            @click="cambiarPedidoDirecto(mesaAbierta, true)"
            class="pulsa min-h-[56px] w-full cursor-pointer rounded-[14px] bg-emerald-50 px-4 py-2.5 text-[16px] leading-tight font-extrabold text-panel-marca ring-2 ring-panel-marca ring-inset"
          >Habilitar mesa para hacer pedido automático</button>
          <div v-else class="rounded-2xl bg-emerald-50 p-3.5 ring-1 ring-emerald-700/40">
            <p role="status" class="text-[15px] leading-snug font-extrabold text-emerald-900">Esta mesa puede pedir desde su celular</p>
            <p class="mt-0.5 text-[14px] leading-snug text-panel-tinta/75">
              El pedido llega directo a cocina y te avisamos. Se cierra solo al cobrar o liberar la mesa.
            </p>
            <button
              @click="cambiarPedidoDirecto(mesaAbierta, false)"
              class="pulsa mt-3 min-h-11 w-full cursor-pointer rounded-xl bg-white px-4 text-[15px] font-extrabold text-panel-tinta ring-1 ring-black/15"
            >Quitar pedido automático</button>
          </div>
        </div>

        <div v-if="puedeCambiar" class="mb-2.5 grid grid-cols-3 gap-2">
          <button
            v-for="b in BOTONES_ESTADO" :key="b.estado"
            @click="ponerEstado(mesaAbierta, b.estado)"
            :aria-pressed="mesaAbierta.estado === b.estado"
            class="pulsa min-h-[50px] cursor-pointer rounded-[14px] font-extrabold"
            :class="mesaAbierta.estado === b.estado ? 'bg-panel-tinta text-white' : 'bg-black/5 text-panel-tinta'"
          >{{ b.texto }}</button>
        </div>

        <div class="grid gap-2">
          <button
            v-if="mesaAbierta.cuenta_id && puedeVerCuentas"
            @click="router.push({ name: 'mesero-cuentas' })"
            class="pulsa min-h-[50px] cursor-pointer rounded-[14px] bg-panel-marca text-[16px] font-extrabold text-white"
          >{{ puedeCobrar ? "Cobrar" : "Ver cuenta" }} {{ moneda.format(mesaAbierta.cuenta_total) }}</button>

          <button
            @click="hacerPedido(mesaAbierta)"
            class="pulsa min-h-[50px] cursor-pointer rounded-[14px] text-[16px] font-extrabold"
            :class="mesaAbierta.cuenta_id ? 'bg-black/5 text-panel-marca' : 'bg-panel-marca text-white'"
          >Hacer pedido</button>

          <button
            @click="codigoAbierto = null"
            class="min-h-11 cursor-pointer text-[15px] font-semibold text-panel-tinta/55"
          >Cerrar</button>
        </div>
      </div>
    </Transition>

    <!-- La mesa YA quedó libre; esto no bloquea nada, solo evita que el
         pedido se quede apuntando a una mesa donde ahora hay otra gente
         (SPEC-011). "Se queda" es un toque. -->
    <Transition name="velo">
      <div v-if="pedidoHuerfano" class="fixed inset-0 z-50 bg-[rgba(20,24,20,.32)]" @click="pedidoHuerfano = null"></div>
    </Transition>
    <Transition name="hoja">
      <div
        v-if="pedidoHuerfano"
        role="dialog" aria-modal="true" :aria-label="`${pedidoHuerfano.mesa.nombre} quedó libre`"
        class="fixed inset-x-0 bottom-0 z-50 mx-auto max-h-[90dvh] w-full max-w-[520px] overflow-y-auto rounded-t-3xl bg-white px-5 pt-2.5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-[0_-10px_40px_rgba(0,0,0,.18)]"
      >
        <div class="mx-auto mb-3.5 h-[5px] w-10 rounded-full bg-black/15" aria-hidden="true"></div>
        <h2 class="text-[24px] leading-tight font-extrabold tracking-[-0.02em] text-panel-tinta">
          {{ pedidoHuerfano.mesa.nombre }} quedó libre
        </h2>
        <p class="mt-1.5 text-[15px] leading-snug text-panel-tinta/65">
          {{ pedidoHuerfano.pedidos.length === 1
            ? "Todavía hay un pedido en cocina para esa mesa."
            : `Todavía hay ${pedidoHuerfano.pedidos.length} pedidos en cocina para esa mesa.` }}
          ¿A dónde va?
        </p>

        <div v-for="p in pedidoHuerfano.pedidos" :key="p.id" class="mt-4 border-t border-black/8 pt-4">
          <p class="mb-2.5 text-[14px] font-semibold text-panel-tinta/60">
            Pedido #{{ p.id }} — {{ p.detalles.length }}
            {{ p.detalles.length === 1 ? "plato" : "platos" }}
          </p>
          <div class="grid grid-cols-1 gap-2">
            <button
              @click="reubicar(p, { esDomicilio: true })"
              class="pulsa min-h-[50px] cursor-pointer rounded-[14px] bg-panel-marca text-[15px] font-extrabold text-white"
            >Pásalo a domicilio</button>
            <select
              @change="reubicar(p, { mesa: $event.target.value })"
              class="min-h-[50px] cursor-pointer rounded-[14px] border-0 bg-black/5 px-4 text-[15px] font-bold text-panel-marca"
            >
              <option value="">Muévelo a otra mesa…</option>
              <optgroup v-for="z in zonas" :key="z.id" :label="z.nombre">
                <option
                  v-for="m in z.mesas.filter((x) => x.codigo !== pedidoHuerfano.mesa.codigo)"
                  :key="m.codigo" :value="m.codigo"
                >{{ m.nombre }}</option>
              </optgroup>
            </select>
          </div>
        </div>

        <button
          @click="pedidoHuerfano = null"
          class="mt-4 min-h-11 w-full cursor-pointer text-[15px] font-semibold text-panel-tinta/55"
        >Se queda donde está</button>
      </div>
    </Transition>

    <!-- Avisos en este teléfono (SPEC-027 §5) -->
    <Transition name="velo">
      <div v-if="avisosAbiertos" class="fixed inset-0 z-50 bg-[rgba(20,24,20,.32)]" @click="avisosAbiertos = false"></div>
    </Transition>
    <Transition name="hoja">
      <div
        v-if="avisosAbiertos"
        role="dialog" aria-modal="true" aria-label="Avisos en este teléfono"
        class="fixed inset-x-0 bottom-0 z-50 mx-auto max-h-[90dvh] w-full max-w-[520px] overflow-y-auto rounded-t-3xl bg-panel px-4 pt-2.5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-[0_-10px_40px_rgba(0,0,0,.18)]"
      >
        <div class="mx-auto mb-3.5 h-[5px] w-10 rounded-full bg-black/15" aria-hidden="true"></div>
        <AvisosTelefono />
        <button
          @click="avisosAbiertos = false"
          class="mt-2 min-h-11 w-full cursor-pointer text-[15px] font-semibold text-panel-tinta/55"
        >Cerrar</button>
      </div>
    </Transition>

    <!-- Deshacer, 5 s. No hay diálogo de confirmación a propósito: se actúa
         primero y se ofrece volver atrás (SPEC-012). A lo ancho abajo en el
         teléfono, donde está el pulgar; a la derecha desde tablet. -->
    <Transition name="hoja">
      <div
        v-if="revertir"
        role="status"
        class="fixed inset-x-4 bottom-[calc(1rem+env(safe-area-inset-bottom))] z-50 flex items-center gap-3 rounded-2xl bg-panel-tinta px-4 py-3 text-white shadow-lg sm:inset-x-auto sm:right-4"
      >
        <span class="min-w-0 flex-1 truncate text-[14px] font-semibold">{{ revertir.nombre }} actualizada</span>
        <button
          @click="aplicarReversion"
          class="pulsa min-h-11 flex-none cursor-pointer rounded-full bg-white/15 px-4 text-[13px] font-bold tracking-[0.06em] uppercase hover:bg-white/25"
        >Revertir</button>
      </div>
    </Transition>
  </MarcoInterno>
</template>

<style scoped>
/* Resorte amortiguado, sin rebote (SPEC-027 §7). Si el marco de Ajustes ya
   definió `--ease-resorte` en la raíz se usa ese; si no, esta misma curva. */
.hoja-enter-active,
.aviso-enter-active {
  --resorte: var(--ease-resorte, linear(0, 0.009, 0.035 2.1%, 0.141 4.4%, 0.723 12.9%, 0.938 16.7%, 1.017 20.5%, 1.043 24.6%, 1.035 29.3%, 1.007 41.5%, 0.998 51.8%, 1));
}

/* Material translúcido: el salón pasa por debajo de la cabecera. */
.vidrio {
  background: rgba(242, 242, 238, 0.78);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
}

/* Todo botón responde al presionar (SPEC-027 §7). */
.pulsa {
  transition: transform 100ms ease-out, background-color 200ms, box-shadow 200ms;
}
.pulsa:active {
  transform: scale(0.96);
}

.segmentado {
  scrollbar-width: none;
}
.segmentado::-webkit-scrollbar {
  display: none;
}

/* Fichas compactas: mínimo 104 px en teléfono (tres por fila a 360 px),
   150 px desde tablet, y en PC caben tantas como el ancho permita. */
.rejilla {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 8px;
}
.ficha {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  min-width: 0;
  min-height: 84px;
  padding: 10px 12px;
  border-radius: 16px;
  text-align: left;
}
@media (min-width: 640px) {
  .rejilla {
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 10px;
  }
  .ficha {
    min-height: 96px;
    padding: 12px 14px;
  }
}

/* La mesa que llama late: el borde rojo respira para que se vea de reojo. */
.llama {
  animation: llama 1.6s ease-in-out infinite;
}
@keyframes llama {
  0%, 100% { box-shadow: 0 0 0 0 rgba(176, 0, 32, 0), 0 0 0 2px #b00020; }
  50% { box-shadow: 0 0 0 7px rgba(176, 0, 32, 0.16), 0 0 0 2px #b00020; }
}

/* Hoja: entra y sale por el mismo camino, desde abajo. */
.hoja-enter-active {
  transition: transform 420ms var(--resorte), opacity 200ms ease-out;
}
.hoja-leave-active {
  transition: transform 240ms ease-in, opacity 200ms ease-in;
}
.hoja-enter-from,
.hoja-leave-to {
  transform: translateY(40px);
  opacity: 0;
}
.velo-enter-active,
.velo-leave-active {
  transition: opacity 200ms ease;
}
.velo-enter-from,
.velo-leave-to {
  opacity: 0;
}

.aviso-enter-active {
  transition: transform 420ms var(--resorte), opacity 200ms ease-out;
}
.aviso-leave-active {
  transition: opacity 180ms ease-in;
}
.aviso-enter-from {
  transform: translateY(12px);
  opacity: 0;
}
.aviso-leave-to {
  opacity: 0;
}

/* Sin movimiento: fundidos cortos y el borde rojo quieto pero más grueso,
   para que la mesa que llama se siga distinguiendo. */
@media (prefers-reduced-motion: reduce) {
  .llama {
    animation: none;
    box-shadow: 0 0 0 3px #b00020;
  }
  .hoja-enter-from,
  .hoja-leave-to,
  .aviso-enter-from {
    transform: none;
  }
  .pulsa:active {
    transform: none;
  }
}

@media (prefers-reduced-transparency: reduce) {
  .vidrio {
    background: #f2f2ee;
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }
}
</style>

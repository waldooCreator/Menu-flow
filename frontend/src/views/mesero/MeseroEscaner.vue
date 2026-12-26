<script setup>
/**
 * El mesero recibe el pedido del cliente (SPEC-004, Camino A):
 * escanea el QR con la cámara, o sube una imagen de él. Solo aquí, con
 * sesión, se crea el pedido de verdad (ADR-002).
 *
 * El Camino B (armar el pedido desde cero, si el cliente no usó la app)
 * vive en /mesero/pedido.
 *
 * Escaneo con `qr-scanner` (ADR-005): librería JS con la API nativa como
 * acelerador — Safari/iOS no trae BarcodeDetector. La cámara exige contexto
 * seguro (localhost o HTTPS); si no está disponible, queda la vía de imagen.
 */

import { computed, ref, nextTick, onMounted, onUnmounted } from "vue";
import QrScanner from "qr-scanner";
import { decodificarImagen } from "../../lib/qr";
import { verificarPedido, confirmarPedido, listarMesas } from "../../api/pedidos";
import CampoMonto from "../../components/caja/CampoMonto.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import { formatearMoneda } from "../../lib/tema";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();

const estado = ref("inicio"); // inicio | camara | leyendo | resuelto | confirmando | confirmado | error
const error = ref(null);
const pedido = ref(null);
const textoQr = ref(null);
const pedidoCreado = ref(null);
const video = ref(null);
let escaner = null;

// Mesa elegida a mano: solo hace falta cuando el QR no la trae (el cliente
// entró por el enlace general, no escaneando el QR de su mesa — SPEC-001).
const mesas = ref([]);
const mesaElegida = ref("");

const moneda = { format: formatearMoneda };

const agotadosEnPedido = computed(() =>
  (pedido.value?.items ?? []).filter((item) => !item.disponible)
);
const nombresAgotados = computed(() =>
  agotadosEnPedido.value.map((item) => `«${item.nombre}»`).join(", ")
);

/**
 * Un domicilio **no tiene mesa**, y eso no es un dato que falte: es que no
 * existe. Sin distinguirlo, la pantalla pedía elegir mesa y dejaba el botón
 * de enviar deshabilitado, así que un domicilio no se podía confirmar desde
 * aquí (SPEC-019).
 */
const esDomicilio = computed(() => !!pedido.value?.es_domicilio);
const faltaMesa = computed(
  () => !esDomicilio.value && !pedido.value?.mesa_nombre && !mesaElegida.value
);

// Costo de envío (SPEC-013/025): solo domicilios, opcional — vacío es gratis.
const costoEnvio = ref(null);

onMounted(async () => {
  try {
    mesas.value = await listarMesas();
  } catch {
    // Si falla, el flujo con QR que sí trae mesa sigue funcionando igual.
  }
});

/* --- Cámara ------------------------------------------------------------ */

async function abrirCamara() {
  estado.value = "camara";
  error.value = null;
  await nextTick();
  escaner = new QrScanner(video.value, (r) => alDetectar(r.data), {
    returnDetailedScanResult: true,
    highlightScanRegion: true,
    preferredCamera: "environment",
  });
  try {
    await escaner.start();
  } catch {
    cerrarCamara();
    error.value = "No se pudo acceder a la cámara. Use la opción de subir una imagen.";
    estado.value = "error";
  }
}

function cerrarCamara() {
  if (escaner) {
    escaner.stop();
    escaner.destroy();
    escaner = null;
  }
}

function alDetectar(texto) {
  cerrarCamara();
  procesarTexto(texto);
}

onUnmounted(cerrarCamara);

/* --- Imagen ------------------------------------------------------------ */

async function alSeleccionarArchivo(evento) {
  const archivo = evento.target.files[0];
  // Se limpia ya mismo: si no, seleccionar el MISMO archivo dos veces
  // seguidas no dispara "change" y el mesero se queda sin poder reintentar.
  evento.target.value = "";
  if (!archivo) return;
  estado.value = "leyendo";
  error.value = null;

  let texto;
  try {
    // `<img>` no decodifica cualquier archivo que la cámara del teléfono
    // entregue como "foto" (HEIC de iPhone, o un archivo dañado): sin este
    // try/catch, ese rechazo quedaba sin manejar y la pantalla se congelaba
    // para siempre en "Leyendo el código…".
    texto = await decodificarImagen(archivo);
  } catch {
    error.value = "No se pudo abrir esa imagen. Pruebe con otra foto (JPG o PNG) o use la cámara.";
    estado.value = "error";
    return;
  }
  if (!texto) {
    error.value = "No se pudo leer un QR en esa imagen. Acerque más la cámara al código o pruebe con otra foto.";
    estado.value = "error";
    return;
  }
  procesarTexto(texto);
}

/* --- Común: verificar y confirmar --------------------------------------- */

async function procesarTexto(texto) {
  estado.value = "leyendo";
  try {
    pedido.value = await verificarPedido(texto);
    textoQr.value = texto;
    estado.value = "resuelto";
  } catch (e) {
    error.value = e.response?.data?.detalle
      || (e.response ? "El código no es válido." : "No se pudo revisar el código. Revise la conexión e intente de nuevo.");
    estado.value = "error";
  }
}

// La respuesta del intento anterior se perdió: el pedido pudo haber entrado.
let sinRespuesta = false;

async function confirmar() {
  if (estado.value === "confirmando") return;
  if (faltaMesa.value) {
    error.value = "Elija en qué mesa está el cliente.";
    document.getElementById("mesa")?.focus();
    return;
  }
  estado.value = "confirmando";
  error.value = null;
  try {
    const envio = esDomicilio.value ? costoEnvio.value : null;
    pedidoCreado.value = await confirmarPedido(textoQr.value, mesaElegida.value, null, envio);
    estado.value = "confirmado";
  } catch (e) {
    if (sinRespuesta && e.response?.status === 409) {
      pedidoCreado.value = { yaEstaba: true };
      estado.value = "confirmado";
      return;
    }
    sinRespuesta = !e.response;
    error.value = e.response?.data?.detalle || "Se cortó la conexión. Envíelo otra vez: si ya había llegado a cocina, no se repite.";
    // El pedido leído no se pierde: si solo falta la mesa o se cayó la red, se
    // corrige y se envía de nuevo sin volver a pedirle el teléfono al cliente.
    estado.value = !e.response || e.response.data?.falta_mesa ? "resuelto" : "error";
  }
}

function reiniciar() {
  cerrarCamara();
  estado.value = "inicio";
  error.value = null;
  pedido.value = null;
  textoQr.value = null;
  pedidoCreado.value = null;
  mesaElegida.value = "";
  costoEnvio.value = null;
  sinRespuesta = false;
}
</script>

<template>
  <MarcoInterno titulo="Recibir pedido" ancho="max-w-2xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <!-- ===== Inicio: las tres formas de tomar un pedido =====
         Escanear es lo de casi siempre: va lleno y grande. Las otras dos,
         debajo, para cuando la cámara no sirve o el cliente no usó la app. -->
    <div v-if="estado === 'inicio'" class="grid gap-3">
      <button
        @click="abrirCamara"
        class="aj-pulsa flex min-h-44 flex-col items-center justify-center gap-3 rounded-[24px] bg-panel-marca px-6 py-8 text-center text-white"
      >
        <svg viewBox="0 0 24 24" class="size-12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2M8 8h3v3H8zM13.500 8H16v3M8 13.500V16h3M13.500 13.500H16V16h-2.500z" />
        </svg>
        <span>
          <span class="block text-[22px] leading-tight font-extrabold tracking-[-0.015em]">Escanear el QR</span>
          <span class="mt-1 block text-[15px] text-white/85">Apunte al código que muestra el cliente</span>
        </span>
      </button>

      <div class="in-tarjeta divide-y divide-ajustes-separador overflow-hidden">
        <RouterLink
          :to="{ name: 'mesero-pedido' }"
          class="flex min-h-[72px] items-center gap-3.5 px-4 py-3 active:bg-ajustes-chip"
        >
          <span class="grid size-11 shrink-0 place-items-center rounded-xl bg-ajustes-suave text-panel-marca" aria-hidden="true">
            <svg viewBox="0 0 24 24" class="size-6" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14" stroke-linecap="round" /></svg>
          </span>
          <span class="min-w-0 flex-1">
            <span class="block text-[17px] leading-tight font-bold">Crear pedido</span>
            <span class="mt-0.5 block text-[14px] text-ajustes-texto-2">Si el cliente no usó la app</span>
          </span>
          <svg class="size-5 shrink-0 text-ajustes-texto-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
        </RouterLink>
        <!-- `sr-only` y no `hidden`: así también se llega con el teclado -->
        <label class="flex min-h-[72px] cursor-pointer items-center gap-3.5 px-4 py-3 focus-within:outline-3 focus-within:-outline-offset-3 focus-within:outline-panel-marca/45 active:bg-ajustes-chip">
          <span class="grid size-11 shrink-0 place-items-center rounded-xl bg-ajustes-suave text-panel-marca" aria-hidden="true">
            <svg viewBox="0 0 24 24" class="size-6" fill="none" stroke="currentColor" stroke-width="1.8">
              <rect x="3" y="3" width="18" height="18" rx="4" />
              <circle cx="8.5" cy="8.5" r="1.5" fill="currentColor" stroke="none" />
              <path d="M21 15l-5-5L5 21" stroke-linejoin="round" />
            </svg>
          </span>
          <span class="min-w-0 flex-1">
            <span class="block text-[17px] leading-tight font-bold">Subir una imagen del QR</span>
            <span class="mt-0.5 block text-[14px] text-ajustes-texto-2">Una foto o captura de pantalla</span>
          </span>
          <input type="file" accept="image/*" class="sr-only" @change="alSeleccionarArchivo" />
        </label>
      </div>
    </div>

    <!-- ===== Cámara en vivo ===== -->
    <div v-else-if="estado === 'camara'" class="text-center">
      <div class="overflow-hidden rounded-[24px] bg-black">
        <video ref="video" class="aspect-[4/5] max-h-[62dvh] w-full object-cover sm:aspect-square"></video>
      </div>
      <p class="mt-3 text-[16px] text-ajustes-texto-2">Apunte al código que muestra el cliente.</p>
      <button @click="reiniciar" class="aj-boton-suave mt-3 min-h-12 w-full sm:w-auto">Cancelar</button>
    </div>

    <!-- ===== Leyendo ===== -->
    <p v-else-if="estado === 'leyendo'" role="status" class="py-14 text-center text-[17px] text-ajustes-texto-2">Leyendo el código…</p>

    <!-- ===== Error ===== -->
    <div v-else-if="estado === 'error'" role="alert" class="in-tarjeta p-6 text-center">
      <p class="text-[17px] leading-snug font-semibold text-alerta">{{ error }}</p>
      <button @click="reiniciar" class="aj-boton mt-5 min-h-[52px] w-full sm:w-auto">Intentar de nuevo</button>
    </div>

    <!-- ===== Confirmado ===== -->
    <div v-else-if="estado === 'confirmado'" role="status" class="in-tarjeta p-7 text-center">
      <span class="mx-auto mb-4 grid size-16 place-items-center rounded-full bg-ajustes-suave text-panel-marca" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2.4">
          <path d="M20 6L9 17l-5-5" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </span>
      <p class="text-[22px] leading-tight font-extrabold tracking-[-0.015em]">{{ pedidoCreado.yaEstaba ? "El pedido ya está en cocina" : `Pedido #${pedidoCreado.pedido_id} enviado a cocina` }}</p>
      <p class="mt-1.5 text-[16px] text-ajustes-texto-2">Las estaciones ya lo tienen en su tablero.</p>
      <button @click="reiniciar" class="aj-boton mt-6 min-h-[52px] w-full">Recibir otro pedido</button>
      <RouterLink v-if="auth.puede('servicio.salon')" :to="{ name: 'mesero-salon' }" class="aj-boton-claro mt-1.5 min-h-12 w-full">Ir al salón</RouterLink>
    </div>

    <!-- ===== Pedido resuelto, pendiente de enviar ===== -->
    <div v-else class="in-tarjeta p-4 sm:p-5">
      <p v-if="pedido.ya_usado" role="alert" class="in-aviso in-aviso--mal mb-4">Este QR ya fue usado en otro pedido.</p>

      <p v-if="agotadosEnPedido.length" role="alert" class="in-aviso in-aviso--mal mb-4">
        {{ nombresAgotados }} se agotó. Pídale al cliente que elija otra cosa.
      </p>

      <template v-if="pedido.mesa_nombre">
        <p class="text-[26px] leading-tight font-extrabold tracking-[-0.02em]">{{ pedido.mesa_nombre }}</p>
        <p v-if="pedido.nombre_cliente" class="text-[16px] text-ajustes-texto-2">{{ pedido.nombre_cliente }}</p>
      </template>

      <!-- Domicilio: no hay mesa que elegir, hay una dirección a la que llegar -->
      <div v-else-if="esDomicilio" class="rounded-2xl bg-ajustes-chip p-4">
        <p class="text-[14px] font-semibold text-ajustes-texto-2">Domicilio</p>
        <p class="mt-0.5 text-[20px] leading-tight font-extrabold tracking-[-0.01em]">{{ pedido.nombre_cliente || "Sin nombre" }}</p>
        <p v-if="pedido.telefono" class="mt-1 text-[16px]">{{ pedido.telefono }}</p>
        <p v-if="pedido.direccion" class="mt-0.5 text-[16px] leading-snug">{{ pedido.direccion }}</p>

        <!-- Costo de envío (SPEC-013/025): opcional, se suma al total al confirmar -->
        <label for="costo-envio" class="in-etiqueta mt-3.5">Costo del envío (opcional)</label>
        <CampoMonto id="costo-envio" v-model="costoEnvio" class="bg-white" />
      </div>

      <!-- El QR no trae mesa: el mesero la indica — él está ahí y sabe dónde
           está sentado el cliente -->
      <div v-else class="rounded-2xl bg-amber-50 p-4">
        <label for="mesa" class="block text-[17px] leading-tight font-bold text-amber-950">¿En qué mesa está el cliente?</label>
        <p class="mt-1 mb-2.5 text-[14px] leading-snug text-amber-900">
          Este código no trae la mesa porque el cliente no escaneó el QR de su mesa.
        </p>
        <select id="mesa" v-model="mesaElegida" class="aj-campo min-h-12 bg-white font-semibold" @change="error = null">
          <option value="">Elija la mesa…</option>
          <option v-for="m in mesas" :key="m.codigo" :value="m.codigo">{{ m.nombre }}</option>
        </select>
        <p v-if="pedido.nombre_cliente" class="mt-2 text-[15px] text-amber-950">Cliente: {{ pedido.nombre_cliente }}</p>
      </div>

      <!-- Ya le hemos vendido a ese teléfono (SPEC-019).
           Se muestra ANTES de confirmar a propósito: es lo que convierte un
           dígito mal escrito en un error visible, en vez de un cliente
           duplicado en silencio. Y es donde aparecen sus observaciones, que
           es lo único que las hace útiles al tomar el pedido. -->
      <div v-if="pedido.cliente_conocido" class="mt-3 rounded-2xl bg-emerald-50 p-4 text-emerald-950">
        <p class="text-[14px] font-semibold text-emerald-800">Cliente conocido</p>
        <p class="mt-0.5 text-[16px] font-bold">
          {{ pedido.cliente_conocido.nombre }},
          <span class="font-normal">
            {{ pedido.cliente_conocido.compras }}
            {{ pedido.cliente_conocido.compras === 1 ? "compra" : "compras" }}
          </span>
        </p>
        <p v-if="pedido.cliente_conocido.observaciones" class="mt-1.5 text-[15px] leading-snug font-semibold">{{ pedido.cliente_conocido.observaciones }}</p>
        <ul v-if="pedido.cliente_conocido.direcciones.length" class="mt-1.5 space-y-0.5 text-[14px] leading-snug">
          <li v-for="d in pedido.cliente_conocido.direcciones" :key="d.id">
            {{ d.direccion }}<template v-if="d.indicaciones">, {{ d.indicaciones }}</template>
          </li>
        </ul>
      </div>

      <!-- Puede ser una alergia: el mesero lo confirma con el cliente al frente. -->
      <p v-if="pedido.comentario" class="mt-4 rounded-xl bg-amber-100 px-4 py-3 text-[17px] leading-snug font-bold break-words text-amber-950">
        <span class="block text-[14px] font-semibold">El cliente dice</span>{{ pedido.comentario }}
      </p>

      <ul class="mt-2 mb-3 divide-y divide-ajustes-separador">
        <li v-for="it in pedido.items" :key="it.plato_id" class="py-3">
          <div class="flex justify-between gap-3 text-[17px] leading-snug">
            <span class="min-w-0" :class="{ 'text-ajustes-texto-2 line-through': !it.disponible }"><strong class="font-extrabold tabular-nums">{{ it.cantidad }}×</strong> {{ it.nombre }}</span>
            <span class="shrink-0 whitespace-nowrap tabular-nums">{{ moneda.format(it.precio * it.cantidad) }}</span>
          </div>
          <p v-if="it.observacion" class="mt-0.5 text-[15px] font-semibold text-amber-800">{{ it.observacion }}</p>
          <p v-if="!it.disponible" class="mt-0.5 text-[14px] font-semibold text-alerta">Ya no está disponible</p>
        </li>
      </ul>

      <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">{{ error }}</p>

      <!-- Se queda abajo aunque el pedido sea largo: es lo que se vino a hacer -->
      <div class="sticky bottom-0 -mx-4 -mb-4 flex gap-2 rounded-b-grupo border-t border-ajustes-separador bg-white p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:-mx-5 sm:-mb-5 sm:px-5">
        <button @click="reiniciar" class="aj-boton-suave min-h-14 flex-1">Cancelar</button>
        <button
          @click="confirmar"
          :disabled="estado === 'confirmando' || pedido.ya_usado || agotadosEnPedido.length > 0"
          class="aj-boton min-h-14 flex-[2] text-[17px]"
        >{{ estado === "confirmando" ? "Enviando…" : "Enviar a cocina" }}</button>
      </div>
    </div>
  </MarcoInterno>
</template>

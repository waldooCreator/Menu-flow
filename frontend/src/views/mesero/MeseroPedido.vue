<script setup>
/**
 * Camino B del mesero (SPEC-004): armar el pedido desde cero, con el mismo
 * menú que ve el cliente, cuando el cliente no usó la app.
 *
 * No necesita QR: al enviar, se firma el pedido con la mesa elegida y se
 * confirma en el mismo paso — la garantía de ADR-002 se mantiene, porque
 * quien confirma sigue siendo el mesero autenticado.
 *
 * Lo que se va armando se guarda en este aparato (`lib/pedidoAMedias`): tocar
 * «Atrás», recargar o que se venza la sesión con doce platos anotados obligaba
 * a volver a la mesa a preguntarlo todo.
 */

import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { listarCategorias, listarPlatos, listarObservacionesRapidas } from "../../api/menu";
import { firmarPedido, confirmarPedido, listarMesas } from "../../api/pedidos";
import { listarCajas } from "../../api/caja";
import { useAuthStore } from "../../stores/auth";
import HojaInterna from "../../components/HojaInterna.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import NotificacionesBurbuja from "../../components/NotificacionesBurbuja.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";
import { borrarAMedias, guardarAMedias, leerAMedias } from "../../lib/pedidoAMedias";
import { formatearMoneda } from "../../lib/tema";
import { esPromocion, resumenComponentes } from "../../lib/promociones";

const categorias = ref([]);
const platos = ref([]);
const observacionesRapidas = ref([]);
const mesas = ref([]);
const cargando = ref(true);
const errorCarga = ref(false);

// Si se llega desde el salón (SPEC-012), la mesa viene ya elegida en la URL
// y el mesero no tiene que buscarla en la lista otra vez.
const route = useRoute();
const mesaElegida = ref(route.query.mesa || "");
const nombreCliente = ref("");
const items = ref([]); // { plato, cantidad, observaciones: [], nota }
const panelAbierto = ref(false);
const enviando = ref(false);
const error = ref(null);
const pedidoCreado = ref(null);

// "Cobrar al finalizar" (SPEC-004): el atajo de mostrador. Solo para quien
// tiene `caja.cobrar` (SPEC-027 §2) — las cajas también las lee quien toma
// pedidos, así que tenerlas ya no basta — y solo si hay alguna caja.
const auth = useAuthStore();
const cajas = ref([]);
const cobrarAlFinalizar = ref(false);
const medioPagoElegido = ref(null);
const puedeCobrar = computed(() => auth.puede("caja.cobrar") && cajas.value.length > 0);

const moneda = { format: formatearMoneda };

// SPEC-023: las promos vigentes también se venden desde aquí, de primeras,
// con la misma vigencia que ve el cliente (la API ya las filtra).
const promociones = computed(() => platos.value.filter(esPromocion));

const platosPorCategoria = computed(() => {
  const mapa = new Map(categorias.value.map((c) => [c.id, []]));
  for (const p of platos.value) {
    if (mapa.has(p.categoria_id)) mapa.get(p.categoria_id).push(p);
  }
  return mapa;
});

const totalUnidades = computed(() => items.value.reduce((n, i) => n + i.cantidad, 0));
const totalPrecio = computed(() =>
  items.value.reduce((t, i) => t + i.plato.precio * i.cantidad, 0)
);
const agotadosEnPedido = computed(() => items.value.filter((item) => !item.plato.disponible));

function cantidadDe(platoId) {
  return items.value.find((i) => i.plato.id === platoId)?.cantidad ?? 0;
}

function agregar(plato) {
  const it = items.value.find((i) => i.plato.id === plato.id);
  if (it) it.cantidad += 1;
  else items.value.push({ plato, cantidad: 1, observaciones: [], nota: "" });
}

function quitar(platoId) {
  const it = items.value.find((i) => i.plato.id === platoId);
  if (!it) return;
  it.cantidad -= 1;
  if (it.cantidad <= 0) items.value = items.value.filter((i) => i.plato.id !== platoId);
}

function alternarObservacion(platoId, texto) {
  const it = items.value.find((i) => i.plato.id === platoId);
  if (!it) return;
  const idx = it.observaciones.indexOf(texto);
  if (idx === -1) it.observaciones.push(texto);
  else it.observaciones.splice(idx, 1);
}

function irACategoria(id) {
  const quieto = matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(`mp-cat-${id}`)?.scrollIntoView({ behavior: quieto ? "auto" : "smooth", block: "start" });
}

const nombreMesa = computed(() => mesas.value.find((m) => m.codigo === mesaElegida.value)?.nombre ?? "");

/* --- Pedido a medias ------------------------------------------------------- */

const recuperado = ref(false);

function recuperar() {
  const guardado = leerAMedias(auth.usuario, route.query.mesa || null);
  if (!guardado) return;
  const porId = new Map(platos.value.map((p) => [p.id, p]));
  const lista = guardado.items.filter((i) => porId.has(i.plato)).map((i) => ({ ...i, plato: porId.get(i.plato) }));
  if (!lista.length) return;
  items.value = lista;
  nombreCliente.value = guardado.cliente;
  if (!mesaElegida.value) mesaElegida.value = guardado.mesa;
  recuperado.value = true;
}

function empezarDeCero() {
  borrarAMedias(auth.usuario, mesaElegida.value);
  items.value = [];
  nombreCliente.value = "";
  recuperado.value = false;
}

watch([items, mesaElegida, nombreCliente], (_ahora, [, mesaDeAntes]) => {
  if (cargando.value || pedidoCreado.value) return;
  // Se cambió de mesa: lo anotado se va con el pedido, no queda en las dos.
  if (mesaDeAntes !== mesaElegida.value) borrarAMedias(auth.usuario, mesaDeAntes);
  if (!items.value.length) return borrarAMedias(auth.usuario, mesaElegida.value);
  guardarAMedias(auth.usuario, {
    mesa: mesaElegida.value, cliente: nombreCliente.value,
    items: items.value.map((i) => ({ ...i, plato: i.plato.id })),
  });
}, { deep: true });

/* --- Enviar ----------------------------------------------------------------- */

/**
 * El pedido firmado del último intento. Si se corta la red después de que el
 * servidor lo recibió, aquí parece que falló: enviar otra vez con una firma
 * nueva mandaba la comida dos veces a cocina. Con la misma, el servidor sabe
 * que ya lo tiene.
 */
let firmado = null; // { de, texto }

async function enviar() {
  if (enviando.value) return;
  if (!mesaElegida.value) {
    error.value = "Elija la mesa antes de enviar.";
    await nextTick();
    document.getElementById("mp-mesa-hoja")?.focus();
    return;
  }
  if (agotadosEnPedido.value.length) {
    error.value = `Quite del pedido: ${agotadosEnPedido.value.map((item) => item.plato.nombre).join(", ")}.`;
    return;
  }
  enviando.value = true;
  error.value = null;
  try {
    const arreglo = items.value.map((i) => ({
      plato_id: i.plato.id,
      cantidad: i.cantidad,
      observacion: [...i.observaciones, i.nota].filter(Boolean).join(", "),
    }));
    const de = JSON.stringify([mesaElegida.value, nombreCliente.value, arreglo]);
    const repetido = firmado?.de === de;
    if (!repetido) firmado = { de, texto: await firmarPedido(mesaElegida.value, nombreCliente.value, arreglo) };
    // Si se marcó cobrar, el medio de pago viaja en la misma llamada: el
    // pedido entra a cocina y la cuenta se cierra de una.
    const medio = cobrarAlFinalizar.value ? medioPagoElegido.value : null;
    try {
      pedidoCreado.value = await confirmarPedido(firmado.texto, "", medio);
    } catch (e) {
      if (!repetido || e.response?.status !== 409) throw e;
      pedidoCreado.value = { yaEstaba: true, conCobro: !!medio };
    }
    firmado = null;
    borrarAMedias(auth.usuario, mesaElegida.value);
  } catch (e) {
    // Con respuesta, el servidor lo rechazó: no quedó nada a medias.
    if (e.response) firmado = null;
    error.value = e.response?.data?.detalle
      || "Se cortó la conexión. Envíelo otra vez sin cambiarlo: si ya había llegado a cocina, no se repite.";
  } finally {
    enviando.value = false;
  }
}

function nuevoPedido() {
  items.value = [];
  nombreCliente.value = "";
  panelAbierto.value = false;
  pedidoCreado.value = null;
  error.value = null;
  recuperado.value = false;
}

async function cargarTodo() {
  cargando.value = true;
  errorCarga.value = false;
  try {
    const [cats, pls, obs, ms] = await Promise.all([
      listarCategorias(), listarPlatos(), listarObservacionesRapidas(), listarMesas(),
    ]);
    categorias.value = cats;
    platos.value = pls;
    observacionesRapidas.value = obs;
    mesas.value = ms;
    try {
      cajas.value = await listarCajas();
      medioPagoElegido.value = cajas.value[0]?.id ?? null;
    } catch {
      // Sin permiso de cobro: la opción no se ofrece.
      cajas.value = [];
    }
    // Una mesa que llegó por la URL pero ya no existe (desactivada) no debe
    // quedar seleccionada en fantasma: se limpia y el mesero elige.
    if (mesaElegida.value && !ms.some((m) => m.codigo === mesaElegida.value)) {
      mesaElegida.value = "";
    }
    recuperar();
  } catch {
    errorCarga.value = true;
  } finally {
    cargando.value = false;
  }
}

onMounted(cargarTodo);
</script>

<template>
  <MarcoInterno titulo="Crear pedido" ancho="max-w-6xl">
    <template #acciones><NotificacionesBurbuja /></template>

    <Esqueleto v-if="cargando" que="el menú" :piezas="8" alto="5.25rem" class="sm:grid-cols-2 xl:grid-cols-3" />

    <ErrorCarga v-else-if="errorCarga" titulo="No se pudo cargar el menú" @reintentar="cargarTodo" />

    <template v-else>
      <!-- Mesa y cliente. Una lista y no una ficha por mesa: con cuarenta
           mesas las fichas empujaban el menú dos pantallas hacia abajo. -->
      <div class="in-tarjeta grid gap-3 p-4 sm:grid-cols-2">
        <div>
          <label for="mp-mesa" class="in-etiqueta">Mesa</label>
          <select id="mp-mesa" v-model="mesaElegida" class="aj-campo min-h-12 font-bold">
            <option value="">Elija la mesa…</option>
            <option v-for="m in mesas" :key="m.codigo" :value="m.codigo">{{ m.nombre }}</option>
          </select>
        </div>
        <div>
          <label for="mp-cliente" class="in-etiqueta">Nombre del cliente (opcional)</label>
          <input id="mp-cliente" v-model="nombreCliente" type="text" maxlength="60" autocomplete="off" class="aj-campo min-h-12" />
        </div>
      </div>

      <div v-if="recuperado && items.length" role="status" class="in-aviso mt-3 flex flex-wrap items-center gap-x-4 bg-ajustes-suave py-1.5 text-panel-marca">
        <span class="min-w-0 flex-1 basis-48 py-1.5">Aquí sigue el pedido que dejó a medias.</span>
        <button @click="empezarDeCero" class="aj-pulsa -ml-2 min-h-11 rounded-xl px-2 font-bold underline decoration-panel-marca/40 underline-offset-4">Empezar de cero</button>
      </div>

      <!-- Fichas de categoría -->
      <nav class="in-vidrio sticky top-[calc(var(--marco-cabecera)+var(--avisos-llamado,0px))] z-30 -mx-4 mt-2 px-4 py-2.5 shadow-[0_1px_0_rgb(0_0_0/0.07)] sm:-mx-5 sm:px-5 lg:-mx-6 lg:px-6" aria-label="Categorías">
        <div class="-mx-4 flex gap-2 overflow-x-auto px-4 py-0.5 [scrollbar-width:none] sm:mx-0 sm:px-0.5 [&::-webkit-scrollbar]:hidden">
          <button v-if="promociones.length" @click="irACategoria('promociones')" class="aj-chip shrink-0 text-[15px] font-bold">Promociones</button>
          <button
            v-for="cat in categorias" :key="cat.id"
            @click="irACategoria(cat.id)" class="aj-chip shrink-0 text-[15px] font-bold"
          >{{ cat.nombre }}</button>
        </div>
      </nav>

      <!-- Promociones (SPEC-023) -->
      <section v-if="promociones.length" class="mt-5">
        <h2 id="mp-cat-promociones" class="in-titulo mb-2.5 scroll-mt-[calc(9rem+var(--avisos-llamado,0px))] px-1">Promociones</h2>
        <div class="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          <article v-for="p in promociones" :key="p.id" class="in-tarjeta flex items-center gap-3 p-3.5">
            <div class="min-w-0 flex-1" :class="{ 'text-ajustes-texto-2': !p.disponible }">
              <h3 class="text-[16px] leading-snug font-bold">{{ p.nombre }}</h3>
              <p class="text-[14px] leading-snug text-ajustes-texto-2">{{ resumenComponentes(p) }}</p>
              <p class="mt-0.5 text-[15px] font-semibold tabular-nums">{{ moneda.format(p.precio) }}</p>
            </div>
            <span v-if="!p.disponible" class="shrink-0 text-[14px] font-bold text-alerta">Agotada</span>
            <div v-else-if="cantidadDe(p.id) > 0" class="cantidad">
              <button @click="quitar(p.id)" :aria-label="`Quitar una ${p.nombre}`">−</button>
              <span aria-live="polite">{{ cantidadDe(p.id) }}</span>
              <button @click="agregar(p)" :aria-label="`Agregar otra ${p.nombre}`">+</button>
            </div>
            <button v-else @click="agregar(p)" :aria-label="`Agregar ${p.nombre}`" class="aj-boton-suave shrink-0 px-4">Agregar</button>
          </article>
        </div>
      </section>

      <!-- Menú -->
      <section v-for="cat in categorias" :key="cat.id" class="mt-6">
        <h2 :id="`mp-cat-${cat.id}`" class="in-titulo mb-2.5 scroll-mt-[calc(9rem+var(--avisos-llamado,0px))] px-1">{{ cat.nombre }}</h2>

        <div class="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
          <article v-for="p in platosPorCategoria.get(cat.id)" :key="p.id" class="in-tarjeta flex items-center gap-3 p-2.5 pr-3.5">
            <img
              v-if="p.foto" :src="p.foto" alt="" loading="lazy"
              class="size-16 shrink-0 rounded-xl object-cover" :class="{ 'opacity-60': !p.disponible }"
            />
            <div v-else class="grid size-16 shrink-0 place-items-center rounded-xl bg-ajustes-suave text-[24px] font-bold text-panel-marca" aria-hidden="true">
              {{ p.nombre.charAt(0) }}
            </div>
            <div class="min-w-0 flex-1" :class="{ 'text-ajustes-texto-2': !p.disponible }">
              <h3 class="line-clamp-2 text-[16px] leading-snug font-bold">{{ p.nombre }}</h3>
              <p class="mt-0.5 text-[15px] tabular-nums text-ajustes-texto-2">{{ moneda.format(p.precio) }}</p>
            </div>
            <span v-if="!p.disponible" class="shrink-0 text-[14px] font-bold text-alerta">Agotado</span>
            <div v-else-if="cantidadDe(p.id) > 0" class="cantidad">
              <button @click="quitar(p.id)" :aria-label="`Quitar uno de ${p.nombre}`">−</button>
              <span aria-live="polite">{{ cantidadDe(p.id) }}</span>
              <button @click="agregar(p)" :aria-label="`Agregar otro de ${p.nombre}`">+</button>
            </div>
            <button v-else @click="agregar(p)" :aria-label="`Agregar ${p.nombre}`" class="aj-pulsa grid size-12 shrink-0 place-items-center rounded-xl bg-ajustes-suave text-panel-marca">
              <svg viewBox="0 0 24 24" class="size-6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
            </button>
          </article>
        </div>
      </section>
      <!-- Que la barra flotante no tape el último plato -->
      <div v-if="totalUnidades > 0" class="h-20" aria-hidden="true"></div>

      <!-- Barra inferior: a lo ancho en el teléfono, donde está el pulgar -->
      <Transition name="barra">
        <button
          v-if="totalUnidades > 0 && !panelAbierto && !pedidoCreado"
          @click="panelAbierto = true"
          class="aj-pulsa fixed inset-x-4 bottom-[calc(1rem+env(safe-area-inset-bottom))] z-40 mx-auto flex min-h-[60px] max-w-md items-center gap-3 rounded-[18px] bg-panel-marca px-5 text-[17px] font-extrabold text-white shadow-[0_10px_30px_rgb(0_0_0/0.28)]"
        >
          <span class="grid h-7 min-w-7 place-items-center rounded-full bg-white px-2 text-[15px] text-panel-marca tabular-nums">{{ totalUnidades }}</span>
          Revisar pedido
          <span class="ml-auto tabular-nums">{{ moneda.format(totalPrecio) }}</span>
        </button>
      </Transition>

      <!-- Panel de revisión -->
      <HojaInterna
        :abierta="panelAbierto && !pedidoCreado" titulo="Revisar pedido" ancho="sm:max-w-[640px]"
        @cerrar="panelAbierto = false"
      >
        <template #detalle>
          <template v-if="nombreMesa">{{ nombreMesa }}<template v-if="nombreCliente"> · {{ nombreCliente }}</template></template>
          <template v-else>Falta decir de qué mesa es.</template>
        </template>

        <!-- Sin mesa el botón de enviar no servía y había que cerrar, subir,
             elegirla y volver a abrir: se elige aquí mismo. -->
        <div v-if="!route.query.mesa || !nombreMesa" class="mb-2">
          <label for="mp-mesa-hoja" class="in-etiqueta">Mesa</label>
          <select id="mp-mesa-hoja" v-model="mesaElegida" class="aj-campo min-h-12 font-bold" @change="error = null">
            <option value="">Elija la mesa…</option>
            <option v-for="m in mesas" :key="m.codigo" :value="m.codigo">{{ m.nombre }}</option>
          </select>
        </div>

        <ul class="divide-y divide-ajustes-separador">
          <li v-for="it in items" :key="it.plato.id" class="py-3.5">
            <div class="flex items-center gap-3">
              <div class="min-w-0 flex-1">
                <strong class="block text-[16px] leading-snug font-bold">{{ it.plato.nombre }}</strong>
                <span class="text-[15px] text-ajustes-texto-2 tabular-nums">{{ moneda.format(it.plato.precio * it.cantidad) }}</span>
              </div>
              <div class="cantidad">
                <button @click="quitar(it.plato.id)" :aria-label="`Quitar uno de ${it.plato.nombre}`">−</button>
                <span aria-live="polite">{{ it.cantidad }}</span>
                <button @click="agregar(it.plato)" :aria-label="`Agregar otro de ${it.plato.nombre}`">+</button>
              </div>
            </div>

            <div class="mt-2.5 flex flex-wrap gap-1.5">
              <button
                v-for="obs in (it.plato.observaciones ?? observacionesRapidas)" :key="obs.id"
                @click="alternarObservacion(it.plato.id, obs.texto)"
                :aria-pressed="it.observaciones.includes(obs.texto)" class="aj-chip"
              >{{ obs.texto }}</button>
            </div>

            <input
              v-model="it.nota" type="text" maxlength="80" :aria-label="`Otra indicación para ${it.plato.nombre}`"
              placeholder="Otra indicación" class="aj-campo mt-2"
            />
          </li>
          <li v-if="!items.length" class="py-6 text-center text-[16px] text-ajustes-texto-2">El pedido quedó vacío. Agregue platos del menú.</li>
        </ul>

        <template #pie>
          <!-- "Cobrar al finalizar" (SPEC-004): el atajo de mostrador.
               Solo aparece si este usuario tiene habilitado cobrar — y el
               servidor lo rechaza igual si lo fuerza. -->
          <template v-if="puedeCobrar">
            <label class="mb-1.5 flex min-h-11 cursor-pointer items-center gap-2.5 text-[16px] font-semibold">
              <input type="checkbox" v-model="cobrarAlFinalizar" class="size-5 cursor-pointer accent-panel-marca" />
              Cobrar de una vez
            </label>
            <div v-if="cobrarAlFinalizar" class="mb-3 grid grid-cols-3 gap-1.5" role="group" aria-label="Medio de pago">
              <button
                v-for="c in cajas" :key="c.id"
                @click="medioPagoElegido = c.id" :aria-pressed="medioPagoElegido === c.id"
                class="aj-pulsa min-h-11 rounded-xl px-1 text-[15px] leading-tight font-bold"
                :class="medioPagoElegido === c.id ? 'bg-panel-marca text-white' : 'bg-ajustes-chip'"
              >{{ c.nombre }}</button>
            </div>
          </template>

          <p v-if="agotadosEnPedido.length" role="alert" class="in-aviso in-aviso--mal mb-3">
            {{ agotadosEnPedido.map((item) => item.plato.nombre).join(", ") }} se agotó. Quítelo antes de enviar.
          </p>
          <p v-if="error" role="alert" class="in-aviso in-aviso--mal mb-3">{{ error }}</p>
          <div class="mb-2.5 flex items-baseline justify-between">
            <span class="text-[16px] font-semibold text-ajustes-texto-2">Total</span>
            <b class="text-[26px] leading-none font-extrabold tracking-[-0.02em] tabular-nums">{{ moneda.format(totalPrecio) }}</b>
          </div>
          <button
            @click="enviar" :disabled="enviando || !items.length"
            class="aj-boton min-h-14 w-full text-[17px]"
          >{{ enviando ? "Enviando…" : cobrarAlFinalizar ? "Enviar y cobrar" : "Enviar a cocina" }}</button>
        </template>
      </HojaInterna>

      <!-- Confirmado -->
      <HojaInterna
        :abierta="!!pedidoCreado" :titulo="pedidoCreado?.yaEstaba ? 'El pedido ya está en cocina' : `Pedido #${pedidoCreado?.pedido_id} enviado a cocina`" ancho="sm:max-w-sm"
        @cerrar="nuevoPedido"
      >
        <p v-if="pedidoCreado.yaEstaba" class="text-[15px] leading-snug text-ajustes-texto-2">
          Había alcanzado a llegar la primera vez, así que no se repitió.
          <template v-if="pedidoCreado.conCobro">Revise en Cuentas si quedó cobrado.</template>
        </p>
        <p v-else-if="pedidoCreado.cobrada" class="in-aviso in-aviso--bien">Quedó cobrado.</p>

        <!-- El cobro va fuera de la transacción del pedido a propósito: si
             falla, el pedido YA está en cocina y debe quedarse ahí. Se avisa
             y se cobra después desde Cuentas. -->
        <p v-else-if="pedidoCreado.aviso_cobro" role="alert" class="in-aviso in-aviso--ojo">
          El pedido entró a cocina, pero no se pudo cobrar:
          {{ pedidoCreado.aviso_cobro }} Cóbrelo desde Cuentas.
        </p>

        <RouterLink v-if="auth.puede('servicio.salon')" :to="{ name: 'mesero-salon' }" class="aj-boton mt-3 min-h-[52px] w-full">Volver al salón</RouterLink>
        <button @click="nuevoPedido" class="aj-boton-suave mt-2 min-h-[52px] w-full">Crear otro pedido</button>
        <RouterLink :to="{ name: 'mesero-escaner' }" class="aj-boton-claro mt-1 min-h-12 w-full">Recibir un pedido por QR</RouterLink>
      </HojaInterna>
    </template>
  </MarcoInterno>
</template>

<style scoped>
.cantidad {
  display: inline-flex;
  flex: none;
  align-items: center;
  border-radius: 12px;
  background: rgb(0 0 0 / 0.05);
}
.cantidad > button {
  display: grid;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  border-radius: 12px;
  font-size: 1.3125rem;
  font-weight: 700;
  color: var(--color-panel-marca);
  cursor: pointer;
  transition: transform 100ms ease-out;
}
.cantidad > button:active { transform: scale(0.92); }
.cantidad > span {
  min-width: 1.75rem;
  text-align: center;
  font-size: 1.0625rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.barra-enter-active { transition: transform 380ms var(--ease-resorte), opacity 160ms ease-out; }
.barra-leave-active { transition: transform 200ms ease-in, opacity 200ms ease-in; }
.barra-enter-from,
.barra-leave-to { transform: translateY(24px); opacity: 0; }
@media (prefers-reduced-motion: reduce) {
  .barra-enter-from,
  .barra-leave-to { transform: none; }
}
</style>

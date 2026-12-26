/**
 * Una hoja que vive en la dirección (`?ver=<nombre>`), como la de un plato
 * (SPEC-026, D11). Abrirla agrega una entrada al historial: el botón atrás —o el
 * gesto del iPhone, que no cierra diálogos por su cuenta— la cierra y deja al
 * cliente en la carta, en vez de sacarlo del sitio con el pedido a medio armar.
 */
import { computed, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { atrasEsLaPagina, consultaSinHoja } from "./enlacePlato";

export function useHojaEnDireccion(nombre) {
  const route = useRoute();
  const router = useRouter();
  const abierta = computed(() => route.query.ver === nombre);

  let cerrando = false;
  watch(abierta, () => { cerrando = false; });

  function abrir() {
    if (!abierta.value) router.push({ query: { ...consultaSinHoja(route.query), ver: nombre } });
  }

  function cerrar() {
    // Un segundo toque, o el `close` del diálogo que llega tarde, no retrocede dos veces.
    if (!abierta.value || cerrando) return;
    cerrando = true;
    if (atrasEsLaPagina(router, route)) router.back();
    else router.replace({ query: consultaSinHoja(route.query) });
  }

  return { abierta, abrir, cerrar };
}

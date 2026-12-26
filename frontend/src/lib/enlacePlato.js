/**
 * La dirección de la hoja de un plato (SPEC-026, D11): la misma página del menú (`/` o
 * `/m/<codigo>`) con `?plato=<id>`, más `&vista=3d` cuando se entra por el QR de un plato.
 * Sin rutas nuevas y sin `#`, que choca con el respaldo de Scene Viewer.
 */

/** Dirección absoluta de la hoja de un plato: para el QR y para recargar en el mismo plato. */
export function urlDelPlato(router, route, id, { vista } = {}) {
  const destino = router.resolve({
    name: route.name,
    params: route.params,
    query: { plato: id, ...(vista && { vista }) },
  });
  return new URL(destino.href, location.origin).href;
}

/** La consulta de la página sin ninguna hoja (`ver`: el carrito o «¿Qué necesita?»). */
export function consultaSinHoja(query) {
  const { plato, vista, ver, ...resto } = query;
  return resto;
}

/**
 * ¿La entrada anterior del historial es esta misma página sin la hoja? Entonces
 * atrás la cierra. El `#menu` de «Ver el menú» no cuenta: es la misma página.
 */
export function atrasEsLaPagina(router, route) {
  const sinHoja = router.resolve({
    name: route.name, params: route.params, query: consultaSinHoja(route.query),
  });
  return router.options.history.state?.back?.split("#")[0] === sinHoja.fullPath;
}

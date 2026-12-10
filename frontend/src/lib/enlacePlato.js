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

/** La consulta de la página sin la hoja: lo que queda al cerrarla. */
export function consultaSinHoja(query) {
  const { plato, vista, ...resto } = query;
  return resto;
}

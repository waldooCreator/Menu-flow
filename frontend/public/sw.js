/**
 * Service worker de MenúFlow (SPEC-027, sección 5).
 *
 * Solo hace dos cosas: mostrar los avisos que manda el servidor (Web Push) y
 * abrir la pantalla correcta cuando se tocan. NO guarda nada en caché a
 * propósito: la app depende de la API en vivo, y un caché mal hecho sirve
 * versiones viejas que nadie sabe cómo borrar.
 *
 * El servidor (backend/pedidos/push.py y llamados.py) envía un JSON así:
 *   { "titulo": "Mesa 4 · Terraza", "cuerpo": "Pide la cuenta",
 *     "url": "/mesero/salon", "etiqueta": "llamado-<codigo de mesa>" }
 *
 * Un llamado de mesa (SPEC-028 B3) es urgente: vibra más y se queda en la
 * pantalla hasta que alguien lo toque. Se reconoce por su etiqueta. Un push no
 * puede sonar sin parar; el servidor lo repite cada 30 s hasta que respondan.
 */

const ICONO = "/iconos/icono-192.png";
const INSIGNIA = "/iconos/insignia-96.png";

// Una versión nueva de este archivo entra de una vez, sin esperar a que se
// cierren todas las pestañas.
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(self.clients.claim());
});

function leerDatos(evento) {
  if (!evento.data) return {};
  try {
    return evento.data.json() ?? {};
  } catch {
    // Llegó texto plano (p. ej. una prueba desde las herramientas del navegador).
    return { cuerpo: evento.data.text() };
  }
}

/**
 * `marca` crece con cada resumen de pedidos listos. Si el que llega es más viejo
 * que el que ya se ve, se deja el que se ve (vuelto a mostrar: algo hay que
 * mostrar siempre).
 */
async function mostrar(titulo, opciones, marca) {
  if (marca) {
    opciones.data.marca = marca;
    const [visible] = await self.registration.getNotifications({ tag: opciones.tag });
    if (visible?.data?.marca > marca) {
      return self.registration.showNotification(visible.title, { ...opciones, body: visible.body, data: visible.data });
    }
  }
  return self.registration.showNotification(titulo, opciones);
}

// Las pantallas del personal: ahí sale la alerta. En la carta del cliente o en
// el inicio de sesión no.
const DEL_PERSONAL = /^\/(mesero|estacion|admin(?!\/login))(\/|$)/;

self.addEventListener("push", (evento) => {
  const datos = leerDatos(evento);
  const titulo = datos.titulo || "MenúFlow";
  const etiqueta = datos.etiqueta || "menuflow";
  const esLlamado = etiqueta.startsWith("llamado-");
  const opciones = {
    body: datos.cuerpo || "",
    icon: ICONO,
    badge: INSIGNIA,
    lang: "es",
    // Misma etiqueta por mesa: un segundo llamado reemplaza al anterior en
    // la bandeja en vez de amontonarse, y `renotify` hace que igual suene.
    tag: etiqueta,
    renotify: true,
    requireInteraction: esLlamado,
    vibrate: esLlamado ? [500, 150, 500, 150, 500, 150, 900] : [200, 100, 200],
    timestamp: Date.now(),
    data: { url: datos.url || "/mesero/salon", soloEnfocar: datos.solo_enfocar === true },
  };
  // Siempre se muestra un aviso: Chrome castiga a los sitios que reciben un
  // push y no muestran nada.
  evento.waitUntil(mostrar(titulo, opciones, datos.marca));
});

self.addEventListener("notificationclick", (evento) => {
  evento.notification.close();
  const destino = new URL(evento.notification.data?.url || "/mesero/salon", self.location.origin);

  evento.waitUntil(
    (async () => {
      const ventanas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      // Primero una ventana del sitio que ya esté en esa pantalla; si no, cualquiera del sitio.
      const mismas = ventanas.filter((v) => new URL(v.url).origin === destino.origin);
      // La alerta de listos sale en cualquier pantalla del personal: navegar le
      // borraría al mesero el pedido que estaba armando.
      const interna = evento.notification.data?.soloEnfocar
        && mismas.find((v) => DEL_PERSONAL.test(new URL(v.url).pathname));
      if (interna) {
        await interna.focus();
        return;
      }
      const ventana = mismas.find((v) => new URL(v.url).pathname === destino.pathname) || mismas[0];
      if (ventana) {
        await ventana.focus();
        if (new URL(ventana.url).pathname !== destino.pathname && "navigate" in ventana) {
          try {
            await ventana.navigate(destino.href);
          } catch {
            // `navigate` falla en ventanas que este SW no controla; se abre otra.
            await self.clients.openWindow(destino.href);
          }
        }
        return;
      }
      await self.clients.openWindow(destino.href);
    })(),
  );
});

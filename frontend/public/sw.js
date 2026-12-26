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

self.addEventListener("push", (evento) => {
  const datos = leerDatos(evento);
  const titulo = datos.titulo || "MenúFlow";
  const opciones = {
    body: datos.cuerpo || "",
    icon: ICONO,
    badge: INSIGNIA,
    lang: "es",
    // Misma etiqueta por mesa: un segundo llamado reemplaza al anterior en
    // la bandeja en vez de amontonarse, y `renotify` hace que igual suene.
    tag: datos.etiqueta || "menuflow",
    renotify: true,
    vibrate: [200, 100, 200],
    timestamp: Date.now(),
    data: { url: datos.url || "/mesero/salon" },
  };
  // Siempre se muestra un aviso: Chrome castiga a los sitios que reciben un
  // push y no muestran nada.
  evento.waitUntil(self.registration.showNotification(titulo, opciones));
});

self.addEventListener("notificationclick", (evento) => {
  evento.notification.close();
  const destino = new URL(evento.notification.data?.url || "/mesero/salon", self.location.origin);

  evento.waitUntil(
    (async () => {
      const ventanas = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      // Primero una ventana del sitio que ya esté en esa pantalla; si no, cualquiera del sitio.
      const mismas = ventanas.filter((v) => new URL(v.url).origin === destino.origin);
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

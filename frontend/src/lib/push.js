import cliente from "../api/cliente";

/**
 * Avisos Web Push al teléfono del personal (SPEC-027, sección 5).
 *
 * El navegador guarda una «suscripción» (una dirección a la que el servidor
 * puede mandar avisos) y se la pasamos al backend, que la usa cuando una
 * mesa llama al mesero. El aviso lo muestra `public/sw.js`, aunque la app
 * esté cerrada y la pantalla apagada.
 *
 * Reglas del navegador que explican el orden de las cosas:
 *  - Solo funciona en contexto seguro (HTTPS o localhost).
 *  - El permiso se pide SOLO tras un toque de la persona; pedirlo al cargar
 *    la página hace que el navegador lo bloquee para siempre.
 *  - En iPhone/iPad solo hay avisos si la app está instalada en la pantalla
 *    de inicio (iOS 16.4 o más).
 */

const RUTA_SW = "/sw.js";

let clavePublicaEnMemoria = "";

/** Registra el service worker. Se llama una vez desde main.js; nunca lanza. */
export function registrarServiceWorker() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  // Después de cargar: no compite con lo que la pantalla necesita primero.
  const registrar = () =>
    navigator.serviceWorker.register(RUTA_SW, { scope: "/" }).then(reparar, (e) => {
      console.warn("No se pudo registrar el service worker:", e);
    });
  // Al volver a la app también: el teléfono pudo pasar horas en reposo.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") reparar();
  });
  if (document.readyState === "complete") registrar();
  else window.addEventListener("load", registrar, { once: true });
}

/** ¿Este navegador puede recibir avisos ahora mismo? */
export function soportado() {
  return (
    window.isSecureContext &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

/** iPhone, iPod o iPad (el iPad moderno se presenta como Mac con pantalla táctil). */
export function esIOS() {
  const ua = navigator.userAgent || "";
  return /iPad|iPhone|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

/** ¿Se abrió desde el icono de la pantalla de inicio (app instalada)? */
export function instalada() {
  return (
    window.matchMedia?.("(display-mode: standalone)").matches ||
    window.matchMedia?.("(display-mode: fullscreen)").matches ||
    navigator.standalone === true
  );
}

/** "granted" | "denied" | "default" | "no-soportado". */
export function permiso() {
  return "Notification" in window ? Notification.permission : "no-soportado";
}

/** La clave pública VAPID (base64url) a los bytes que pide `subscribe`. */
export function base64UrlABytes(texto) {
  const relleno = "=".repeat((4 - (texto.length % 4)) % 4);
  const base64 = (texto + relleno).replace(/-/g, "+").replace(/_/g, "/");
  const binario = atob(base64);
  const bytes = new Uint8Array(binario.length);
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i);
  return bytes;
}

function mismosBytes(a, b) {
  if (!a || !b) return false;
  const x = new Uint8Array(a);
  const y = new Uint8Array(b);
  return x.length === y.length && x.every((v, i) => v === y[i]);
}

/** `{activo, clave_publica, suscripciones}` del servidor. */
export async function consultarServidor() {
  const { data } = await cliente.get("/push/clave-publica/");
  clavePublicaEnMemoria = data.clave_publica || "";
  return data;
}

async function registro() {
  // Si main.js aún no lo registró (o falló), se registra aquí.
  const existente = await navigator.serviceWorker.getRegistration("/");
  if (existente) return existente;
  await navigator.serviceWorker.register(RUTA_SW, { scope: "/" });
  return navigator.serviceWorker.ready;
}

/** La suscripción de este navegador, o null. */
export async function suscripcionActual() {
  if (!soportado()) return null;
  const reg = await navigator.serviceWorker.getRegistration("/");
  return reg ? reg.pushManager.getSubscription() : null;
}

/**
 * Todo lo que la tarjeta necesita para decidir qué mostrar.
 * `servidorActivo` es null si no se pudo preguntar al servidor.
 */
export async function estado() {
  const base = {
    soportado: soportado(),
    ios: esIOS(),
    instalada: instalada(),
    permiso: permiso(),
    servidorActivo: null,
    suscrito: false,
  };
  if (!base.soportado) return base;
  const [servidor, sub] = await Promise.allSettled([consultarServidor(), suscripcionActual()]);
  if (servidor.status === "fulfilled") base.servidorActivo = !!servidor.value.activo;
  if (sub.status === "fulfilled") base.suscrito = !!sub.value && base.permiso === "granted";
  return base;
}

/** Error con un texto ya listo para mostrar a la persona. */
export class ErrorAvisos extends Error {
  constructor(motivo, mensaje) {
    super(mensaje);
    this.motivo = motivo; // "no-soportado" | "denegado" | "sin-llaves" | "fallo"
  }
}

/**
 * Pide permiso, suscribe este navegador y se lo entrega al servidor.
 * DEBE llamarse directo desde el manejador de un toque: el permiso se pide
 * antes de cualquier `await`, si no Safari lo rechaza por no venir de la persona.
 */
export async function activar() {
  if (!soportado()) throw new ErrorAvisos("no-soportado", "Este navegador no puede recibir avisos.");

  const respuesta = await Notification.requestPermission();
  if (respuesta !== "granted") {
    throw new ErrorAvisos("denegado", "No se dio permiso para mostrar avisos.");
  }

  if (!clavePublicaEnMemoria) {
    const datos = await consultarServidor();
    if (!datos.activo) {
      throw new ErrorAvisos("sin-llaves", "El servidor todavía no tiene activados los avisos.");
    }
  }
  const clave = base64UrlABytes(clavePublicaEnMemoria);

  const reg = await registro();
  let sub = await reg.pushManager.getSubscription();
  // Si el servidor cambió de llaves, la suscripción vieja ya no sirve.
  if (sub && !mismosBytes(sub.options?.applicationServerKey, clave)) {
    await sub.unsubscribe().catch(() => {});
    sub = null;
  }
  if (!sub) {
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: clave });
  }

  await cliente.post("/push/suscribir/", sub.toJSON());
  return sub;
}

/**
 * Vuelve a dejar este teléfono registrado sin pedirle nada a la persona.
 *
 * El servicio de avisos (Google, Apple) a veces da por vencida una
 * suscripción —p. ej. al instalar la app después de activar los avisos en
 * el navegador— y el servidor la borra al recibir el 404/410. Desde ahí no
 * llega nada y nadie se entera. Si ya hay permiso, aquí se crea una
 * suscripción nueva y se entrega otra vez; sin permiso no se hace nada
 * (pedirlo exige un toque).
 */
let reparando = null;
export function reparar() {
  if (!soportado() || permiso() !== "granted") return Promise.resolve();
  reparando ??= (async () => {
    try {
      const datos = await consultarServidor();
      if (!datos.activo) return;
      clavePublicaEnMemoria = datos.clave_publica;
      const clave = base64UrlABytes(datos.clave_publica);
      const reg = await registro();
      let sub = await reg.pushManager.getSubscription();
      const muerta = sub && (!datos.suscripciones || !mismosBytes(sub.options?.applicationServerKey, clave));
      if (muerta) {
        await sub.unsubscribe().catch(() => {});
        sub = null;
      }
      // Sin suscripción en el navegador la persona no los activó (o los
      // desactivó): no se le suscribe por su cuenta.
      if (!sub && !muerta) return;
      sub ??= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: clave });
      await cliente.post("/push/suscribir/", sub.toJSON());
    } catch {
      // Sin sesión o sin red: se intenta la próxima vez que vuelva a la app.
    } finally {
      reparando = null;
    }
  })();
  return reparando;
}

/** Deja de recibir avisos en este navegador (y lo borra del servidor). */
export async function desactivar() {
  const sub = await suscripcionActual();
  if (!sub) return;
  const { endpoint } = sub;
  // Primero el navegador: aunque el servidor no conteste, aquí ya no llega nada.
  await sub.unsubscribe().catch(() => {});
  await cliente.post("/push/desuscribir/", { endpoint }).catch(() => {});
}

/**
 * Quita de la bandeja de ESTE aparato los avisos con esa etiqueta. Los de
 * llamado se quedan hasta que alguien los toque (SPEC-028 B3): si el mesero ya
 * respondió dentro de la app, no tiene que ir además a cerrarlo.
 */
export async function retirarAviso(etiqueta) {
  if (!soportado()) return;
  try {
    const reg = await navigator.serviceWorker.getRegistration("/");
    const avisos = (await reg?.getNotifications({ tag: etiqueta })) ?? [];
    avisos.forEach((a) => a.close());
  } catch {
    // Quedarse en la bandeja no estorba nada más.
  }
}

/** Aviso de prueba a mis aparatos. `{enviadas, borradas, fallidas}`. */
export async function probar() {
  try {
    const { data } = await cliente.post("/push/probar/");
    return data;
  } catch (e) {
    if (e.response?.status === 503) {
      throw new ErrorAvisos("sin-llaves", e.response.data?.detalle || "El servidor no tiene llaves de avisos.");
    }
    throw e;
  }
}

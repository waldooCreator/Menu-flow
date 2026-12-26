/**
 * Cliente HTTP único hacia la API de Django. Todo el frontend —página del
 * cliente, panel de mesero/estación, panel de administración— pasa por
 * aquí. Django es solo API y permisos (ADR-006); nada se renderiza en
 * el servidor.
 */

import axios from "axios";
import { ref } from "vue";
import { useAuthStore } from "../stores/auth";

const cliente = axios.create({
  baseURL: import.meta.env.VITE_API_URL,
});

// El token se agrega en cada petición si hay sesión — no se guarda un
// cliente distinto para "modo autenticado" vs "modo público": la misma
// instancia sirve para ambos, según haya o no token.
cliente.interceptors.request.use((config) => {
  const auth = useAuthStore();
  if (auth.token && !config.sinSesion) {
    config.headers.Authorization = `Token ${auth.token}`;
  }
  return config;
});

/**
 * ¿Se alcanza el servidor? Lo muestra el marco del personal en todas las
 * pantallas: una lista que dejó de actualizarse se ve igual a una tranquila, y
 * el mesero cree que nadie lo está llamando.
 */
export const conexion = ref(navigator.onLine !== false);
window.addEventListener("offline", () => (conexion.value = false));
window.addEventListener("online", () => (conexion.value = true));

const enPantallaInterna = () => /^\/(mesero|admin|estacion|sin-pantallas)(\/|$)/.test(location.pathname);

// Si el token expiró o es inválido, se cierra la sesión local — evita
// quedar en un estado donde el panel cree que hay sesión pero la API
// la rechaza en cada petición. El marco del personal lo nota y lleva a entrar.
cliente.interceptors.response.use(
  (respuesta) => {
    conexion.value = true;
    return respuesta;
  },
  (error) => {
    if (error.response) conexion.value = true;
    else if (error.code !== "ERR_CANCELED") conexion.value = false;

    const enviado = error.config?.headers?.Authorization;
    if (error.response?.status === 401 && enviado) {
      const auth = useAuthStore();
      // Una respuesta atrasada de la sesión anterior no cierra la nueva.
      if (enviado === `Token ${auth.token}`) auth.cerrarSesion({ vencida: true });
      // La carta es pública: a un mesero con la sesión vencida que la abre en
      // su teléfono le salía un error. Se pide otra vez, sin el token.
      if (!enPantallaInterna() && !error.config.sinSesion) {
        const { Authorization, ...headers } = error.config.headers;
        return cliente({ ...error.config, headers, sinSesion: true });
      }
    }
    return Promise.reject(error);
  }
);

export default cliente;

import { defineStore } from "pinia";
import { obtenerPerfil } from "../api/auth";
import { cumple } from "../lib/permisos";

const CLAVE_TOKEN = "terra_admin_token";
const CLAVE_PERFIL = "terra_perfil";

function perfilGuardado() {
  try {
    return JSON.parse(localStorage.getItem(CLAVE_PERFIL)) || null;
  } catch {
    return null;
  }
}

// Una sola petición aunque varias pantallas pidan el perfil a la vez.
let pidiendoPerfil = null;

export const useAuthStore = defineStore("auth", {
  state: () => ({
    token: localStorage.getItem(CLAVE_TOKEN) || null,
    perfil: perfilGuardado(), // usuario, nombre, rol, rol_nombre, roles y permisos
    vencida: false, // la cerró el servidor, no la persona
  }),

  getters: {
    autenticado: (s) => !!s.token,
    rol: (s) => s.perfil?.rol ?? null,
    rolNombre: (s) => s.perfil?.rol_nombre ?? null,
    roles: (s) => s.perfil?.roles ?? (s.perfil?.rol ? [s.perfil.rol] : []),
    usuario: (s) => s.perfil?.usuario ?? null,
    /** «Ana Pérez», o el usuario si nadie le ha puesto nombre. */
    nombre: (s) => s.perfil?.nombre || s.perfil?.usuario || "",
    /** Los códigos de permiso del rol (SPEC-027 §2). */
    permisos: (s) => (Array.isArray(s.perfil?.permisos) ? s.perfil.permisos : []),
    /**
     * Las sesiones de antes de los roles a la medida guardaron un perfil sin
     * `permisos`: hay que pedirlo de nuevo una vez antes de decidir nada.
     */
    perfilAlDia: (s) => Array.isArray(s.perfil?.permisos),
    /**
     * `auth.puede("caja.cobrar")`, o varios: basta uno, como en el backend.
     * También acepta una lista (`meta.permiso` de las rutas).
     */
    puede() {
      return (...codigos) => cumple(this.permisos, codigos.flat());
    },
    puedeCobrar() {
      return this.puede("caja.cobrar");
    },
  },

  actions: {
    guardarToken(token) {
      this.token = token;
      this.vencida = false;
      localStorage.setItem(CLAVE_TOKEN, token);
    },

    guardarPerfil(perfil) {
      // Un perfil que venía en camino cuando se cerró la sesión no la revive.
      if (!this.token) return;
      this.perfil = perfil;
      localStorage.setItem(CLAVE_PERFIL, JSON.stringify(perfil));
    },

    /** Pide el perfil al servidor y lo guarda; si falla, lanza el error. */
    async refrescarPerfil() {
      pidiendoPerfil ??= obtenerPerfil().finally(() => (pidiendoPerfil = null));
      this.guardarPerfil(await pidiendoPerfil);
      return this.perfil;
    },

    cerrarSesion({ vencida = false } = {}) {
      this.vencida = vencida;
      this.token = null;
      this.perfil = null;
      localStorage.removeItem(CLAVE_TOKEN);
      localStorage.removeItem(CLAVE_PERFIL);
    },
  },
});

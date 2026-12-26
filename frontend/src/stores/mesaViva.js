import { defineStore } from "pinia";
import { estadoLlamado, estadoPedidoDirecto, llamarMesero } from "../api/pedidos";
import { useCarritoStore } from "./carrito";

/**
 * Lo que está pasando en la mesa del cliente (SPEC-028, B y C): en qué va su
 * llamado y si ya puede pedir solo.
 *
 * Vive aparte de los componentes porque lo usan dos a la vez: la barra de
 * abajo (`BarraMesa`) y el carrito, que ofrece llamar al mesero ahí mismo.
 * `BarraMesa` está siempre en la página, así que ella lo enciende y lo apaga.
 *
 * Con la pestaña escondida no se consulta nada; al volver, de una.
 */

const CADA_LLAMADO_MS = { pendiente: 4000, en_camino: 6000 };

/** Esperando a que habiliten la mesa hay prisa; después basta con vigilar. */
function esperaDirecto({ activo, habilitado, sabido }) {
  if (!sabido) return 4000; // no se alcanzó a preguntar: el carrito lo espera
  if (!activo) return 60_000; // por si encienden el modo con el cliente sentado
  return habilitado ? 15_000 : 4000;
}

let relojLlamado = null;
let relojDirecto = null;
let encendido = false;
// Sube con cada llamado propio y cada cambio de mesa: una consulta que salió
// antes trae lo de antes, y se descarta.
let version = 0;

export const useMesaVivaStore = defineStore("mesaViva", {
  state: () => ({
    llamado: null, // { id, motivo, estado, creado, atendido_en, a_tu_mesero }
    llamando: null, // el motivo que va por la red
    errorLlamado: "",
    // `sabido`: ya respondió alguna vez. Distingue «se acaba de habilitar» de
    // «ya estaba habilitada cuando entró».
    directo: { activo: false, habilitado: false, sabido: false },
    // Se preguntó y no hubo respuesta: el carrito deja de esperarla.
    directoSinRespuesta: false,
  }),

  getters: {
    /** "nada" | "pendiente" | "en_camino". Atendido ya no pide mostrar nada. */
    fase: (s) => (s.llamado && s.llamado.estado in CADA_LLAMADO_MS ? s.llamado.estado : "nada"),

    textoFase() {
      if (this.fase === "en_camino") return "Su mesero va en camino";
      if (this.fase === "pendiente") {
        return this.llamado.a_tu_mesero ? "Avisamos a su mesero" : "Avisamos al personal";
      }
      return "";
    },
  },

  actions: {
    encender() {
      encendido = true;
      document.addEventListener("visibilitychange", this.alVolver);
      this.cambiarDeMesa();
    },

    apagar() {
      encendido = false;
      clearTimeout(relojLlamado);
      clearTimeout(relojDirecto);
      document.removeEventListener("visibilitychange", this.alVolver);
    },

    /**
     * Al entrar, recargar o escanear otra mesa. Se pregunta si ya había un
     * llamado en curso: quien recargó no tiene por qué volver a llamar.
     */
    cambiarDeMesa() {
      version += 1;
      this.llamado = null;
      this.errorLlamado = "";
      this.directo = { activo: false, habilitado: false, sabido: false };
      this.directoSinRespuesta = false;
      this.consultarLlamado();
      this.consultarDirecto();
    },

    alVolver() {
      if (document.hidden) return;
      this.consultarLlamado();
      this.consultarDirecto();
    },

    async llamar(motivo) {
      const { mesaCodigo } = useCarritoStore();
      if (this.llamando || !mesaCodigo) return;
      this.errorLlamado = "";
      this.llamando = motivo;
      version += 1;
      const anterior = this.llamado;
      try {
        const nuevo = await llamarMesero(mesaCodigo, motivo);
        if (useCarritoStore().mesaCodigo !== mesaCodigo) return;
        version += 1;
        // Ya venía alguien y el servidor contestó con ese mismo llamado.
        if (nuevo?.id === anterior?.id && nuevo?.estado === "en_camino") {
          this.errorLlamado = "Su mesero ya va en camino. Dele un momento, por favor.";
        }
        this.llamado = nuevo;
      } catch (e) {
        const status = e.response?.status;
        if (status === 429) {
          const s = e.response.data?.reintentar_en;
          this.errorLlamado = `Ya avisamos hace un momento. Si nadie ha venido, inténtelo de nuevo en ${s ? `${s} segundos` : "unos segundos"}.`;
        } else if (status === 404) {
          this.errorLlamado = "No pudimos avisar desde esta mesa. Hágale una seña a alguien del equipo.";
        } else {
          this.errorLlamado = "No pudimos avisar. Revise su conexión e inténtelo de nuevo.";
        }
      } finally {
        this.llamando = null;
        this.programarLlamado();
      }
    },

    async consultarLlamado() {
      clearTimeout(relojLlamado);
      const { mesaCodigo } = useCarritoStore();
      if (!encendido || !mesaCodigo || document.hidden) return;
      const v = version;
      try {
        const llamado = await estadoLlamado(mesaCodigo);
        if (v !== version) return; // quien cambió la versión ya programó lo suyo
        this.llamado = llamado;
      } catch {
        // Se conserva lo último sabido y se reintenta en la siguiente vuelta.
        if (v !== version) return;
      }
      this.programarLlamado();
    },

    programarLlamado() {
      clearTimeout(relojLlamado);
      const espera = CADA_LLAMADO_MS[this.fase];
      if (encendido && espera) relojLlamado = setTimeout(() => this.consultarLlamado(), espera);
    },

    async consultarDirecto() {
      clearTimeout(relojDirecto);
      const { mesaCodigo } = useCarritoStore();
      if (!encendido || !mesaCodigo || document.hidden) return;
      try {
        const { activo = false, habilitado = false } = await estadoPedidoDirecto(mesaCodigo);
        if (useCarritoStore().mesaCodigo !== mesaCodigo) return;
        this.directo = { activo: !!activo, habilitado: !!activo && !!habilitado, sabido: true };
      } catch (e) {
        if (useCarritoStore().mesaCodigo !== mesaCodigo) return;
        // 404: la mesa ya no existe. Con la red caída se conserva lo sabido.
        if (e.response?.status === 404) this.directo = { activo: false, habilitado: false, sabido: true };
        else this.directoSinRespuesta = true;
      }
      clearTimeout(relojDirecto);
      if (encendido) relojDirecto = setTimeout(() => this.consultarDirecto(), esperaDirecto(this.directo));
    },

    /** El servidor rechazó el envío: la mesa se cerró. Se dice ya y se confirma. */
    darPorCerrada() {
      this.directo = { ...this.directo, habilitado: false };
      this.consultarDirecto();
    },
  },
});

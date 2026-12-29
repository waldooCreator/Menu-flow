import { defineStore } from "pinia";
import { guardarEnCarritoMesa, moverRenglonMesa } from "../api/pedidos";
import { MAX_CANTIDAD, useCarritoStore } from "./carrito";
import { useMesaVivaStore } from "./mesaViva";

/**
 * El carrito de la mesa (SPEC-029, C): lo que van agregando varias personas,
 * cada una desde su celular, y una sola envía.
 *
 * Lo MÍO se sigue editando en `stores/carrito`, al instante y sin esperar la
 * red. Aquí se mantiene igual a lo que tiene el servidor, comparando tres
 * cosas por plato: lo que hay en la pantalla, lo último que se sabe que el
 * servidor tenía (`base`) y lo que acaba de decir. Si la pantalla sigue como la
 * `base`, manda el servidor; si no, es un cambio mío que todavía no ha subido y
 * se respeta. Así, lo que otro quita desaparece, y un «+» tocado mientras
 * llegaba una respuesta vieja no se devuelve. Con una subida en camino cuenta
 * además lo que va en ella (`enVuelo`): quien se arrepiente antes de la
 * respuesta tampoco pierde su último toque.
 */

const ESPERA_AL_ESCRIBIR_MS = 450;
const REINTENTAR_MS = 3000;

let reloj = null;
let enCurso = null; // la subida que va por la red
let buscarPlato = null; // id → plato de la carta. Hasta que cargue no se mezcla nada
let recibido = null; // lo que llegó antes que la carta
let enVuelo = null; // { platos: { [plato]: valor | undefined }, comentario? } — lo que lleva la subida

// La nota sin los espacios de las puntas, que el servidor quita: con ellos, cada
// palabra a medio escribir parecería un cambio que nunca acaba de subir.
const valorDe = (r) => JSON.stringify([r.cantidad, r.observaciones, r.nota.trim()]);

/** Qué decirle a quien no envió. Vacío: todo lo suyo fue tal cual y no tiene que hacer nada. */
export function detalleDelEnvio({ sinIndicar, quitados, pendientes }) {
  return [
    sinIndicar.length && `A cocina no alcanzó a llegar esto: ${sinIndicar.join("; ")}. Dígaselo ya a su mesero.`,
    quitados.length && `No fue en el pedido: ${quitados.join(", ")}.`,
    pendientes.length && `No alcanzó a ir: ${pendientes.join(", ")}. Quedó en el carrito para otro pedido.`,
  ].filter(Boolean);
}

export const useCarritoMesaStore = defineStore("carritoMesa", {
  state: () => ({
    // La mesa comparte carrito: el modo está encendido y la habilitaron.
    activo: false,
    datos: null, // { version, yo, comensales, renglones, comentarios, quitados, ultimo_envio }
    base: {}, // { [plato]: valor } — lo mío, como lo tenía el servidor
    baseComentario: "",
    yo: null,
    sinSubir: false, // hay cambios míos que la red no ha dejado pasar
    error: "", // el servidor no aceptó un cambio
    imposibles: {}, // { [plato]: valor } — lo borraron de la carta: no se insiste
    envioVisto: null, // el último pedido de la mesa que esta página ya conoce
    // Otra persona envió el de todos: { pedido, quien, iba, pendientes, sinIndicar,
    // quitados }. `iba`: si llevaba algo mío. Lo demás es lo mío que NO fue como yo
    // creía; lo cuenta `detalleDelEnvio`.
    avisoEnvio: null,
    avisosVistos: [], // «le quitaron X» que ya leyó
  }),

  getters: {
    compartido: (s) => s.activo && !!s.datos,

    nombreDe: (s) => (id) => {
      const numero = s.datos?.comensales.find((c) => c.id === id)?.numero;
      return numero ? `Comensal ${numero}` : "Alguien de su mesa";
    },

    miNombre() {
      const numero = this.datos?.comensales.find((c) => c.id === this.yo)?.numero;
      return numero ? `Comensal ${numero} (usted)` : "Usted";
    },

    /**
     * Lo de los demás, por comensal: `[{ id, nombre, renglones, comentario }]`.
     * El precio y si queda salen de la carta, que se refresca sola: agotar o
     * reponer un plato no cambia la versión del carrito.
     */
    otros() {
      if (!this.compartido) return [];
      const alDia = (r) => {
        const plato = buscarPlato?.(r.plato);
        return plato ? { ...r, precio: plato.precio, disponible: plato.disponible } : r;
      };
      return this.datos.comensales
        .filter((c) => c.id !== this.yo)
        .map((c) => ({
          id: c.id,
          nombre: this.nombreDe(c.id),
          renglones: this.datos.renglones.filter((r) => r.comensal === c.id).map(alDia),
          comentario: this.datos.comentarios.find((x) => x.comensal === c.id)?.texto ?? "",
        }))
        .filter((c) => c.renglones.length);
    },

    /** Lo que escogieron los demás, para notar si cambia mientras alguien confirma. */
    firmaAjena() {
      return JSON.stringify([
        this.otros.map((c) => [c.id, c.comentario, c.renglones.map((r) => [r.plato, valorDe(r)])]),
        this.datos?.quitados.filter((q) => q.comensal === this.yo).map((q) => q.id),
      ]);
    },

    unidades() {
      const mias = useCarritoStore().totalUnidades;
      return this.otros.reduce((n, c) => c.renglones.reduce((m, r) => m + r.cantidad, n), mias);
    },
    total() {
      const mio = useCarritoStore().totalPrecio;
      return this.otros.reduce((t, c) => c.renglones.reduce((m, r) => m + r.precio * r.cantidad, t), mio);
    },
    /** De cuántas personas es lo que se va a enviar. */
    personas() {
      return this.otros.filter((c) => c.renglones.length).length + (useCarritoStore().items.length ? 1 : 0);
    },
    agotadosDeOtros() {
      return this.otros.flatMap((c) => c.renglones).filter((r) => !r.disponible);
    },

    /** Lo mío que quitó otra persona y todavía no he visto. */
    meQuitaron() {
      if (!this.compartido) return [];
      return this.datos.quitados.filter((q) =>
        q.comensal === this.yo && !this.avisosVistos.includes(`${q.id}:${q.en}`));
    },
  },

  actions: {
    /** La carta ya cargó y el pedido guardado ya volvió: se puede mezclar. */
    conCarta(buscar) {
      buscarPlato = buscar;
      if (recibido) this.aplicar(recibido);
      recibido = null;
      this.programar();
    },

    sinCarta() {
      buscarPlato = null;
      recibido = null;
      clearTimeout(reloj);
    },

    /** Terminó la visita, o es domicilio: no queda nada compartido. */
    olvidar() {
      clearTimeout(reloj);
      recibido = null;
      enVuelo = null;
      this.$reset();
    },

    /** Lo que dijo la consulta de cada 3 s. */
    recibir(activo, carrito) {
      this.activo = activo;
      if (!activo) {
        // La deshabilitaron: lo mío se queda en este celular y vuelve a subir
        // cuando la habiliten.
        this.datos = null;
        return;
      }
      if (!carrito) return;
      if (buscarPlato) this.aplicar(carrito);
      else recibido = carrito;
    },

    aplicar(datos) {
      if (this.yo !== null && datos.yo !== this.yo) {
        // Otra visita, u otra mesa: lo de este celular es nuevo para ella.
        this.base = {};
        this.baseComentario = "";
        this.envioVisto = null;
        this.datos = null;
        enVuelo = null;
      }
      // Una respuesta que se demoró y ya hay otra más nueva.
      if (this.datos && datos.version < this.datos.version) return;
      const primera = !this.datos;
      this.yo = datos.yo;
      this.datos = datos;
      const envio = datos.ultimo_envio;
      const nuevo = !!envio && envio.pedido !== this.envioVisto;
      // Al entrar no se sabe nada de antes: lo que ya había pasado no es noticia,
      // salvo que esta página tuviera cosas suyas en el carrito y se recargara.
      const importa = nuevo && (!primera || Object.keys(this.base).length > 0);
      const sinIndicar = importa ? this.indicacionesSinSubir(envio.mio) : [];
      if (importa) this.descontar(envio.mio);
      this.mezclarLoMio(datos);
      if (importa) this.contarEnvio(envio, sinIndicar);
      if (envio) this.envioVisto = envio.pedido;
      useCarritoStore().guardar();
      this.programar();
    },

    /**
     * De lo mío que se envió, lo que estaba escribiendo y no había subido: el plato
     * fue, pero sin esa indicación. Puede ser una alergia.
     */
    indicacionesSinSubir(enviado) {
      const carrito = useCarritoStore();
      const faltan = [];
      for (const { plato } of enviado) {
        const item = carrito.items.find((i) => i.plato.id === plato);
        const sabido = JSON.parse(this.base[plato] ?? "null");
        const [, ...ahora] = item ? JSON.parse(valorDe(item)) : [];
        if (item && JSON.stringify(ahora) !== JSON.stringify(sabido?.slice(1) ?? [[], ""])) {
          faltan.push(`${item.plato.nombre}: ${[...item.observaciones, item.nota.trim()].filter(Boolean).join(", ") || "sin indicaciones"}`);
        }
      }
      const comentario = carrito.comentario.trim();
      if (enviado.length && comentario && comentario !== this.baseComentario) faltan.push(`«${comentario}»`);
      return faltan;
    },

    /**
     * Lo mío que ya está en cocina sale de la pantalla. Se resta y no se borra:
     * si alcancé a pedir una más y no había subido, esa sigue por pedir.
     */
    descontar(enviado) {
      const carrito = useCarritoStore();
      for (const { plato, cantidad } of enviado) {
        const item = carrito.items.find((i) => i.plato.id === plato);
        if (item) item.cantidad -= cantidad;
        // Lo que sobre es un pedido nuevo. Lo demás conserva su `base`: si
        // alguien lo quitó antes de enviar, no debe volver.
        delete this.base[plato];
      }
      carrito.items = carrito.items.filter((i) => i.cantidad > 0);
    },

    mezclarLoMio(datos) {
      const carrito = useCarritoStore();
      const delServidor = new Map(
        datos.renglones.filter((r) => r.comensal === datos.yo).map((r) => [String(r.plato), r]));
      const enPantalla = new Map(carrito.items.map((i) => [String(i.plato.id), i]));
      const quedan = [...carrito.items];
      const base = {};
      for (const plato of new Set([...delServidor.keys(), ...enPantalla.keys()])) {
        const servidor = delServidor.get(plato);
        const item = enPantalla.get(plato);
        if (servidor) base[plato] = valorDe(servidor);
        const enPantallaEsta = item ? valorDe(item) : undefined;
        const cambioMio = enPantallaEsta !== this.base[plato]
          || (!!enVuelo && plato in enVuelo.platos && enPantallaEsta !== enVuelo.platos[plato]);
        if (cambioMio) continue;
        if (!servidor) quedan.splice(quedan.indexOf(item), 1);
        else if (item) Object.assign(item, { cantidad: servidor.cantidad, observaciones: [...servidor.observaciones], nota: servidor.nota });
        else {
          const { cantidad, observaciones, nota } = servidor;
          quedan.push({
            plato: buscarPlato(servidor.plato) ?? { id: servidor.plato, nombre: servidor.nombre, precio: servidor.precio, disponible: servidor.disponible },
            cantidad, observaciones: [...observaciones], nota,
          });
        }
      }
      if (quedan.length !== carrito.items.length || quedan.some((i, n) => i !== carrito.items[n])) carrito.items = quedan;
      this.base = base;

      const comentario = datos.comentarios.find((c) => c.comensal === datos.yo)?.texto ?? "";
      const escrito = carrito.comentario.trim();
      if (escrito === this.baseComentario && escrito === (enVuelo?.comentario ?? escrito)) carrito.comentario = comentario;
      this.baseComentario = comentario;

      // Lo que el servidor ya tiene igual a lo que se le mandó deja de estar en
      // camino, aunque la respuesta de esa subida se haya perdido.
      if (enVuelo) {
        for (const plato of Object.keys(enVuelo.platos)) {
          if (base[plato] === enVuelo.platos[plato]) delete enVuelo.platos[plato];
        }
        if (enVuelo.comentario === comentario) delete enVuelo.comentario;
      }
    },

    /** Alguien envió. A los demás hay que decirles que no lo hagan otra vez. */
    contarEnvio(envio, sinIndicar) {
      const carrito = useCarritoStore();
      const mio = envio.comensal === this.yo;
      // El mío quedó sin respuesta. Si este es el mío, sí había llegado; si es de
      // otra persona, ya no hay nada que reintentar: fue lo de todos.
      if (carrito.envio && !carrito.enviando) carrito.resolverEnvio(envio, mio);
      if (mio) return;
      this.avisoEnvio = {
        pedido: envio.pedido,
        quien: this.nombreDe(envio.comensal),
        iba: envio.mio.length > 0,
        pendientes: carrito.items.map((i) => `${i.cantidad} × ${i.plato.nombre}`),
        sinIndicar,
        quitados: this.meQuitaron.map((q) => `${q.nombre} (${this.nombreDe(q.por)} se lo quitó)`),
      };
    },

    /* --- Subir lo mío --------------------------------------------------------- */

    cambios() {
      const carrito = useCarritoStore();
      const mios = new Map(carrito.items.map((i) => [String(i.plato.id), i]));
      const renglones = [];
      for (const [plato, i] of mios) {
        if (valorDe(i) !== this.base[plato] && valorDe(i) !== this.imposibles[plato]) {
          renglones.push({ plato: i.plato.id, cantidad: Math.min(i.cantidad, MAX_CANTIDAD), observaciones: i.observaciones, nota: i.nota });
        }
      }
      for (const plato of Object.keys(this.base)) {
        if (!mios.has(plato)) renglones.push({ plato: Number(plato), cantidad: 0 });
      }
      const comentario = carrito.comentario.trim();
      if (!renglones.length && comentario === this.baseComentario) return null;
      return { renglones, ...(comentario !== this.baseComentario && { comentario }) };
    },

    /** Lo llama la página con cada cambio del pedido. */
    programar(espera = ESPERA_AL_ESCRIBIR_MS) {
      clearTimeout(reloj);
      if (!this.compartido || !buscarPlato || useCarritoStore().envio) return;
      if (!this.cambios()) {
        this.sinSubir = false;
        this.error = "";
        return;
      }
      reloj = setTimeout(() => this.subir(), espera);
    },

    /**
     * Manda lo que falte. De a una: dos a la vez podrían llegar al revés.
     * Devuelve si quedó todo guardado.
     */
    async subir() {
      clearTimeout(reloj);
      while (enCurso) await enCurso;
      const cambios = this.compartido ? this.cambios() : null;
      if (!cambios) return this.compartido;
      enCurso = this.mandar(cambios);
      const bien = await enCurso;
      enCurso = null;
      if (bien) this.programar(); // lo que cambió mientras iba
      return bien && !this.cambios();
    },

    async mandar(cambios) {
      const { mesaCodigo } = useCarritoStore();
      enVuelo = {
        platos: Object.fromEntries(cambios.renglones.map((r) => [r.plato, r.cantidad ? valorDe(r) : undefined])),
        comentario: cambios.comentario,
      };
      try {
        const datos = await guardarEnCarritoMesa(mesaCodigo, cambios);
        if (useCarritoStore().mesaCodigo !== mesaCodigo) return false;
        this.aplicar(datos);
        enVuelo = null;
        this.anotarImposibles(cambios.renglones);
        this.sinSubir = false;
        this.error = "";
        return true;
      } catch (e) {
        if (useCarritoStore().mesaCodigo !== mesaCodigo) return false;
        const status = e.response?.status;
        // Con un «no» claro ya no viene nada en camino. Sin respuesta, quizás sí.
        if (status) enVuelo = null;
        if (status === 403) this.rechazado(e);
        else if (status === 400) this.error = e.response.data?.detalle || "No se pudo agregar al pedido de la mesa.";
        else {
          this.sinSubir = true;
          this.programar(REINTENTAR_MS);
        }
        return false;
      }
    },

    /** Se mandó, respondió bien y no quedó: ese plato ya no existe. */
    anotarImposibles(mandados) {
      for (const r of mandados) {
        if (!r.cantidad || this.base[r.plato]) continue;
        const item = useCarritoStore().items.find((i) => i.plato.id === r.plato);
        if (!item) continue;
        item.plato.disponible = false;
        this.imposibles[r.plato] = valorDe(r);
      }
    },

    rechazado(e) {
      const vivo = useMesaVivaStore();
      if (e.response.data?.codigo === "visita_terminada") vivo.terminar();
      else vivo.darPorCerrada();
    },

    /** Quitar lo de otra persona, o devolver lo que alguien quitó. */
    async mover(accion, renglon) {
      const { mesaCodigo } = useCarritoStore();
      try {
        this.aplicar(await moverRenglonMesa(mesaCodigo, accion, renglon));
        return true;
      } catch (e) {
        if (e.response?.status === 403) this.rechazado(e);
        else this.error = e.response?.data?.detalle || "No se pudo cambiar. Revise su conexión e inténtelo de nuevo.";
        return false;
      }
    },

    marcarAgotados(ids) {
      for (const id of ids) {
        const plato = buscarPlato?.(id);
        if (plato) plato.disponible = false;
      }
      for (const r of this.datos?.renglones ?? []) if (ids.includes(r.plato)) r.disponible = false;
    },

    darPorVistos() {
      this.avisosVistos = this.datos?.quitados.map((q) => `${q.id}:${q.en}`) ?? [];
    },
  },
});

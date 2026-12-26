/**
 * Impresoras en palabras (SPEC-028 §A): lo que la API dice con códigos,
 * dicho como se lo diría alguien al dueño del restaurante. Lo comparten la
 * sección de Ajustes y los botones de imprimir de caja y cocina.
 */

export const TAMANOS = [
  { valor: 80, nombre: "Rollo ancho", detalle: "80 mm · la más común" },
  { valor: 58, nombre: "Rollo angosto", detalle: "58 mm · las pequeñas" },
  { valor: 0, nombre: "Hoja", detalle: "Tamaño carta, de oficina" },
];

export const nombreTamano = (ancho) =>
  ({ 80: "Rollo de 80 mm", 58: "Rollo de 58 mm", 0: "Hoja carta" })[ancho] ?? "";

/** Los papeles de caja, en el orden en que ocurren. */
export const PAPELES_CAJA = [
  { clave: "cuenta", nombre: "La cuenta", detalle: "Cuando el cliente la pide, antes de pagar." },
  { clave: "recibo", nombre: "El recibo", detalle: "Al cobrar." },
  { clave: "domicilio", nombre: "El domicilio", detalle: "Al confirmarlo: dirección, teléfono y valor." },
  { clave: "cierre_turno", nombre: "El cierre de turno", detalle: "Al cerrar el turno de caja." },
];

const NOMBRES_PAPEL = {
  comanda: "Comanda",
  cambio: "Cambio en un pedido",
  anulado: "Plato anulado",
  cuenta: "Cuenta",
  recibo: "Recibo",
  domicilio: "Domicilio",
  cierre_turno: "Cierre de turno",
  prueba: "Prueba",
};
export const nombrePapel = (papel) => NOMBRES_PAPEL[papel] ?? "Papel";

/**
 * El estado de una impresora en palabras, con su tono (`bien`, `mal`,
 * `espera`, `apagado`). Si el computador está sin conexión eso va primero:
 * lo último que se supo de la impresora ya no dice nada.
 */
export function estadoImpresora(impresora, puente) {
  if (!impresora.activa) return { tono: "apagado", texto: "Apagada", ayuda: "No imprime hasta que la encienda aquí." };
  if (puente && !puente.conectado) {
    return { tono: "mal", texto: "Sin computador", ayuda: `«${puente.nombre}» está sin conexión. Revise que esté encendido y con internet.` };
  }
  if (!puente) {
    return { tono: "mal", texto: "Sin computador", ayuda: "Conecte el computador que imprime para poder usarla." };
  }
  switch (impresora.estado) {
    case "lista":
      return { tono: "bien", texto: "Lista", ayuda: "" };
    case "sin_conexion":
      return { tono: "mal", texto: "No responde", ayuda: motivoSencillo(impresora.ultimo_error || "sin conexion") };
    case "error":
      return { tono: "mal", texto: "Tiene un problema", ayuda: motivoSencillo(impresora.ultimo_error) };
    default:
      return { tono: "espera", texto: "Falta probarla", ayuda: "Imprima una prueba para saber que sale bien." };
  }
}

/**
 * El motivo de una falla en palabras sencillas. Lo que manda el computador
 * suele venir del sistema y en inglés («Connection refused»): aquí se
 * traduce a qué revisar. Lo que no se reconoce se muestra tal cual, que es
 * mejor que callarlo.
 */
const MOTIVOS = [
  [/sin papel|paper|falta.*papel/i, "Se acabó el papel o quedó mal puesto."],
  [/tapa|cover/i, "La tapa de la impresora está abierta."],
  [/puente|computador.*(apagado|conexi[oó]n|conectado)/i, "El computador que imprime está sin conexión."],
  [/no such|not found|no existe|unknown printer|no encontr/i, "El computador no encuentra esa impresora. Revise que siga conectada."],
  [/permission|denied|permiso/i, "El computador no tiene permiso para usar esa impresora."],
  [/refused|timed? ?out|unreachable|no route|sin.?conexi[oó]n|offline|econn|etimedout|ehost|no responde/i,
    "La impresora no responde. Revise que esté encendida y conectada."],
];
export function motivoSencillo(error) {
  const texto = String(error ?? "").trim();
  if (!texto) return "La impresora no respondió. Revise que esté encendida y con papel.";
  return MOTIVOS.find(([patron]) => patron.test(texto))?.[1] ?? texto;
}

/** «hace un momento», «hace 5 minutos», «hace 2 días». */
export function haceCuanto(iso, ahora = Date.now()) {
  if (!iso) return "todavía no";
  const minutos = Math.floor((ahora - new Date(iso).getTime()) / 60000);
  if (minutos < 1) return "hace un momento";
  if (minutos < 60) return `hace ${minutos} ${minutos === 1 ? "minuto" : "minutos"}`;
  const horas = Math.floor(minutos / 60);
  if (horas < 24) return `hace ${horas} ${horas === 1 ? "hora" : "horas"}`;
  const dias = Math.floor(horas / 24);
  return `hace ${dias} ${dias === 1 ? "día" : "días"}`;
}

/** El primer error legible que traiga la API, o el texto de respaldo. */
export function errorDe(e, respaldo) {
  if (!e?.response) return "No hay conexión con el servidor. Revise el internet e intente de nuevo.";
  const d = e.response.data;
  if (d && typeof d === "object") {
    if (typeof d.detalle === "string") return d.detalle;
    if (e.response.status !== 403 && typeof d.detail === "string") return d.detail;
    if (!d.detail) {
      const primero = Object.values(d).flat().find((v) => typeof v === "string");
      if (primero) return primero;
    }
  }
  if (e.response.status === 403) return "Su usuario no tiene permiso para hacer esto.";
  return respaldo;
}

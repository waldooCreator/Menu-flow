#!/usr/bin/env node
/**
 * SPEC-026 / ADR-011 — Optimiza o reescala el modelo 3D de un plato.
 *
 * Lo llama el procesador de Django (`backend/menu/modelos_3d.py`) con una lista de argumentos,
 * sin shell, con un entorno mínimo y con tiempo máximo. No atiende peticiones: Django sigue
 * siendo la única API (ADR-006).
 *
 *   node procesar-modelo.mjs optimizar --entrada <ruta> --salida <ruta> --triangulos 50000 \
 *        --textura 2048 --peso-objetivo <bytes> --peso-maximo <bytes>
 *   node procesar-modelo.mjs escalar --entrada <ruta> --salida <ruta> --eje ancho --cm 26
 *
 * Escribe UNA línea JSON por stdout y sale con 0 si salió bien, o con 1 si no:
 *   {"ok": true, "medidas_cm": {"ancho": …, "fondo": …, "alto": …}, "triangulos": …,
 *    "textura_px": …, "peso": …, "avisos": ["…"]}
 *   {"ok": false, "error": "…"}
 * Los mensajes van en español, para el administrador. stderr es el registro técnico.
 *
 * El archivo se lee SIEMPRE con `readBinary` (bytes), nunca con una ruta: `NodeIO.read(ruta)`
 * resolvería las `uri` del modelo con `fs.readFile` y un GLB armado a propósito podría hacer leer
 * archivos del servidor (ADR-011, regla 5 de la spec).
 */

import { readFile, writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

import { ImageUtils, Logger, NodeIO, Primitive, TextureChannel } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import {
  center,
  clearNodeTransform,
  cloneDocument,
  compressTexture,
  convertPrimitiveToTriangles,
  dedup,
  dequantize,
  flatten,
  getBounds,
  getTextureChannelMask,
  join,
  metalRough,
  prune,
  simplify,
  uninstance,
  unweldPrimitive,
  weld,
} from "@gltf-transform/functions";
import draco3d from "draco3dgltf";
import { validateBytes } from "gltf-validator";
import { MeshoptDecoder, MeshoptSimplifier } from "meshoptimizer";
import sharp from "sharp";

// stdout es SOLO para la línea JSON del contrato: cualquier otro mensaje (de este script o de
// una librería) va al registro técnico.
const aStderr = (...partes) => console.error(...partes);
console.log = aStderr;
console.info = aStderr;
console.debug = aStderr;

/** Un fallo que el administrador debe leer: el mensaje va tal cual al panel. */
export class ErrorModelo extends Error {}

// Errores del validador de glTF que no le hacen daño a three.js y que se corrigen al
// reescribir el archivo (mínimos y máximos mal declarados, normales que no miden 1). Rechazarlos
// dejaría fuera escaneos reales (S25). 1 = aviso.
export const EXCEPCIONES_VALIDADOR = Object.freeze({
  ACCESSOR_MIN_MISMATCH: 1,
  ACCESSOR_MAX_MISMATCH: 1,
  ACCESSOR_ELEMENT_OUT_OF_MIN_BOUND: 1,
  ACCESSOR_ELEMENT_OUT_OF_MAX_BOUND: 1,
  ACCESSOR_VECTOR3_NON_UNIT: 1,
});

// La única extensión que sale en el archivo servido (D4): las demás o se convierten o no las
// entienden todos los visores de los teléfonos.
const EXTENSION_CONSERVADA = "KHR_texture_transform";
const EXTENSION_KTX2 = "KHR_texture_basisu";
const EJES = Object.freeze({ ancho: 0, alto: 1, fondo: 2 }); // X, Y y Z del glTF
const ERRORES_SIMPLIFICACION = [0.001, 0.002, 0.005, 0.01];
const CALIDAD_JPEG = 85;
const LADO_MINIMO_REINTENTO = 256;
const MEDIDA_PLATO_MIN_CM = 5;
const MEDIDA_PLATO_MAX_CM = 80;
const DIFERENCIA_MAXIMA = 0.15;

const { TRIANGLES, TRIANGLE_STRIP, TRIANGLE_FAN } = Primitive.Mode;

// --- Utilidades ----------------------------------------------------------------

const miles = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
const decimal = (n, decimales = 1) => n.toFixed(decimales).replace(".", ",");
const megas = (bytes) => decimal(bytes / (1024 * 1024));
const aCm = (metros) => Math.round(metros * 1000) / 10;

function triangulosDe(malla) {
  let total = 0;
  for (const primitiva of malla.listPrimitives()) {
    const vertices = primitiva.getIndices()?.getCount() ?? primitiva.getAttribute("POSITION")?.getCount() ?? 0;
    const modo = primitiva.getMode();
    if (modo === TRIANGLES) total += Math.floor(vertices / 3);
    else if (modo === TRIANGLE_STRIP || modo === TRIANGLE_FAN) total += Math.max(vertices - 2, 0);
  }
  return total;
}

/** Los triángulos que se dibujan: una malla usada por dos nodos cuenta dos veces. */
export function contarTriangulos(doc) {
  let total = 0;
  for (const escena of doc.getRoot().listScenes()) {
    escena.traverse((nodo) => {
      const malla = nodo.getMesh();
      if (malla) total += triangulosDe(malla);
    });
  }
  return total;
}

function escenaDe(doc) {
  const raiz = doc.getRoot();
  const escena = raiz.getDefaultScene() ?? raiz.listScenes()[0];
  if (!escena) throw new ErrorModelo("El modelo no tiene ninguna escena: no hay nada que mostrar.");
  return escena;
}

/** Lo que mide la caja que envuelve TODO el modelo, eje por eje, en cm con un decimal. */
export function medir(doc) {
  const { min, max } = getBounds(escenaDe(doc));
  const lado = (i) => (Number.isFinite(max[i] - min[i]) ? Math.max(max[i] - min[i], 0) : 0);
  return {
    ancho: aCm(lado(EJES.ancho)),
    fondo: aCm(lado(EJES.fondo)),
    alto: aCm(lado(EJES.alto)),
    base: min[EJES.alto],
  };
}

/** Los avisos de la spec §7.4. Ninguno impide aplicar la medida. */
function avisosDeMedida({ ancho, fondo }) {
  const avisos = [];
  for (const [nombre, valor] of [["el ancho", ancho], ["el fondo", fondo]]) {
    if (valor < MEDIDA_PLATO_MIN_CM || valor > MEDIDA_PLATO_MAX_CM) {
      avisos.push(
        `La medida parece imposible para un plato: ${nombre} es de ${decimal(valor)} cm (lo normal es ` +
          `de ${MEDIDA_PLATO_MIN_CM} a ${MEDIDA_PLATO_MAX_CM} cm). Si no es la real, corrígela.`,
      );
    }
  }
  const mayor = Math.max(ancho, fondo);
  if (mayor > 0 && Math.abs(ancho - fondo) / mayor > DIFERENCIA_MAXIMA) {
    avisos.push("El modelo no es redondo o algo sobresale: mide la parte más ancha.");
  }
  return avisos;
}

function ladoMayorTexturas(doc) {
  let lado = 0;
  for (const textura of doc.getRoot().listTextures()) {
    const tamano = ImageUtils.getSize(textura.getImage(), textura.getMimeType());
    if (tamano) lado = Math.max(lado, ...tamano);
  }
  return lado;
}

// --- Lectura y validación --------------------------------------------------------

/** El JSON de un GLB, sin decodificar nada más. `null` si no se puede leer. */
function jsonDelGlb(bytes) {
  try {
    const vista = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (bytes.byteLength < 20 || vista.getUint32(0, true) !== 0x46546c67) return null;
    const largo = vista.getUint32(12, true);
    if (vista.getUint32(16, true) !== 0x4e4f534a || 20 + largo > bytes.byteLength) return null;
    return JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + largo)));
  } catch {
    return null;
  }
}

/** Lo que tiene mensaje propio antes de pasar al validador: archivos externos y KTX2 (S3, S4). */
function revisarAntes(bytes) {
  const gltf = jsonDelGlb(bytes);
  if (!gltf) return;
  const lista = (valor) => (Array.isArray(valor) ? valor : []);
  const externos = [...lista(gltf.buffers), ...lista(gltf.images)]
    .filter((e) => e && typeof e === "object" && "uri" in e);
  if (externos.length) {
    throw new ErrorModelo(
      "El modelo pide archivos externos: exporta un GLB con todo incluido, sin archivos aparte.",
    );
  }
  const extensiones = [...lista(gltf.extensionsUsed), ...lista(gltf.extensionsRequired)];
  if (extensiones.includes(EXTENSION_KTX2) || lista(gltf.images).some((i) => i?.mimeType === "image/ktx2")) {
    throw new ErrorModelo("El modelo usa texturas KTX2: expórtalo con texturas JPG o PNG.");
  }
}

function fraseDelValidador({ code = "", pointer = "", message = "" }) {
  let frase = "el archivo no cumple el formato glTF";
  if (code === "IO_ERROR") frase = "pide archivos que no vienen dentro del GLB";
  else if (code.startsWith("GLB_")) frase = "el contenedor GLB está dañado";
  else if (code.startsWith("ACCESSOR_") || code.startsWith("BUFFER")) frase = "los datos de la malla están dañados";
  else if (code.startsWith("MESH_")) frase = "una de sus mallas está mal armada";
  else if (code.startsWith("IMAGE_") || code.startsWith("TEXTURE")) frase = "una de sus texturas está dañada";
  const donde = pointer ? ` en ${pointer}` : "";
  return `${frase} (${code}${donde}: ${message})`;
}

/**
 * gltf-validator sobre los bytes. `excepciones` baja a aviso los errores inofensivos de la
 * entrada; la salida se valida sin excepciones (S25). Devuelve el informe.
 */
export async function validar(bytes, { excepciones = {}, entrada = true } = {}) {
  let informe;
  try {
    informe = await validateBytes(bytes, {
      maxIssues: 100,
      writeTimestamp: false,
      format: "glb",
      // Nunca se lee nada de afuera: cualquier `uri` es un error (S3).
      externalResourceFunction: () => Promise.reject(new Error("Recurso externo rechazado")),
      severityOverrides: excepciones,
    });
  } catch (error) {
    // El validador rechaza la promesa cuando ni siquiera reconoce el formato.
    console.error(error);
    throw new ErrorModelo(
      entrada
        ? "El archivo no es un GLB: exporta el modelo desde la app en formato GLB."
        : "El archivo optimizado salió dañado. Avisa a quien administra el servidor.",
    );
  }
  if (informe.issues.numErrors > 0) {
    const primero = informe.issues.messages.find((m) => m.severity === 0) ?? {};
    console.error(`[validador] ${JSON.stringify(informe.issues.messages.slice(0, 20))}`);
    if (entrada) {
      throw new ErrorModelo(
        `El modelo tiene errores de formato y no se puede procesar: ${fraseDelValidador(primero)}. ` +
          "Vuelve a exportarlo desde la app.",
      );
    }
    throw new ErrorModelo(
      `El archivo optimizado no pasó la revisión de glTF: ${fraseDelValidador(primero)}. ` +
        "Avisa a quien administra el servidor.",
    );
  }
  return informe;
}

let ioCompartido = null;

/** NodeIO con todas las extensiones y los decodificadores de Draco y meshopt (solo para LEER). */
export async function crearIO() {
  if (ioCompartido) return ioCompartido;
  await MeshoptDecoder.ready; // la documentación lo exige antes de leer
  await MeshoptSimplifier.ready;
  const decodificadorDraco = await draco3d.createDecoderModule();
  ioCompartido = new NodeIO()
    .setLogger(new Logger(Logger.Verbosity.WARN))
    .registerExtensions(ALL_EXTENSIONS)
    .registerDependencies({ "draco3d.decoder": decodificadorDraco, "meshopt.decoder": MeshoptDecoder });
  return ioCompartido;
}

async function leer(bytes) {
  const io = await crearIO();
  try {
    return await io.readBinary(bytes); // NUNCA io.read(ruta)
  } catch (error) {
    console.error(error);
    throw new ErrorModelo(
      "No se pudo leer el modelo: el archivo GLB está dañado o usa algo que el sistema no admite. " +
        "Vuelve a exportarlo desde la app.",
    );
  }
}

// --- Pasos de optimizar ----------------------------------------------------------

/** Puntos y líneas no se ven en la AR: se quitan, y si no queda una malla, es un error. */
function soloTriangulos(doc, avisos) {
  let quitadas = 0;
  for (const malla of doc.getRoot().listMeshes()) {
    for (const primitiva of malla.listPrimitives()) {
      const modo = primitiva.getMode();
      if (modo !== TRIANGLES && modo !== TRIANGLE_STRIP && modo !== TRIANGLE_FAN) {
        primitiva.dispose();
        quitadas += 1;
      }
    }
  }
  if (quitadas) avisos.push(`Se quitaron ${miles(quitadas)} partes hechas de puntos o líneas, que no se ven en 3D.`);
  if (contarTriangulos(doc) === 0) {
    throw new ErrorModelo("El modelo no tiene ninguna malla de triángulos: no hay nada que mostrar.");
  }
}

/** Paso 5: hasta el objetivo de triángulos, subiendo el error permitido de a poco. */
async function simplificar(doc, objetivo, avisos) {
  const antes = contarTriangulos(doc);
  if (antes <= objetivo) return;
  for (const error of ERRORES_SIMPLIFICACION) {
    const ahora = contarTriangulos(doc);
    if (ahora <= objetivo) break;
    await doc.transform(simplify({ simplifier: MeshoptSimplifier, ratio: objetivo / ahora, error }));
  }
  // S7 pide a lo sumo el objetivo más un 10 %. Si con un error de 1 % no se llega, se fuerza la
  // cantidad (sin tope de error) y se avisa: el detalle se revisa en la vista previa.
  if (contarTriangulos(doc) > objetivo * 1.1) {
    await doc.transform(
      simplify({ simplifier: MeshoptSimplifier, ratio: objetivo / contarTriangulos(doc), error: 1 }),
    );
    avisos.push("Para llegar al máximo de triángulos se perdió detalle: revisa la vista previa.");
  }
  const despues = contarTriangulos(doc);
  if (despues > objetivo * 1.1) {
    throw new ErrorModelo(
      `No se pudo reducir el modelo a ${miles(objetivo)} triángulos (quedó en ${miles(despues)}). ` +
        "Exporta el escaneo con menos detalle.",
    );
  }
  avisos.push(`Se redujo de ${miles(antes)} a ${miles(despues)} triángulos.`);
}

function normalFlat(a, b, c) {
  const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
  return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
}

/**
 * Paso 6: NORMAL en toda primitiva, y de largo 1. Sin normales, el exportador a USDZ del iPhone
 * escribe (0, 0, 0) en cada vértice y la luz sale rota. `normals()` de gltf-transform desuelda el
 * documento ENTERO; aquí solo se desuelda la primitiva que no las trae.
 */
function asegurarNormales(doc, avisos) {
  let generadas = 0;
  for (const malla of doc.getRoot().listMeshes()) {
    for (const primitiva of malla.listPrimitives()) {
      if (primitiva.getAttribute("NORMAL")) continue;
      if (primitiva.getMode() !== TRIANGLES) convertPrimitiveToTriangles(primitiva);
      unweldPrimitive(primitiva);
      const posicion = primitiva.getAttribute("POSITION");
      const cantidad = posicion.getCount();
      const normales = new Float32Array(cantidad * 3);
      const [a, b, c] = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
      for (let i = 0; i + 2 < cantidad; i += 3) {
        posicion.getElement(i, a);
        posicion.getElement(i + 1, b);
        posicion.getElement(i + 2, c);
        const n = normalFlat(a, b, c);
        for (let j = 0; j < 3; j += 1) normales.set(n, (i + j) * 3);
      }
      const accessor = doc.createAccessor().setType("VEC3").setArray(normales).setBuffer(posicion.getBuffer());
      primitiva.setAttribute("NORMAL", accessor);
      // Las tangentes que traía ya no corresponden a las normales nuevas: three las calcula.
      primitiva.setAttribute("TANGENT", null);
      generadas += 1;
    }
  }
  if (generadas) {
    avisos.push(
      "El modelo no traía normales: se generaron y puede verse facetado. Si la app permite exportar " +
        "con normales, vuelve a exportarlo.",
    );
  }
  normalizarNormales(doc);
}

/** Las normales que no miden 1 se normalizan; una de largo 0 (triángulo degenerado) apunta arriba. */
function normalizarNormales(doc) {
  const vistos = new Set();
  const n = [0, 0, 0];
  for (const malla of doc.getRoot().listMeshes()) {
    for (const primitiva of malla.listPrimitives()) {
      const accessor = primitiva.getAttribute("NORMAL");
      if (!accessor || vistos.has(accessor)) continue;
      vistos.add(accessor);
      for (let i = 0; i < accessor.getCount(); i += 1) {
        accessor.getElement(i, n);
        const largo = Math.hypot(n[0], n[1], n[2]);
        if (!Number.isFinite(largo) || largo < 1e-8) accessor.setElement(i, [0, 1, 0]);
        else if (Math.abs(largo - 1) > 1e-6) accessor.setElement(i, [n[0] / largo, n[1] / largo, n[2] / largo]);
      }
    }
  }
}

/** Paso 7: sin colores de vértice. Con textura se quitan; sin textura, el color se perdería. */
function quitarColoresDeVertice(doc) {
  for (const malla of doc.getRoot().listMeshes()) {
    for (const primitiva of malla.listPrimitives()) {
      const colores = primitiva.listSemantics().filter((s) => s.startsWith("COLOR_"));
      if (!colores.length) continue;
      if (!primitiva.getMaterial()?.getBaseColorTexture()) {
        throw new ErrorModelo(
          "El modelo trae el color pintado en los vértices y no en una textura: vuelve a exportarlo " +
            "con textura.",
        );
      }
      for (const semantica of colores) primitiva.setAttribute(semantica, null);
    }
  }
}

/**
 * Paso 10: `unlit` pasa a PBR. three carga un material `unlit` como MeshBasicMaterial, y el
 * exportador a USDZ omite esas mallas: el plato saldría vacío solo en el iPhone. Va antes de
 * `prune()`, que en un material `unlit` da NORMAL por no usada y la quitaría.
 */
function unlitAPbr(doc, avisos) {
  let convertidos = 0;
  for (const material of doc.getRoot().listMaterials()) {
    if (!material.getExtension("KHR_materials_unlit")) continue;
    material.setExtension("KHR_materials_unlit", null).setMetallicFactor(0).setRoughnessFactor(1);
    convertidos += 1;
  }
  if (convertidos) {
    avisos.push("El modelo venía sin iluminación (unlit); se convirtió para que funcione en iPhone.");
  }
}

/**
 * Se desechan todas las extensiones salvo KHR_texture_transform, y con eso se escribe sin Draco,
 * meshopt ni cuantización (S7).
 */
function desecharExtensiones(doc) {
  for (const extension of doc.getRoot().listExtensionsUsed()) {
    if (extension.extensionName !== EXTENSION_CONSERVADA) extension.dispose();
  }
}

/** Paso 11: más de un juego de UV en uso se deja, con un aviso. */
function avisarUvExtra(doc, avisos) {
  const hayMas = doc.getRoot().listMeshes()
    .some((m) => m.listPrimitives().some((p) => p.getAttribute("TEXCOORD_1")));
  if (hayMas) {
    avisos.push(
      "El modelo usa más de un juego de coordenadas de textura (UV); algunos visores solo usan el primero.",
    );
  }
}

/**
 * Paso 9: texturas JPEG (PNG si usan el alfa) de `lado` px o menos, una por una: así no se
 * descomprimen todas a la vez, como haría `textureCompress` (Promise.all).
 */
async function comprimirTexturas(doc, lado) {
  for (const textura of doc.getRoot().listTextures()) {
    const conAlfa = Boolean(getTextureChannelMask(textura) & TextureChannel.A);
    await compressTexture(textura, {
      encoder: sharp,
      targetFormat: conAlfa ? "png" : "jpeg",
      resize: [lado, lado],
      // En PNG, `quality` de sharp activa la paleta de 256 colores: va sin pérdida.
      quality: conAlfa ? undefined : CALIDAD_JPEG,
      limitInputPixels: true,
    });
  }
}

export async function optimizar(opciones) {
  const avisos = [];
  const bytes = new Uint8Array(await readFile(opciones.entrada));

  // 1. Validación de la entrada, con las excepciones de severidad.
  revisarAntes(bytes);
  await validar(bytes, { excepciones: EXCEPCIONES_VALIDADOR });

  // 2 y 3. Lectura con los decodificadores; KTX2 es un error.
  const doc = await leer(bytes);
  if (doc.getRoot().listTextures().some((t) => t.getMimeType() === "image/ktx2")) {
    throw new ErrorModelo("El modelo usa texturas KTX2: expórtalo con texturas JPG o PNG.");
  }

  // 4. Quitar compresión y cuantización, instancias y specular-glossiness; unir y soldar.
  // metalRough pasa specular-glossiness a metal y rugosidad sin perder la textura: el paso 10
  // desecha esa extensión, y three ya no la entiende.
  const conSpecGloss = doc.getRoot().listExtensionsUsed()
    .some((e) => e.extensionName === "KHR_materials_pbrSpecularGlossiness");
  await doc.transform(
    dequantize(), uninstance(), ...(conSpecGloss ? [metalRough()] : []), dedup(), flatten(), join(), weld(),
  );
  soloTriangulos(doc, avisos);
  unlitAPbr(doc, avisos);

  // 5. Triángulos. 7. Colores de vértice. 8. Lo que quedó sin usar.
  await simplificar(doc, opciones.triangulos, avisos);
  quitarColoresDeVertice(doc);
  await doc.transform(prune());

  // 6. Normales: después de simplificar, que necesita la malla soldada, y de `prune()`, para que
  // ninguna se pierda por no usada.
  asegurarNormales(doc, avisos);

  // El resto del paso 10, el 11 y el 12 van antes de la copia del paso 9: no tocan las
  // texturas, y así la copia del reintento ya los trae hechos.
  desecharExtensiones(doc);
  avisarUvExtra(doc, avisos);
  await doc.transform(center({ pivot: "below" }));

  // 9. Texturas, guardando antes una copia (`doc.clone()` lanza un error en 4.5.1).
  sharp.concurrency(1);
  sharp.cache(false);
  const ladoOriginal = ladoMayorTexturas(doc);
  const copia = cloneDocument(doc);
  await comprimirTexturas(doc, opciones.textura);

  // 13. Escribir. Si pesa más del objetivo, el paso 9 se repite sobre la copia, a la mitad del lado.
  let final = doc;
  let salida = await (await crearIO()).writeBinary(doc);
  const ladoPrimero = ladoMayorTexturas(doc);
  if (salida.byteLength > opciones.pesoObjetivo && ladoPrimero >= LADO_MINIMO_REINTENTO * 2) {
    const lado = Math.floor(ladoPrimero / 2);
    await comprimirTexturas(copia, lado);
    final = copia;
    salida = await (await crearIO()).writeBinary(copia);
    avisos.push(
      `Las texturas se bajaron a ${miles(lado)} px para que el modelo pese menos de ` +
        `${megas(opciones.pesoObjetivo)} MB.`,
    );
  } else if (ladoOriginal > ladoPrimero) {
    avisos.push(`Las texturas se redujeron de ${miles(ladoOriginal)} a ${miles(ladoPrimero)} px.`);
  }
  if (salida.byteLength > opciones.pesoMaximo) {
    throw new ErrorModelo(
      `El modelo optimizado pesa ${megas(salida.byteLength)} MB; el máximo es ` +
        `${megas(opciones.pesoMaximo)} MB. Exporta el escaneo con menos detalle o texturas más pequeñas.`,
    );
  }

  // 14. Medidas. 15. La salida pasa el validador SIN excepciones.
  const medidas = medir(final);
  avisos.push(...avisosDeMedida(medidas));
  await validar(salida, { entrada: false });
  await writeFile(opciones.salida, salida);
  return informe(final, salida, medidas, avisos);
}

// --- escalar ---------------------------------------------------------------------

/**
 * Reescala el GLB vigente a la medida real de un eje (S9): la escala es pareja y queda horneada
 * en los vértices, la base vuelve a y = 0 y centrada, y las texturas pasan tal cual (D6).
 */
export async function escalar(opciones) {
  const bytes = new Uint8Array(await readFile(opciones.entrada));
  const doc = await leer(bytes);
  const escena = escenaDe(doc);
  // s = cm / 100 / medida actual del eje, en metros y sin redondear.
  const { min, max } = getBounds(escena);
  const actual = max[EJES[opciones.eje]] - min[EJES[opciones.eje]];
  if (!(actual > 0)) {
    throw new ErrorModelo(`El modelo no tiene ${opciones.eje}: no se puede reescalar por esa medida.`);
  }
  const factor = opciones.cm / 100 / actual;

  const raiz = doc.createNode("Escala").setScale([factor, factor, factor]);
  for (const hijo of escena.listChildren()) raiz.addChild(hijo);
  escena.addChild(raiz);
  await doc.transform(flatten());
  for (const nodo of escena.listChildren()) {
    const malla = nodo.getMesh();
    // Una malla compartida por dos nodos se hornearía dos veces: cada nodo se lleva la suya.
    if (malla && malla.listParents().filter((p) => p.propertyType === "Node").length > 1) {
      nodo.setMesh(malla.clone());
    }
    clearNodeTransform(nodo);
  }
  await doc.transform(prune(), center({ pivot: "below" }));
  desecharExtensiones(doc);

  const salida = await (await crearIO()).writeBinary(doc);
  const medidas = medir(doc);
  await validar(salida, { entrada: false });
  await writeFile(opciones.salida, salida);
  return informe(doc, salida, medidas, avisosDeMedida(medidas));
}

function informe(doc, salida, { ancho, fondo, alto }, avisos) {
  return {
    ok: true,
    medidas_cm: { ancho, fondo, alto },
    triangulos: contarTriangulos(doc),
    textura_px: ladoMayorTexturas(doc),
    peso: salida.byteLength,
    avisos,
  };
}

// --- Línea de comandos -----------------------------------------------------------

function entero(valor, nombre, minimo = 1) {
  const numero = Number(valor);
  if (!Number.isInteger(numero) || numero < minimo) throw new Error(`--${nombre} debe ser un entero ≥ ${minimo}`);
  return numero;
}

export function leerArgumentos(argv) {
  const { values, positionals } = parseArgs({
    args: argv,
    allowPositionals: true,
    options: {
      entrada: { type: "string" },
      salida: { type: "string" },
      triangulos: { type: "string", default: "50000" },
      textura: { type: "string", default: "2048" },
      "peso-objetivo": { type: "string", default: String(5 * 1024 * 1024) },
      "peso-maximo": { type: "string", default: String(10 * 1024 * 1024) },
      eje: { type: "string" },
      cm: { type: "string" },
    },
  });
  const [operacion] = positionals;
  if (!["optimizar", "escalar"].includes(operacion)) throw new Error("La operación debe ser optimizar o escalar");
  if (!values.entrada || !values.salida) throw new Error("Faltan --entrada o --salida");
  const opciones = { operacion, entrada: values.entrada, salida: values.salida };
  if (operacion === "optimizar") {
    return {
      ...opciones,
      triangulos: entero(values.triangulos, "triangulos"),
      textura: entero(values.textura, "textura", 16),
      pesoObjetivo: entero(values["peso-objetivo"], "peso-objetivo"),
      pesoMaximo: entero(values["peso-maximo"], "peso-maximo"),
    };
  }
  const cm = Number(values.cm);
  if (!(values.eje in EJES)) throw new Error("--eje debe ser ancho, fondo o alto");
  if (!Number.isFinite(cm) || cm <= 0) throw new Error("--cm debe ser un número mayor que 0");
  return { ...opciones, eje: values.eje, cm };
}

function responder(objeto) {
  process.stdout.write(`${JSON.stringify(objeto)}\n`);
}

async function principal() {
  let opciones;
  try {
    opciones = leerArgumentos(process.argv.slice(2));
  } catch (error) {
    console.error(error);
    responder({ ok: false, error: `El procesador recibió argumentos no válidos: ${error.message}.` });
    process.exitCode = 1;
    return;
  }
  const inicio = Date.now();
  try {
    const resultado = opciones.operacion === "optimizar" ? await optimizar(opciones) : await escalar(opciones);
    console.error(`[procesar-modelo] ${opciones.operacion} listo en ${Date.now() - inicio} ms`);
    responder(resultado);
  } catch (error) {
    console.error(error);
    const mensaje = error instanceof ErrorModelo
      ? error.message
      : "No se pudo procesar el modelo por un error inesperado. Vuelve a exportarlo desde la app; si " +
        "sigue fallando, avisa a quien administra el servidor.";
    responder({ ok: false, error: mensaje });
    process.exitCode = 1;
  }
}

// Se ejecuta solo como programa; las pruebas importan las funciones sin correrlo.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await principal();
}

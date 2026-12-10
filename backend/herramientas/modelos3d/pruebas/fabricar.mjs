/**
 * SPEC-026: modelos de prueba armados en memoria con @gltf-transform/core y sharp, sin archivos
 * binarios en el repositorio.
 *
 * También sirve como programa para el recorrido del cliente (R4, etapa 6), que necesita un GLB
 * con Draco:
 *   node pruebas/fabricar.mjs draco <salida.glb>
 */

import { writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";

import { Document, NodeIO } from "@gltf-transform/core";
import {
  ALL_EXTENSIONS,
  EXTMeshoptCompression,
  EXTTextureWebP,
  KHRDracoMeshCompression,
  KHRMaterialsPBRSpecularGlossiness,
  KHRMaterialsUnlit,
  KHRTextureBasisu,
} from "@gltf-transform/extensions";
import { quantize } from "@gltf-transform/functions";
import draco3d from "draco3dgltf";
import { MeshoptDecoder, MeshoptEncoder } from "meshoptimizer";
import sharp from "sharp";

// Las seis caras de una caja: normal y los dos ejes que la recorren.
const CARAS = [
  [[1, 0, 0], [0, 0, -1], [0, 1, 0]],
  [[-1, 0, 0], [0, 0, 1], [0, 1, 0]],
  [[0, 1, 0], [1, 0, 0], [0, 0, -1]],
  [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
  [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
  [[0, 0, -1], [-1, 0, 0], [0, 1, 0]],
];

/** Un documento vacío con su escena, un nodo y un buffer. */
export function documento() {
  const doc = new Document();
  const buffer = doc.createBuffer();
  const escena = doc.createScene("Escena");
  doc.getRoot().setDefaultScene(escena);
  return { doc, buffer, escena };
}

function primitivaDesdeArreglos(doc, buffer, { posiciones, normales, uvs, indices }) {
  const primitiva = doc.createPrimitive()
    .setAttribute("POSITION", doc.createAccessor().setType("VEC3").setArray(posiciones).setBuffer(buffer));
  if (normales) {
    primitiva.setAttribute("NORMAL", doc.createAccessor().setType("VEC3").setArray(normales).setBuffer(buffer));
  }
  if (uvs) {
    primitiva.setAttribute("TEXCOORD_0", doc.createAccessor().setType("VEC2").setArray(uvs).setBuffer(buffer));
  }
  if (indices) primitiva.setIndices(doc.createAccessor().setType("SCALAR").setArray(indices).setBuffer(buffer));
  return primitiva;
}

/**
 * Una caja de `x` × `y` × `z` METROS, con normales, UV e índices, centrada en el origen.
 * Opciones: `normales: false` la arma sin NORMAL; `desplazar` la mueve (para probar el centrado).
 */
export function caja({ x = 0.2, y = 0.1, z = 0.3, normales = true, desplazar = [0, 0, 0] } = {}) {
  const { doc, buffer, escena } = documento();
  const mitad = [x / 2, y / 2, z / 2];
  const posiciones = [];
  const listaNormales = [];
  const uvs = [];
  const indices = [];
  for (const [n, u, v] of CARAS) {
    const base = posiciones.length / 3;
    for (const [su, sv] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
      for (let i = 0; i < 3; i += 1) posiciones.push((n[i] + su * u[i] + sv * v[i]) * mitad[i] + desplazar[i]);
      listaNormales.push(...n);
      uvs.push((su + 1) / 2, (1 - sv) / 2);
    }
    indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }
  const primitiva = primitivaDesdeArreglos(doc, buffer, {
    posiciones: new Float32Array(posiciones),
    normales: normales ? new Float32Array(listaNormales) : null,
    uvs: new Float32Array(uvs),
    indices: new Uint16Array(indices),
  });
  const material = doc.createMaterial("Plato").setBaseColorFactor([0.8, 0.5, 0.3, 1]);
  primitiva.setMaterial(material);
  const malla = doc.createMesh("Caja").addPrimitive(primitiva);
  escena.addChild(doc.createNode("Caja").setMesh(malla));
  return { doc, buffer, escena, malla, primitiva, material };
}

/**
 * Una esfera UV de radio `radio` con `segmentos` × `anillos`: 2 × segmentos × (anillos − 1)
 * triángulos. Con 400 × 251 son 200.000.
 */
export function esfera({ radio = 0.12, segmentos = 400, anillos = 251 } = {}) {
  const { doc, buffer, escena } = documento();
  const posiciones = [];
  const normales = [];
  const uvs = [];
  for (let a = 0; a <= anillos; a += 1) {
    const theta = (a / anillos) * Math.PI;
    for (let s = 0; s <= segmentos; s += 1) {
      const phi = (s / segmentos) * 2 * Math.PI;
      const n = [Math.sin(theta) * Math.cos(phi), Math.cos(theta), Math.sin(theta) * Math.sin(phi)];
      normales.push(...n);
      posiciones.push(...n.map((c) => c * radio));
      uvs.push(s / segmentos, a / anillos);
    }
  }
  const indices = [];
  const fila = segmentos + 1;
  for (let a = 0; a < anillos; a += 1) {
    for (let s = 0; s < segmentos; s += 1) {
      const i = a * fila + s;
      if (a !== 0) indices.push(i, i + 1, i + fila);
      if (a !== anillos - 1) indices.push(i + 1, i + fila + 1, i + fila);
    }
  }
  const primitiva = primitivaDesdeArreglos(doc, buffer, {
    posiciones: new Float32Array(posiciones),
    normales: new Float32Array(normales),
    uvs: new Float32Array(uvs),
    indices: new Uint32Array(indices),
  });
  primitiva.setMaterial(doc.createMaterial("Plato"));
  const malla = doc.createMesh("Esfera").addPrimitive(primitiva);
  escena.addChild(doc.createNode("Esfera").setMesh(malla));
  return { doc, buffer, escena, malla, primitiva };
}

// --- Texturas --------------------------------------------------------------------

/**
 * Un tablero de 2 × 2 cuadros ampliado: pesa poco aunque sea grande, y no es de un solo color
 * (`prune` cambia una textura lisa por el color del material).
 */
export async function imagen({ ancho = 64, alto = 64, formato = "png", alfa = false } = {}) {
  const canales = alfa ? 4 : 3;
  const cuadros = alfa
    ? [200, 120, 40, 255, 40, 120, 200, 128, 40, 120, 200, 64, 200, 120, 40, 255]
    : [200, 120, 40, 40, 120, 200, 40, 120, 200, 200, 120, 40];
  const lienzo = sharp(Buffer.from(cuadros), { raw: { width: 2, height: 2, channels: canales } })
    .resize(ancho, alto, { kernel: "nearest" });
  return new Uint8Array(await lienzo.toFormat(formato).toBuffer());
}

/** Puro ruido: no se comprime, y sirve para pasarse del peso objetivo. */
export async function ruido({ ancho = 4096, alto = 4096 } = {}) {
  const lienzo = sharp({
    create: { width: ancho, height: alto, channels: 3, noise: { type: "gaussian", mean: 128, sigma: 60 } },
  });
  return new Uint8Array(await lienzo.jpeg({ quality: 95 }).toBuffer());
}

export function texturaBase(doc, material, datos, mime = "image/png") {
  if (mime === "image/webp") doc.createExtension(EXTTextureWebP).setRequired(true);
  const textura = doc.createTexture("Base").setImage(datos).setMimeType(mime);
  material.setBaseColorTexture(textura);
  return textura;
}

// --- Variantes de material ----------------------------------------------------

export function hacerUnlit(doc, material) {
  const extension = doc.createExtension(KHRMaterialsUnlit);
  material.setExtension("KHR_materials_unlit", extension.createUnlit());
}

export function hacerSpecGloss(doc, material, textura) {
  const extension = doc.createExtension(KHRMaterialsPBRSpecularGlossiness);
  const specGloss = extension.createPBRSpecularGlossiness()
    .setDiffuseFactor([1, 1, 1, 1])
    .setDiffuseTexture(textura)
    .setSpecularFactor([0.2, 0.2, 0.2])
    .setGlossinessFactor(0.5);
  material.setBaseColorTexture(null).setExtension("KHR_materials_pbrSpecularGlossiness", specGloss);
}

/** COLOR_0 en cada vértice de la primitiva. */
export function conColores(doc, buffer, primitiva) {
  const cantidad = primitiva.getAttribute("POSITION").getCount();
  const colores = new Float32Array(cantidad * 4).fill(1);
  primitiva.setAttribute("COLOR_0", doc.createAccessor().setType("VEC4").setArray(colores).setBuffer(buffer));
}

/** Las normales con otro largo (escaneos reales que el validador marca como error, S25). */
export function normalesLargas(primitiva, factor = 1.7) {
  const normal = primitiva.getAttribute("NORMAL");
  const n = [0, 0, 0];
  for (let i = 0; i < normal.getCount(); i += 1) {
    normal.getElement(i, n);
    normal.setElement(i, n.map((c) => c * factor));
  }
}

// --- Escritura -----------------------------------------------------------------

/**
 * El GLB del documento. `draco`, `meshopt` o `cuantizar` lo comprimen como lo haría una app de
 * escaneo (o gltf-transform con sus opciones por defecto).
 */
export async function glb(doc, { draco = false, meshopt = false, cuantizar = false } = {}) {
  const dependencias = {};
  if (draco) {
    doc.createExtension(KHRDracoMeshCompression).setRequired(true);
    dependencias["draco3d.encoder"] = await draco3d.createEncoderModule();
  }
  if (meshopt) {
    await MeshoptEncoder.ready;
    doc.createExtension(EXTMeshoptCompression).setRequired(true)
      .setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
    dependencias["meshopt.encoder"] = MeshoptEncoder;
    dependencias["meshopt.decoder"] = MeshoptDecoder;
  }
  if (cuantizar) await doc.transform(quantize());
  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies(dependencias);
  return io.writeBinary(doc);
}

/** Lee el JSON de un GLB, lo cambia con `cambiar` y vuelve a armar el contenedor. */
export function editarJson(bytes, cambiar) {
  const vista = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const largoJson = vista.getUint32(12, true);
  const json = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + largoJson)));
  const resto = bytes.subarray(20 + largoJson);
  cambiar(json);
  let crudo = new TextEncoder().encode(JSON.stringify(json));
  const relleno = (4 - (crudo.length % 4)) % 4;
  crudo = Uint8Array.from([...crudo, ...new Array(relleno).fill(0x20)]);
  const salida = new Uint8Array(12 + 8 + crudo.length + resto.length);
  const escritor = new DataView(salida.buffer);
  escritor.setUint32(0, 0x46546c67, true);
  escritor.setUint32(4, 2, true);
  escritor.setUint32(8, salida.length, true);
  escritor.setUint32(12, crudo.length, true);
  escritor.setUint32(16, 0x4e4f534a, true);
  salida.set(crudo, 20);
  salida.set(resto, 20 + crudo.length);
  return salida;
}

/** Una caja con una textura KTX2 de mentira (la extensión basta para el rechazo, S4). */
export async function conKtx2() {
  const { doc, material } = caja();
  doc.createExtension(KHRTextureBasisu).setRequired(true);
  const textura = doc.createTexture("Ktx2").setImage(new Uint8Array([0xab, 0x4b, 0x54, 0x58])).setMimeType("image/ktx2");
  material.setBaseColorTexture(textura);
  return glb(doc);
}

// --- Programa: el GLB con Draco del recorrido del cliente (R4) -----------------

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [, , tipo, salida] = process.argv;
  if (tipo !== "draco" || !salida) {
    console.error("Uso: node pruebas/fabricar.mjs draco <salida.glb>");
    process.exitCode = 1;
  } else {
    const { doc } = caja({ x: 0.26, y: 0.07, z: 0.26 });
    await writeFile(salida, await glb(doc, { draco: true }));
    console.error(`GLB con Draco escrito en ${salida}`);
  }
}

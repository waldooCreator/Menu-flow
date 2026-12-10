/**
 * SPEC-026 — Pruebas del optimizador (`npm test` en backend/herramientas/modelos3d/).
 *
 * Corren el programa de verdad, como lo llama Django (una línea JSON por stdout), sobre GLB
 * fabricados en memoria (`fabricar.mjs`), y revisan la salida con gltf-transform y con
 * gltf-validator SIN excepciones de severidad.
 */

import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

import { ImageUtils, NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { getBounds } from "@gltf-transform/functions";
import { validateBytes } from "gltf-validator";

import * as fabricar from "./fabricar.mjs";

const ejecutarArchivo = promisify(execFile);
const SCRIPT = fileURLToPath(new URL("../procesar-modelo.mjs", import.meta.url));
const MB = 1024 * 1024;
const CLAVES_CONTRATO = ["avisos", "medidas_cm", "ok", "peso", "textura_px", "triangulos"];
const PROHIBIDAS = [
  "KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization", "KHR_texture_basisu",
  "EXT_texture_webp", "KHR_materials_unlit", "KHR_materials_pbrSpecularGlossiness",
];

let carpeta;
let contador = 0;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);

before(async () => {
  carpeta = await mkdtemp(join(tmpdir(), "spec026-node-"));
});
after(async () => {
  await rm(carpeta, { recursive: true, force: true });
});

/** Corre el programa como lo hace Django. Devuelve {codigo, respuesta, salida, stderr}. */
async function procesar(operacion, bytes, argumentos = []) {
  contador += 1;
  const entrada = join(carpeta, `entrada-${contador}.glb`);
  const salida = join(carpeta, `salida-${contador}.glb`);
  await writeFile(entrada, bytes);
  let codigo = 0;
  let stdout;
  let stderr;
  try {
    ({ stdout, stderr } = await ejecutarArchivo(
      process.execPath, [SCRIPT, operacion, "--entrada", entrada, "--salida", salida, ...argumentos],
      { maxBuffer: 16 * MB },
    ));
  } catch (error) {
    ({ stdout, stderr, code: codigo } = error);
  }
  const lineas = stdout.trim().split("\n");
  assert.equal(lineas.length, 1, `stdout debe ser una sola línea JSON, y fue:\n${stdout}`);
  const respuesta = JSON.parse(lineas[0]);
  return { codigo, respuesta, salida, stderr };
}

async function optimizar(bytes, argumentos = []) {
  return procesar("optimizar", bytes, ["--triangulos", "50000", "--textura", "2048", ...argumentos]);
}

async function exitoso(resultado) {
  assert.equal(resultado.codigo, 0, resultado.stderr);
  assert.equal(resultado.respuesta.ok, true);
  assert.deepEqual(Object.keys(resultado.respuesta).sort(), CLAVES_CONTRATO);
  const bytes = new Uint8Array(await readFile(resultado.salida));
  assert.equal(resultado.respuesta.peso, bytes.byteLength);
  await validaSinErrores(bytes); // toda salida, sin excepciones de severidad
  return { bytes, doc: await io.readBinary(bytes), ...resultado.respuesta };
}

function fallido(resultado, fragmento) {
  assert.equal(resultado.codigo, 1);
  assert.equal(resultado.respuesta.ok, false);
  assert.match(resultado.respuesta.error, fragmento);
}

/** Toda salida pasa gltf-validator sin excepciones de severidad. */
async function validaSinErrores(bytes) {
  const informe = await validateBytes(bytes, { maxIssues: 0, writeTimestamp: false });
  const errores = informe.issues.messages.filter((m) => m.severity === 0);
  assert.equal(informe.issues.numErrors, 0, JSON.stringify(errores));
}

/** S7: lo que exige el perfil de salida, sobre el documento ya optimizado. */
function cumpleS7(doc, { triangulos = 50000 } = {}) {
  const raiz = doc.getRoot();
  const usadas = raiz.listExtensionsUsed().map((e) => e.extensionName);
  for (const prohibida of PROHIBIDAS) assert.ok(!usadas.includes(prohibida), `trae ${prohibida}`);
  for (const material of raiz.listMaterials()) {
    assert.equal(material.getExtension("KHR_materials_unlit"), null);
  }
  let total = 0;
  for (const malla of raiz.listMeshes()) {
    for (const primitiva of malla.listPrimitives()) {
      assert.ok(primitiva.getAttribute("NORMAL"), "una primitiva sin NORMAL");
      assert.equal(primitiva.getAttribute("COLOR_0"), null);
      total += (primitiva.getIndices()?.getCount() ?? primitiva.getAttribute("POSITION").getCount()) / 3;
    }
  }
  assert.ok(total <= triangulos * 1.1, `${total} triángulos`);
  for (const textura of raiz.listTextures()) {
    assert.ok(["image/jpeg", "image/png"].includes(textura.getMimeType()), textura.getMimeType());
    assert.ok(Math.max(...ImageUtils.getSize(textura.getImage(), textura.getMimeType())) <= 2048);
  }
  const { min, max } = getBounds(raiz.getDefaultScene());
  assert.ok(Math.abs(min[1]) < 1e-5, `la base queda en y = ${min[1]}`);
  assert.ok(Math.abs(min[0] + max[0]) < 1e-5 && Math.abs(min[2] + max[2]) < 1e-5, "no queda centrado");
}

function texturas(doc) {
  return doc.getRoot().listTextures().map((t) => ({
    mime: t.getMimeType(), lado: Math.max(...ImageUtils.getSize(t.getImage(), t.getMimeType())),
  }));
}

describe("optimizar: medidas y contrato", () => {
  test("una caja de X = 20, Y = 10 y Z = 30 cm mide ancho 20 × fondo 30 × alto 10 (S8)", async () => {
    const { doc } = fabricar.caja({ x: 0.2, y: 0.1, z: 0.3, desplazar: [0.5, 0.3, -0.2] });
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    assert.deepEqual(resultado.medidas_cm, { ancho: 20, fondo: 30, alto: 10 });
    assert.equal(resultado.triangulos, 12);
    assert.deepEqual(resultado.avisos, ["El modelo no es redondo o algo sobresale: mide la parte más ancha."]);
    cumpleS7(resultado.doc);
  });

  test("una medida imposible para un plato da un aviso, sin impedir el resultado", async () => {
    const { doc } = fabricar.caja({ x: 1.2, y: 0.1, z: 1.2 });
    const { avisos } = await exitoso(await optimizar(await fabricar.glb(doc)));
    assert.equal(avisos.filter((a) => a.startsWith("La medida parece imposible")).length, 2);
    assert.match(avisos[0], /el ancho es de 120,0 cm/);
  });

  test("argumentos no válidos responden con el JSON de error y salen con 1", async () => {
    const { doc } = fabricar.caja();
    fallido(await procesar("optimizar", await fabricar.glb(doc), ["--triangulos", "muchos"]), /argumentos no válidos/);
    fallido(await procesar("comprimir", await fabricar.glb(doc)), /argumentos no válidos/);
  });

  test("un archivo que no es GLB es un error en palabras", async () => {
    fallido(await optimizar(new TextEncoder().encode("esto no es un modelo")), /no es un GLB|errores de formato/);
  });
});

describe("optimizar: perfil de salida (S7)", () => {
  for (const compresion of ["draco", "meshopt", "cuantizar"]) {
    test(`una entrada con ${compresion} sale sin esa extensión`, async () => {
      const { doc } = fabricar.caja({ x: 0.26, y: 0.07, z: 0.26 });
      const resultado = await exitoso(await optimizar(await fabricar.glb(doc, { [compresion]: true })));
      cumpleS7(resultado.doc);
      assert.equal(resultado.medidas_cm.ancho, 26);
    });
  }

  test("una textura de 4096 px sale de 2048 en JPEG, y con alfa en PNG", async () => {
    const opaca = fabricar.caja();
    fabricar.texturaBase(opaca.doc, opaca.material, await fabricar.imagen({ ancho: 4096, alto: 4096 }));
    const resultado = await exitoso(await optimizar(await fabricar.glb(opaca.doc)));
    assert.deepEqual(texturas(resultado.doc), [{ mime: "image/jpeg", lado: 2048 }]);
    assert.equal(resultado.textura_px, 2048);
    assert.ok(resultado.avisos.includes("Las texturas se redujeron de 4.096 a 2.048 px."));
    cumpleS7(resultado.doc);

    const conAlfa = fabricar.caja();
    conAlfa.material.setAlphaMode("BLEND");
    fabricar.texturaBase(conAlfa.doc, conAlfa.material, await fabricar.imagen({ ancho: 4096, alto: 2048, alfa: true }));
    const transparente = await exitoso(await optimizar(await fabricar.glb(conAlfa.doc)));
    assert.deepEqual(texturas(transparente.doc), [{ mime: "image/png", lado: 2048 }]);
  });

  test("una textura WebP sale en JPEG", async () => {
    const { doc, material } = fabricar.caja();
    fabricar.texturaBase(doc, material, await fabricar.imagen({ formato: "webp" }), "image/webp");
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    assert.deepEqual(texturas(resultado.doc), [{ mime: "image/jpeg", lado: 64 }]);
    cumpleS7(resultado.doc);
  });

  test("un modelo de 200 k triángulos queda en 55 k o menos", async () => {
    const { doc } = fabricar.esfera();
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    assert.ok(resultado.triangulos <= 55000, `${resultado.triangulos} triángulos`);
    assert.ok(resultado.avisos.some((a) => /^Se redujo de 200\.000 a [\d.]+ triángulos\.$/.test(a)), resultado.avisos);
    cumpleS7(resultado.doc);
    assert.ok(Math.abs(resultado.medidas_cm.ancho - 24) <= 0.2, `ancho ${resultado.medidas_cm.ancho}`);
  });

  test("una entrada unlit sale sin la extensión, con metallic 0 y roughness 1", async () => {
    const { doc, material } = fabricar.caja();
    material.setMetallicFactor(1).setRoughnessFactor(0.2);
    fabricar.texturaBase(doc, material, await fabricar.imagen());
    fabricar.hacerUnlit(doc, material);
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    const [salida] = resultado.doc.getRoot().listMaterials();
    assert.equal(salida.getMetallicFactor(), 0);
    assert.equal(salida.getRoughnessFactor(), 1);
    assert.ok(salida.getBaseColorTexture(), "perdió la textura base");
    assert.ok(resultado.avisos.includes("El modelo venía sin iluminación (unlit); se convirtió para que funcione en iPhone."));
    cumpleS7(resultado.doc);
  });

  test("una entrada sin NORMAL sale con NORMAL, y con el aviso", async () => {
    const { doc } = fabricar.caja({ normales: false });
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    assert.ok(resultado.avisos.some((a) => a.startsWith("El modelo no traía normales")));
    cumpleS7(resultado.doc);
  });

  test("una entrada specular-glossiness sale con baseColorTexture", async () => {
    const { doc, material } = fabricar.caja();
    const textura = fabricar.texturaBase(doc, material, await fabricar.imagen());
    fabricar.hacerSpecGloss(doc, material, textura);
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc)));
    const [salida] = resultado.doc.getRoot().listMaterials();
    assert.ok(salida.getBaseColorTexture(), "perdió la textura difusa");
    cumpleS7(resultado.doc);
  });

  test("con textura, COLOR_0 se quita; solo con colores de vértice es un error", async () => {
    const conTextura = fabricar.caja();
    fabricar.texturaBase(conTextura.doc, conTextura.material, await fabricar.imagen());
    fabricar.conColores(conTextura.doc, conTextura.buffer, conTextura.primitiva);
    cumpleS7((await exitoso(await optimizar(await fabricar.glb(conTextura.doc)))).doc);

    const sinTextura = fabricar.caja();
    fabricar.conColores(sinTextura.doc, sinTextura.buffer, sinTextura.primitiva);
    fallido(await optimizar(await fabricar.glb(sinTextura.doc)), /vuelve a exportarlo con textura/);
  });
});

describe("optimizar: peso", () => {
  test("una textura de ruido que pasa del objetivo repite las texturas sobre la copia y sale de 1024", async () => {
    const { doc, material } = fabricar.caja();
    fabricar.texturaBase(doc, material, await fabricar.ruido(), "image/jpeg");
    const resultado = await exitoso(await optimizar(await fabricar.glb(doc), [
      "--peso-objetivo", String(1 * MB), "--peso-maximo", String(10 * MB),
    ]));
    assert.deepEqual(texturas(resultado.doc), [{ mime: "image/jpeg", lado: 1024 }]);
    assert.ok(resultado.peso <= 1 * MB, `${resultado.peso} bytes`);
    assert.ok(resultado.avisos.some((a) => a.startsWith("Las texturas se bajaron a 1.024 px")), resultado.avisos);
    cumpleS7(resultado.doc);
  });

  test("por encima del peso máximo es un error", async () => {
    const { doc, material } = fabricar.caja();
    fabricar.texturaBase(doc, material, await fabricar.ruido({ ancho: 1024, alto: 1024 }), "image/jpeg");
    fallido(await optimizar(await fabricar.glb(doc), [
      "--peso-objetivo", "1000", "--peso-maximo", "2000",
    ]), /pesa [0-9,]+ MB; el máximo es 0,0 MB/);
  });
});

describe("optimizar: escaneos imperfectos y archivos peligrosos", () => {
  test("mínimos y máximos mal declarados y normales que no miden 1 pasan, y la salida valida (S25)", async () => {
    const { doc, primitiva } = fabricar.caja();
    fabricar.normalesLargas(primitiva);
    const bytes = fabricar.editarJson(await fabricar.glb(doc), (json) => {
      json.accessors[0].min = [-9, -9, -9];
      json.accessors[0].max = [0.01, 0.01, 0.01];
    });
    const informe = await validateBytes(bytes, { writeTimestamp: false });
    const codigos = new Set(informe.issues.messages.filter((m) => m.severity === 0).map((m) => m.code));
    assert.ok(codigos.has("ACCESSOR_VECTOR3_NON_UNIT") && codigos.has("ACCESSOR_MIN_MISMATCH"), [...codigos]);

    const resultado = await exitoso(await optimizar(bytes));
    const normal = resultado.doc.getRoot().listMeshes()[0].listPrimitives()[0].getAttribute("NORMAL");
    const n = [0, 0, 0];
    for (let i = 0; i < normal.getCount(); i += 1) {
      normal.getElement(i, n);
      assert.ok(Math.abs(Math.hypot(...n) - 1) < 1e-5);
    }
  });

  test("una uri externa es un error (S3)", async () => {
    const { doc } = fabricar.caja();
    const bytes = fabricar.editarJson(await fabricar.glb(doc), (json) => {
      json.images = [{ uri: "../../../../etc/passwd.png" }];
      json.textures = [{ source: 0 }];
      json.materials[0].pbrMetallicRoughness.baseColorTexture = { index: 0 };
    });
    fallido(await optimizar(bytes), /archivos externos/);
  });

  test("una textura KTX2 es un error con su nombre (S4)", async () => {
    fallido(await optimizar(await fabricar.conKtx2()), /KTX2/);
  });
});

describe("escalar (S9)", () => {
  test("ancho = 26 da 26,0 y las otras dos en proporción, apoyado en y = 0 y centrado", async () => {
    const { doc, material } = fabricar.caja({ x: 0.2, y: 0.1, z: 0.3 });
    fabricar.texturaBase(doc, material, await fabricar.imagen({ ancho: 128, alto: 128, formato: "jpeg" }), "image/jpeg");
    const optimizado = await exitoso(await optimizar(await fabricar.glb(doc)));
    const imagenAntes = optimizado.doc.getRoot().listTextures()[0].getImage();

    const resultado = await exitoso(await procesar("escalar", optimizado.bytes, ["--eje", "ancho", "--cm", "26"]));
    assert.deepEqual(resultado.medidas_cm, { ancho: 26, fondo: 39, alto: 13 });
    assert.equal(resultado.triangulos, optimizado.triangulos);
    // Las texturas pasan tal cual: no se vuelven a comprimir.
    assert.deepEqual(resultado.doc.getRoot().listTextures()[0].getImage(), imagenAntes);
    // La escala queda en los vértices, no en un nodo.
    for (const nodo of resultado.doc.getRoot().listNodes()) assert.deepEqual(nodo.getScale(), [1, 1, 1]);
    cumpleS7(resultado.doc);
  });

  test("por el alto, y con una malla usada por dos nodos, también queda parejo", async () => {
    const { doc, escena, malla } = fabricar.caja({ x: 0.2, y: 0.1, z: 0.2 });
    escena.addChild(doc.createNode("Copia").setMesh(malla).setTranslation([0.3, 0, 0]));
    const bytes = await fabricar.glb(doc);
    const resultado = await exitoso(await procesar("escalar", bytes, ["--eje", "alto", "--cm", "5"]));
    assert.deepEqual(resultado.medidas_cm, { ancho: 25, fondo: 10, alto: 5 });
  });

  test("un eje sin medida o un cm no válido es un error", async () => {
    const { doc } = fabricar.caja();
    fallido(await procesar("escalar", await fabricar.glb(doc), ["--eje", "diagonal", "--cm", "26"]), /argumentos no válidos/);
    fallido(await procesar("escalar", await fabricar.glb(doc), ["--eje", "ancho", "--cm", "-3"]), /argumentos no válidos/);
  });
});

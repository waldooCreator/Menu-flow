// SPEC-026, etapa 0.B: mide un GLB (caja en cm) sin cambiarlo. Uso: node medir.mjs modelo.glb …
import { NodeIO } from "@gltf-transform/core";
import { getBounds } from "@gltf-transform/functions";

const io = new NodeIO();
for (const ruta of process.argv.slice(2)) {
  const documento = await io.read(ruta);
  const escena = documento.getRoot().getDefaultScene() ?? documento.getRoot().listScenes()[0];
  const { min, max } = getBounds(escena);
  const cm = max.map((v, i) => ((v - min[i]) * 100).toFixed(1));
  const triangulos = documento.getRoot().listMeshes()
    .flatMap((m) => m.listPrimitives())
    .reduce((n, p) => n + (p.getIndices()?.getCount() ?? p.getAttribute("POSITION").getCount()) / 3, 0);
  console.log(`${ruta}: ancho ${cm[0]} × alto ${cm[1]} × fondo ${cm[2]} cm · ${Math.round(triangulos)} triángulos · base en y=${(min[1] * 100).toFixed(1)} cm`);
}

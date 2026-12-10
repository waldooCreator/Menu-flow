#!/usr/bin/env bash
# SPEC-026, etapa 0.B: baja los modelos de muestra y los deja como GLB en modelos/.
set -euo pipefail
cd "$(dirname "$0")"
MUESTRAS=(croissant carrot_cake strawberry_chocolate_cake hamburger_buns)
python3 -I descargar-muestras.py "${MUESTRAS[@]}"
mkdir -p modelos
for m in "${MUESTRAS[@]}"; do
  npx gltf-transform copy "fuentes/$m/$m.gltf" "modelos/$m.glb"
done
ls -la modelos

#!/usr/bin/env bash
# Deja el programa que imprime abriéndose solo, como servicio del usuario
# (systemd). No necesita permiso de administrador.
set -euo pipefail

aqui="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
destino="${XDG_DATA_HOME:-$HOME/.local/share}/menuflow-impresion"
servicios="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

python="$(command -v python3)" || { echo "Falta Python 3. Instálelo y vuelva a intentar."; exit 1; }
command -v systemctl >/dev/null || { echo "Este sistema no usa systemd. Vea LEAME.md."; exit 1; }

# A una carpeta fija: así se puede borrar lo descargado.
mkdir -p "$destino" "$servicios"
cp "$aqui/puente_impresion.py" "$destino/"
[ ! -f "$aqui/servidor.txt" ] || cp "$aqui/servidor.txt" "$destino/"

"$python" "$destino/puente_impresion.py" --solo-conectar

cat > "$servicios/menuflow-impresion.service" <<UNIDAD
[Unit]
Description=Impresión de MenúFlow

[Service]
ExecStart="$python" "$destino/puente_impresion.py"
Restart=always
RestartSec=10
# 2 = quitaron este computador en Ajustes: insistir no sirve, hay que conectarlo.
RestartPreventExitStatus=2

[Install]
WantedBy=default.target
UNIDAD

systemctl --user daemon-reload
systemctl --user enable menuflow-impresion.service
systemctl --user restart menuflow-impresion.service

echo
echo "Listo. Este computador ya imprime, y lo hará cada vez que inicie sesión."
echo "Para que imprima desde que se prende, sin iniciar sesión, ejecute una vez:"
echo "  sudo loginctl enable-linger $USER"

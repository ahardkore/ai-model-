#!/bin/sh
set -eu
cd "$(dirname "$0")"
echo "Building Grove for $(uname -m)"
mkdir -p models
if command -v g++ >/dev/null; then
  arch=""
  if [ "$(uname -m)" = aarch64 ]; then arch=-mcpu=native; fi
  g++ $arch -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove.new
  mv grove.new grove
  g++ $arch -O3 -std=c++17 -shared -fPIC native.cpp -o grove.so.new
  mv grove.so.new grove.so
else
  echo "No g++ found; install build-essential for native inference."
fi
python3 -m venv .venv
.venv/bin/python -m pip install 'numpy<2' 'pypdf>=6,<8' 'sympy==1.14.0' 'periodictable==2.0.2' 'pint==0.25.2'
# Preserve pack removals across upgrades. Install once unless explicitly skipped.
if [ ! -e packs.db ] && [ "${GROVE_PACKS:-all}" = all ]; then
  .venv/bin/python packs08.py install
fi
if [ "${1:-}" = --service ]; then
  dir="$HOME/.config/systemd/user"
  mkdir -p "$dir"
  cat > "$dir/grove.service" <<UNIT
[Unit]
Description=Grove Pi console
[Service]
WorkingDirectory=$PWD
ExecStart="$PWD/.venv/bin/python" dashboard.py
Restart=on-failure
UMask=0077
[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable --now grove.service
fi
if [ "${1:-}" = --voice-service ]; then
  dir="$HOME/.config/systemd/user"
  mkdir -p "$dir"
  .venv/bin/python -m pip install vosk
  cat > "$dir/grove-voice.service" <<UNIT
[Unit]
Description=Grove offline voice assistant
[Service]
WorkingDirectory=$PWD
ExecStart="$PWD/.venv/bin/python" voice_service.py
Restart=on-failure
RestartSec=5
UMask=0077
[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable --now grove-voice.service
fi

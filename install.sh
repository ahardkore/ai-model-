#!/bin/sh
set -eu
cd "$(dirname "$0")"

# ---- argument parsing -------------------------------------------------------
# ./install.sh [--service] [--voice-service] [--hailo] [--hailo-10h] [--hailo-8]
#   --hailo         auto-detect a fitted AI HAT and install its driver/runtime
#   --hailo-10h     install the Hailo-10H (AI HAT+ 2) stack explicitly
#   --hailo-8       install the Hailo-8/8L (AI HAT+) stack explicitly
SERVICE=0
VOICE=0
HAILO=auto            # auto | 10h | 8 | (empty = skip)
for arg in "$@"; do
  case "$arg" in
    --service) SERVICE=1 ;;
    --voice-service) VOICE=1 ;;
    --hailo) HAILO=auto ;;
    --hailo-10h|--hailo-10H|--hailo-h10) HAILO=10h ;;
    --hailo-8|--hailo-8l) HAILO=8 ;;
    *) echo "Unknown argument: $arg" >&2; exit 1 ;;
  esac
done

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
.venv/bin/python -m pip install -r requirements.txt
# Preserve pack removals across upgrades. Install once unless explicitly skipped.
if [ ! -e packs.db ] && [ "${GROVE_PACKS:-all}" = all ]; then
  .venv/bin/python packs08.py install
fi

# ---- Raspberry Pi AI HAT (Hailo) --------------------------------------------
# On a Pi 5 the AI HAT (Hailo PCIe accelerator) is optional but, when fitted,
# Grove can route vision and (Hailo-10H) LLM work to it. Make that standard:
# detect the fitted chip from its PCI vendor/device id and install the matching
# package. The two packages are mutually exclusive, so we never install both,
# and we never guess when nothing is fitted (the operator picks with --hailo-10h
# / --hailo-8). See docs/PI5_AI_HAT.md.
install_hailo() {
  choice="$1"
  [ -n "$choice" ] || return 0          # no --hailo* given -> nothing to do

  # Auto mode only fires on a Pi 5 family board; an explicit choice is honoured
  # anywhere the operator runs it.
  if [ "$choice" = auto ]; then
    model=$(cat /proc/device-tree/model 2>/dev/null | tr '\0' '\n' | head -1)
    case "$model" in
      *"Raspberry Pi 5"*|*"Raspberry Pi Compute Module 5"*) ;;
      *) return 0 ;;
    esac
    choice=""                          # let PCI detection decide below
  fi

  pkg=""
  # PCIe enumeration is visible before any driver loads, so read vendor/device
  # straight from sysfs. Vendor 0x1e60; device 45c4 = Hailo-10H, 2864 = 8/8L.
  if [ -d /sys/bus/pci/devices ]; then
    for d in /sys/bus/pci/devices/*; do
      [ "$(cat "$d/vendor" 2>/dev/null | tr -d '\n')" = "0x1e60" ] || continue
      dev=$(cat "$d/device" 2>/dev/null | tr -d '\n' | sed 's/^0x//')
      case "$dev" in
        45c4) pkg=hailo-h10-all ;;
        2864) pkg=hailo-all ;;
      esac
    done
  fi
  # An explicit choice wins when detection found nothing (or was skipped).
  case "$choice" in
    10h) pkg=hailo-h10-all ;;
    8) pkg=hailo-all ;;
  esac

  if [ -z "$pkg" ]; then
    if [ "$choice" = auto ]; then
      echo "No Raspberry Pi AI HAT (Hailo) detected on this Pi 5; skipping Hailo install."
      echo "If you fit one later, re-run: ./install.sh --hailo  (or --hailo-10h / --hailo-8)."
    fi
    return 0
  fi

  # dkms must be present before the Hailo package so its kernel driver builds.
  apt_install dkms || true
  # The AI HAT+ 2 (10H) needs Raspberry Pi OS Trixie; Bookworm is unsupported.
  if [ "$pkg" = hailo-h10-all ]; then
    codename=$(. /etc/os-release 2>/dev/null; echo "${VERSION_CODENAME:-}")
    if [ "$codename" = "bookworm" ]; then
      echo "WARNING: the AI HAT+ 2 (Hailo-10H) requires Raspberry Pi OS Trixie;"
      echo "Bookworm is not supported by hailo-h10-all. Upgrade first, then re-run."
      return 0
    fi
  fi
  echo "Installing Hailo support ($pkg) for the fitted AI HAT..."
  apt_update || true
  if ! apt_install "$pkg"; then
    echo "Hailo package install failed; continuing with the rest of Grove."
    echo "Install it later with: sudo apt install $pkg"
    return 0
  fi
  if [ "$pkg" = hailo-h10-all ]; then
    echo "Tip: for full PCIe Gen 3 throughput add 'dtparam=pciex1_gen=3' to"
    echo "/boot/firmware/config.txt and reboot. Verify with: hailortcli fw-control identify"
  fi
}

# apt helpers: prefer sudo when not already root.
apt_update() {
  if [ "$(id -u)" = 0 ]; then apt-get update; else sudo apt-get update; fi
}
apt_install() {
  if [ "$(id -u)" = 0 ]; then apt-get install -y "$@"; else sudo apt-get install -y "$@"; fi
}
install_hailo "$HAILO"

if [ "$SERVICE" = 1 ]; then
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
  # A per-user service starts at boot only when lingering is enabled;
  # without it the machine boots to a stopped Grove. Enabling linger
  # needs one owner-authenticated sudo call, so ask for it here.
  if command -v loginctl >/dev/null 2>&1; then
    if loginctl show-user "$USER" 2>/dev/null | grep -q '^Linger=yes'; then
      echo "Grove will start automatically when this machine boots."
    elif command -v sudo >/dev/null 2>&1 && sudo loginctl enable-linger "$USER"; then
      echo "Grove will start automatically when this machine boots."
    else
      echo "NOTE: one more owner step so Grove starts at boot:"
      echo "  sudo loginctl enable-linger $USER"
    fi
  fi
  systemctl --user status grove.service --no-pager || true
fi
if [ "$VOICE" = 1 ]; then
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

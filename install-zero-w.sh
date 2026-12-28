#!/bin/sh
# Grove on a Raspberry Pi Zero W — inference-only, no venv, no PyPI wheels.
#
#   sh install-zero-w.sh                 # check, build the native decoder, install a user service
#   sh install-zero-w.sh --lan           # also accept the dashboard from your LAN (no password: trusted networks only)
#   sh install-zero-w.sh --no-service    # build only; start Grove by hand
#   sh install-zero-w.sh --dry-run       # print the plan, change nothing
#   sh install-zero-w.sh --zram          # also add compressed swap in RAM (needs sudo; off by default)
#   sh install-zero-w.sh --worker        # set this board up as a cluster worker (no dashboard at boot)
#   options: --force (skip the board check)  --unit-dir DIR (default ~/.config/systemd/user;
#            only pass this for packaging or tests: systemd looks in the default place)
#
# Grove runs from this checkout: WorkingDirectory is the checkout, so models/,
# settings.json and the grove-data/ folder sit next to the code (both are
# git-ignored). Keep the checkout on the SD card or an attached USB drive.
#
# What it does, all inside the checkout you run it from:
#   ./grove                     native decoder rebuilt for ARMv6 (32-bit) with -march=armv6
#   ~/.config/systemd/user/grove.service   one unit with the Zero W limits baked in
# It never installs packages with pip, and it touches swap only with --zram, which
# uses zram-tools (compressed swap in RAM, never the SD card). It never touches files
# outside the checkout, the unit directory and, with --zram, /etc/default/zramswap.
#
# Why no venv and no requirements.txt: see docs/PI_ZERO_W.md.

set -eu

unit_dir="$HOME/.config/systemd/user"
lan=0
service=1
dry_run=0
force=0
zram=0
worker_role=0

fail() { printf 'install-zero-w: %s\n' "$1" >&2; exit 1; }
say() { printf '%s\n' "$1"; }
plan() { if [ "$dry_run" -eq 1 ]; then printf 'plan: %s\n' "$1"; fi; }

while [ $# -gt 0 ]; do
  case "$1" in
    --unit-dir) [ $# -ge 2 ] && [ -n "$2" ] || fail '--unit-dir needs a directory'; unit_dir="$2"; shift 2 ;;
    --lan) lan=1; shift ;;
    --no-service) service=0; shift ;;
    --dry-run) dry_run=1; shift ;;
    --force) force=1; shift ;;
    --zram) zram=1; shift ;;
    --worker) worker_role=1; shift ;;
    -h|--help) awk 'NR>1 && /^#/ {sub(/^# ?/,""); print; next} NR>1 {exit}' "$0"; exit 0 ;;
    *) fail "unknown option: $1" ;;
  esac
done

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$here"

# ---- hardware checks -------------------------------------------------------
board=''
if [ -r /proc/device-tree/model ]; then
  board=$(tr -d '\0' < /proc/device-tree/model)
fi
[ -n "${board:-}" ] || board=$(sed -n 's/^Model[[:space:]]*: //p' /proc/cpuinfo 2>/dev/null || true)
arch=$(uname -m)
machine=$(printf '%s' "$arch" | tr 'A-Z' 'a-z')

say "Grove — Pi Zero W edition"
say "  board:  ${board:-unknown}"
say "  kernel: $arch"

if [ "$force" -eq 0 ]; then
  case "$board" in
    *"Zero 2 W"*|*"zero 2 w"*)
      fail 'this looks like a Pi Zero 2 W (64-bit quad-core). Use ./install.sh with 64-bit Raspberry Pi OS instead; this edition is for the original Zero W.' ;;
  esac
  case "$board" in
    *"Zero W"*|*"zero w"*) ;;
    *) fail "no Pi Zero W detected (board: ${board:-unknown}). Use --force only for testing on other hardware." ;;
  esac
  case "$machine" in
    armv6l|armv7l|armhf) ;;
    aarch64|arm64) fail 'a 64-bit kernel on a Zero W is impossible; flash 32-bit Raspberry Pi OS (Legacy/Lite) and retry' ;;
    *) fail "this build targets 32-bit ARM (armv6l); this is $arch. Use --force only for testing." ;;
  esac
fi

command -v python3 >/dev/null 2>&1 || fail 'python3 is missing; use Raspberry Pi OS Lite (Bullseye or Bookworm)'
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' ||
  fail 'Python 3.9 or newer is required (Bullseye ships 3.9, Bookworm ships 3.11)'
python3 - <<'PY' || fail 'the Python standard library cannot run Grove here (check disk space and the interpreter)'
import dashboard, assistant, pi_zero, worker
print('  python:  stdlib import check passed (%s)' % pi_zero.profile()['name'])
PY

mem=$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)
say "  memory: ${mem} MiB total"
if [ "${mem:-0}" -gt 0 ] && [ "$mem" -lt 400 ] && [ "$force" -eq 0 ]; then
  say '  warning: less than 400 MiB usable; close other services or lower gpu_mem in /boot/config.txt'
fi

# ---- pick a model that fits -------------------------------------------------
# Smallest model first: it is the fastest answer this board can give. The
# 1 MiB ceiling matches pi_zero.MAX_MODEL_BYTES.
max_model=1048576
small_models() {
  for candidate in $(ls -rS models/*.grove 2>/dev/null || true); do
    size=$(wc -c < "$candidate" 2>/dev/null || echo 0)
    if [ "$size" -gt 0 ] && [ "$size" -le "$max_model" ]; then
      printf '%s\n' "$candidate"
    fi
  done
}

default_model=$(small_models | head -n 1)
if [ -z "$default_model" ]; then
  # Distinguish "nothing here" from "the wrong thing here": copying Grove-Plus
  # or Grove-Standard is the easy mistake once an archive ships without models.
  oversized=$(ls models/*.grove 2>/dev/null | wc -l | tr -d ' ')
  if [ "${oversized:-0}" -gt 0 ]; then
    fail "models/ holds $oversized .grove file(s) but none is 1 MiB or less, and a Zero W cannot load the bigger ones. Use Grove-Nano, Grove-Micro or Grove-Lite-Q4 (see docs/PI_ZERO_W.md)"
  fi
  fail 'no .grove model of 1 MiB or less in models/. Release archives leave models/ out: copy Grove-Nano, Micro or Lite-Q4 there from a checkout (see docs/PI_ZERO_W.md)'
fi
default_model_label="Native · $(basename "$default_model" .grove)"

# ---- native decoder --------------------------------------------------------
command -v g++ >/dev/null 2>&1 || fail 'g++ is missing: run "sudo apt install -y build-essential" (the native decoder is what makes this board usable)'

# -marm is not optional: Debian/Ubuntu armhf g++ defaults to -mthumb, and
# Thumb-1 (ARMv6) cannot carry the hard-float VFP ABI, so the build dies with
# "sorry, unimplemented: Thumb-1 'hard-float' VFP ABI". Thumb-2 on ARMv7 can,
# but ARM state is what the VFP pipeline wants and keeps both branches alike.
case "$machine" in
  armv7l) flags='-march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard -marm' ;;
  armv6l) flags='-march=armv6 -mtune=arm1176jzf-s -mfpu=vfp -mfloat-abi=hard -marm' ;;
  *) flags='' ;;  # --force on x86: build for the host so the test still runs
esac
# No -fopenmp: the Zero W has one core, so the parallel-for is pure overhead.
# The decoder now validates model dimensions in 64-bit arithmetic, which is
# what lets a 32-bit size_t build load the same files as the 64-bit one.

plan "g++ $flags -O3 -std=c++17 grove.cpp native.cpp -o grove"
if [ "$dry_run" -eq 0 ]; then
  say '  building the native decoder (a few minutes on ARMv6)'
  g++ $flags -O3 -std=c++17 grove.cpp native.cpp -o grove.new || fail 'the native decoder did not build'
  mv grove.new grove
  chmod 755 grove
fi

if [ "$dry_run" -eq 0 ]; then
  say '  smoke test: decoding with the smallest models'
  start=$(date +%s)
  tested=''
  problem=''
  for candidate in $(small_models); do
    if ./grove "$candidate" 'hello' 8 0 >/dev/null 2>/dev/null; then
      tested="$candidate"
      break
    fi
    problem=$(./grove "$candidate" 'hello' 8 0 2>&1 | head -n 1 || true)
  done
  [ -n "$tested" ] || fail "the native decoder could not run any small model: ${problem:-no diagnostic output}"
  say "  smoke test passed: $tested in $(( $(date +%s) - start ))s"
fi

# ---- zram (opt-in) ---------------------------------------------------------
# Compressed swap in RAM. It never uses the SD card, so it avoids the stalls and
# card wear of SD swap. Off unless --zram is given. lz4 is chosen because the
# ARM1176 is slow: it compresses and decompresses much faster than zstd.
if [ "$zram" -eq 1 ]; then
  sudo_cmd=''
  if [ "$(id -u)" -ne 0 ]; then sudo_cmd='sudo'; fi
  plan "$sudo_cmd apt-get install -y zram-tools (only if missing)"
  plan 'write /etc/default/zramswap: ALGO=lz4 PERCENT=50 PRIORITY=100 (an existing file is kept as .grove-backup)'
  plan "$sudo_cmd systemctl enable --now zramswap.service"
  if [ "$dry_run" -eq 0 ]; then
    command -v apt-get >/dev/null 2>&1 || fail '--zram needs apt (Raspberry Pi OS)'
    if [ -n "$sudo_cmd" ] && ! command -v sudo >/dev/null 2>&1; then
      fail '--zram needs root or sudo to install zram-tools and enable it'
    fi
    if ! dpkg -s zram-tools >/dev/null 2>&1; then
      say '  zram: installing zram-tools (one time)'
      $sudo_cmd env DEBIAN_FRONTEND=noninteractive apt-get install -y zram-tools || fail 'zram-tools did not install'
    fi
    if [ -f /etc/default/zramswap ] && [ ! -f /etc/default/zramswap.grove-backup ]; then
      $sudo_cmd cp /etc/default/zramswap /etc/default/zramswap.grove-backup
    fi
    conf=$(mktemp)
    printf '%s\n' '# Written by install-zero-w.sh --zram' 'ALGO=lz4' 'PERCENT=50' 'PRIORITY=100' > "$conf"
    $sudo_cmd install -m 644 "$conf" /etc/default/zramswap
    rm -f "$conf"
    $sudo_cmd systemctl enable --now zramswap.service || fail 'zramswap did not start; see journalctl -u zramswap'
    swapon --show 2>/dev/null | grep -q zram || fail 'zram swap is not active; the kernel may lack zram (see journalctl -u zramswap)'
    say '  zram swap active: compressed swap in RAM (lz4, half of RAM)'
  fi
fi

# ---- settings ---------------------------------------------------------------
# Release archives exclude settings.json (it is the owner's file and can hold
# personal data) and settings.json is required at start-up. Create the same
# minimal document the 64-bit installer writes, and never touch an existing one.
if [ ! -f settings.json ]; then
  plan 'create settings.json (release archives do not ship one)'
  if [ "$dry_run" -eq 0 ]; then
    cat > settings.json <<'JSON'
{
  "packs_db": "packs.db",
  "web_library": "grove-data",
  "updates": {"manifest_url": ""},
  "models": {},
  "profiles": {"Default": ""},
  "knowledge": {},
  "vosk": ""
}
JSON
    say '  created settings.json (grove-data/ and assistant.db are created on first start)'
  fi
else
  plan 'keep the existing settings.json'
fi

# ---- service ---------------------------------------------------------------
bind_host=127.0.0.1
allowed='localhost:8080,127.0.0.1:8080,[::1]:8080'
if [ "$lan" -eq 1 ]; then
  bind_host=0.0.0.0
  # Loopback stays listed; the Pi's own names and addresses are added. There is
  # deliberately no wildcard, so stray Host headers are still rejected.
  name=$(hostname)
  allowed="$allowed,$name:8080"
  case "$name" in
    *.local) ;;
    *) allowed="$allowed,$name.local:8080" ;;
  esac
  for address in $(hostname -I 2>/dev/null || true); do
    case "$address" in
      *:*) ;;                                  # skip IPv6 for the Host header
      *) allowed="$allowed,$address:8080" ;;
    esac
  done
fi

# One entry per host, so a repeated name cannot grow the header for no reason.
allowed=$(printf '%s' "$allowed" | tr ',' '\n' | awk 'NF && !seen[$0]++' | paste -sd, -)

unit="$unit_dir/grove.service"
if [ "$service" -eq 1 ]; then
  plan "write $unit (WorkingDirectory=$here, ExecStart=$here/dashboard.py)"
  if [ "$dry_run" -eq 0 ]; then
    mkdir -p "$unit_dir"
    cat > "$unit.new" <<UNIT
[Unit]
Description=Grove assistant dashboard (Pi Zero W profile)
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=600
StartLimitBurst=5

[Service]
Type=simple
WorkingDirectory=$here
Environment=PYTHONPATH=$here
Environment=PYTHONUNBUFFERED=1
Environment=GROVE_PROFILE=zero
Environment=GROVE_INFERENCE_THREADS=1
Environment=OMP_NUM_THREADS=1
Environment=OPENBLAS_NUM_THREADS=1
Environment=GROVE_MODEL_IDLE_SECONDS=60
Environment=GROVE_SPEECH_CACHE=0
Environment=GROVE_BIND_HOST=$bind_host
Environment=GROVE_ALLOWED_HOSTS=$allowed
ExecStart=/usr/bin/python3 $here/dashboard.py
Restart=on-failure
RestartSec=5
# Leave headroom for the kernel, SSH and the SD card; the dashboard reports
# this limit as "available memory" and keeps its own model budget under it.
MemoryHigh=320M
MemoryMax=384M
Nice=5

[Install]
WantedBy=default.target
UNIT
    mv "$unit.new" "$unit"
    systemctl --user daemon-reload 2>/dev/null || true
    systemctl --user enable grove.service 2>/dev/null || true
  fi
fi

# ---- worker role (opt-in) ---------------------------------------------------
# Serve the cluster from this board instead of running a local dashboard. The
# worker is inference-only, and "mode worker" stops the dashboard so the two never
# share the 512 MB. The worker id is derived from the host name, so it is stable
# across re-runs; a second run with the same name reuses the same credentials.
wid=''
if [ "$worker_role" -eq 1 ]; then
  [ "$service" -eq 1 ] || fail '--worker needs the service (drop --no-service)'
  base=$(uname -n | cut -d. -f1 | tr 'A-Z' 'a-z' | tr -c 'a-z0-9-' '-' | sed 's/^-*//;s/-*$//' | cut -c1-27)
  case "$base" in
    '') wid=zero-w ;;
    [a-z]*) wid=$(printf '%s' "$base" | sed 's/-*$//') ;;
    *) wid="zero-$base" ;;
  esac
  wid=$(printf '%s' "$wid" | sed 's/-*$//')
  host=$(uname -n)
  case "$host" in *.local) ;; *) host="$host.local" ;; esac
  plan "python3 cluster_setup.py worker --id $wid --host $host --backend native (TLS identity and a worker service; no Docker)"
  plan "python3 cluster_setup.py mode worker (stops the dashboard, starts the worker)"
  if [ "$dry_run" -eq 0 ]; then
    say "  setting this board up as cluster worker '$wid'"
    python3 cluster_setup.py worker --id "$wid" --host "$host" --backend native ||
      fail 'the worker setup did not finish (see the reason above); fix it and run this installer again'
    python3 cluster_setup.py mode worker ||
      fail 'the worker service did not take over from the dashboard; run: python3 cluster_setup.py mode'
  fi
fi

# ---- what to do next -------------------------------------------------------
if [ "$dry_run" -eq 1 ]; then
  say ''
  say 'dry run complete; nothing was changed.'
  exit 0
fi

say ''
say 'Done.'
if [ "$worker_role" -eq 1 ]; then
  say "  This board serves the cluster as worker '$wid'. The worker's join file is in"
  say "  ~/.config/grove/workers/$wid/join.json: move it to your main Grove (never paste it)."
  say '  Switch back to your own Grove at any time:'
  say "    cd $here && python3 cluster_setup.py mode local"
else
  say '  Run your own Grove on this board:'
  if [ "$service" -eq 1 ]; then
    say '    systemctl --user start grove.service'
  else
    say "    cd $here && GROVE_PROFILE=zero python3 dashboard.py"
  fi
  say '  Or serve the cluster from this board (guided, then switch):'
  say "    cd $here && python3 cluster_setup.py worker"
  say "    cd $here && python3 cluster_setup.py mode worker"
  say '  Chat in the terminal, no browser needed:'
  say "    cd $here && python3 assistant.py --model '$default_model_label'"
fi
say ''
say 'Optional, once:'
say "  sh install-zero-w.sh --zram                    # compressed swap in RAM (needs sudo; re-run this installer)"
say '  sudo raspi-config  -> Advanced > Memory Split  # set 16: frees RAM for the model'
say "  sudo loginctl enable-linger $(id -un)          # keep the service running when you log out"
if [ "$lan" -eq 1 ]; then
  say ''
  say "  open http://$(hostname).local:8080 from a device on the same network"
  say '  warning: the dashboard has no password. Anyone who can reach this port can chat'
  say '  and read conversations. Use it on a trusted network only.'
else
  say ''
  say '  The dashboard listens on 127.0.0.1 only. Reach it with an SSH tunnel:'
  say '    ssh -N -L 8080:127.0.0.1:8080 <user>@<pi>   then open http://localhost:8080'
fi
say ''
say 'See docs/PI_ZERO_W.md for what runs, what does not, and why.'

#!/bin/sh
# Install or update Grove on a Raspberry Pi (64-bit Raspberry Pi OS, Python 3.11+).
#
#   sh install-pi.sh --archive grove-1.0.0.tar.gz            # local release archive
#   sh install-pi.sh --url https://.../grove-1.0.0.tar.gz --sha256 HEX
#   options: --home DIR (default $HOME/grove)  --voice (also install the voice service)
#            --dry-run (print the plan, change nothing)  --yes (approve without the prompt)
#            --no-systemd (skip the user service units)  --unit-dir DIR (default ~/.config/systemd/user)
#
# What it changes, all under --home except the two user service units:
#   home/versions/<version>/   the release code (extracted; an existing version is left alone)
#   home/current               symlink to the active version
#   home/data/                 settings.json (created only if missing), links for user data
#   home/versions/<version>/.venv/  Isolated Python environment for each release
#   ~/.config/systemd/user/grove.service (and grove-voice.service with --voice); an existing unit is backed up first
# Chromium system libraries are installed with Playwright (apt/root or sudo required).
# Chromium is stored in the version-specific .browsers folder. Grove services are not started here.
# Native engine: built with g++ only when g++ is already present; otherwise skipped.

set -eu

VOICE_PINS='vosk'

archive=''
url=''
sha256=''
home="$HOME/grove"
voice=0
dry_run=0
approved=0
systemd=1
unit_dir="$HOME/.config/systemd/user"
force=0

fail() { printf 'install-pi: %s\n' "$1" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --archive) archive="$2"; shift 2 ;;
    --url) url="$2"; shift 2 ;;
    --sha256) sha256="$2"; shift 2 ;;
    --home) home="$2"; shift 2 ;;
    --voice) voice=1; shift ;;
    --dry-run) dry_run=1; shift ;;
    --yes) approved=1; shift ;;
    --no-systemd) systemd=0; shift ;;
    --unit-dir) unit_dir="$2"; shift 2 ;;
    --force) force=1; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) fail "unknown option: $1" ;;
  esac
done

case "$home" in /*) ;; *) home="$PWD/$home" ;; esac

[ -n "$archive" ] || [ -n "$url" ] || fail 'give --archive FILE or --url URL --sha256 HEX'
if [ -n "$url" ]; then
  case "$url" in https://*) ;; *) fail 'the URL must use https' ;; esac
  [ -n "$sha256" ] || fail '--url needs --sha256 so the download can be verified'
fi

if [ "$(id -u)" -eq 0 ]; then
  fail 'run this installer as your normal desktop user, not as root via sudo: Chromium refuses to launch with sandboxing as root, so the browser readiness check cannot pass. Run "sudo -v" as your normal user to authorize system libraries, then retry without sudo.'
fi
arch=$(uname -m)
if [ "$arch" != aarch64 ] && [ "$force" -eq 0 ]; then
  fail "this is $arch; Raspberry Pi installs are 64-bit (aarch64). Use --force only for testing."
fi
command -v python3 >/dev/null 2>&1 || fail 'python3 is not installed (Raspberry Pi OS Bookworm includes it)'
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || fail 'Python 3.11 or newer is required'

# Work out the version from the archive's VERSION file (the archive is read, not trusted, until verified).
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
if [ -n "$url" ]; then
  archive="$work/download.tar.gz"
  if [ "$dry_run" -eq 0 ]; then
    curl -fsSL "$url" -o "$archive" || fail 'download failed'
  else
    archive="$work/download.tar.gz"
    printf 'plan: download %s and check its sha256\n' "$url"
  fi
fi
if [ "$dry_run" -eq 0 ] || [ -f "$archive" ]; then
  [ -f "$archive" ] || fail "no such archive: $archive"
  if [ -n "$sha256" ]; then
    got=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$archive")
    [ "$got" = "$sha256" ] || fail 'the archive does not match --sha256; nothing was changed'
  fi
  tar -tzf "$archive" >/dev/null 2>&1 || fail 'the archive is not a readable .tar.gz'
  mkdir -p "$work/check"
  tar -xzf "$archive" -C "$work/check" VERSION 2>/dev/null || fail 'the archive has no VERSION file'
  version=$(tr -d '\r\n ' < "$work/check/VERSION")
else
  version='(from archive when provided)'
fi
case "$version" in
  *[!0-9.]*|'') [ "$dry_run" -eq 1 ] || fail "bad version in archive: $version" ;;
esac

target="$home/versions/$version"
# Never modify code/dependencies of the running release on a same-version retry.
if [ "$dry_run" -eq 0 ] && [ -L "$home/current" ] && [ "$(readlink -f "$home/current")" = "$(readlink -f "$target")" ]; then
  fail 'this version is already active; use a new release version (active runtime left unchanged)'
fi
unit_main="$unit_dir/grove.service"
unit_voice="$unit_dir/grove-voice.service"

# ---- the plan --------------------------------------------------------------
printf '\nGrove install plan\n'
printf '  version:            %s\n' "$version"
printf '  install folder:     %s\n' "$home"
printf '  release code:       %s\n' "$target"
printf '  active link:        %s/current -> versions/%s\n' "$home" "$version"
printf '  user data:          %s/data (kept on updates; settings.json created only if missing)\n' "$home"
printf '  Python packages:    %s/.venv (release requirements.txt, including OCR models and Playwright)\n' "$target"
printf '  browser:            download Chromium into the version-specific .browsers folder and verify startup\n'
[ "$voice" -eq 1 ] && printf '  voice packages:     %s\n' "$VOICE_PINS"
if command -v g++ >/dev/null 2>&1; then printf '  native engine:      build with the existing g++\n'; else printf '  native engine:      skipped (g++ not installed; the Python engine is used)\n'; fi
if [ "$systemd" -eq 1 ]; then
  printf '  user service:       %s\n' "$unit_main"
  [ "$voice" -eq 1 ] && printf '  voice service:      %s\n' "$unit_voice"
  printf '  services start:     not started by this script; you start them with the command printed at the end\n'
else
  printf '  user services:      none (--no-systemd)\n'
fi
printf '  system changes:     Chromium system libraries installed via Playwright/apt (root or sudo required)\n'
printf '  boot at startup:    not changed (for that you run: loginctl enable-linger %s, your choice)\n' "$(id -un)"

if [ "$dry_run" -eq 1 ]; then
  printf '\nDry run: nothing was changed.\n'
  exit 0
fi

if [ "$approved" -eq 0 ]; then
  printf '\nProceed? Type yes: '
  read -r answer || answer=''
  [ "$answer" = yes ] || fail 'not approved; nothing was changed'
fi

# ---- apply -------------------------------------------------------------------
mkdir -p "$home/install-logs"
command -v flock >/dev/null 2>&1 || fail 'flock (util-linux) is required'
exec 9>"$home/.installer.lock"
flock -n 9 || fail 'another installer is running for this installation'
log="$home/install-logs/install-$version-$(date +%Y%m%d%H%M%S)-$$.log"
printf 'Installer output: %s\n' "$log"
# FIFO tee preserves the actual script exit code (unlike piping the installer).
mkfifo "$work/output"
tee "$log" < "$work/output" &
logger=$!
exec 3>&1 4>&2
exec > "$work/output" 2>&1
finish() {
  result=$?
  trap - EXIT
  if [ "$result" -ne 0 ] && [ -f "$work/units-prepared" ]; then
    for kind in main voice; do
      if [ "$kind" = main ]; then unit="$unit_main"; else unit="$unit_voice"; fi
      if [ -f "$work/$kind.existed" ]; then cp "$work/$kind.unit" "$unit" || true
      elif [ -f "$work/$kind.created" ]; then rm -f "$unit"; fi
    done
    systemctl --user daemon-reload 2>/dev/null || true
  fi
  [ "$result" -eq 0 ] || printf 'Installation failed (exit %s); active version was not changed before activation. See %s\n' "$result" "$log"
  exec 1>&3 2>&4
  wait "$logger" || true
  rm -rf "$work"
  exit "$result"
}
trap finish EXIT
# Preflight before modifying code, data, runtimes or service units.
command -v apt-get >/dev/null 2>&1 || fail 'Chromium setup requires a supported Debian/Ubuntu/Raspberry Pi OS host with apt-get'
if [ "$(id -u)" -ne 0 ]; then
  command -v sudo >/dev/null 2>&1 || fail 'sudo is required for Chromium system libraries'
  sudo -n true || fail 'run sudo -v first to authorize library installation, then retry as the Grove user'
fi
python3 - "$home" "$archive" <<'PY_PREFLIGHT'
import os, pathlib, shutil, sys, tarfile
home=pathlib.Path(sys.argv[1]).expanduser().absolute()
ancestor=home
while not ancestor.exists(): ancestor=ancestor.parent
if not os.access(ancestor,os.W_OK):raise SystemExit('Install parent is not writable')
if shutil.disk_usage(ancestor).free < 4*1024**3:raise SystemExit('At least 4 GiB free disk space is required')
restriction=pathlib.Path('/proc/sys/kernel/apparmor_restrict_unprivileged_userns')
if restriction.exists() and restriction.read_text().strip()=='1':
    raise SystemExit('Host AppArmor restricts Chromium sandbox namespaces. Ask the administrator to allow the browser user namespaces/profile; Grove does not disable its sandbox automatically.')
with tarfile.open(sys.argv[2],'r:gz') as archive:
    for member in archive:
        path=pathlib.PurePosixPath(member.name)
        if path.is_absolute() or '..' in path.parts or member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
            raise SystemExit('Unsafe release archive member: '+member.name)
# Resolve DNS early; actual TLS/download validation is performed by pip/Playwright.
import socket
for host in ('pypi.org','files.pythonhosted.org','cdn.playwright.dev'):
    socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
PY_PREFLIGHT
if [ -L "$home/current" ] && [ "$(readlink -f "$home/current")" = "$(readlink -f "$target")" ]; then
  fail 'this version is already active; use a new version'
fi
printf 'Installing Grove %s; previous versions and runtimes are retained.\n' "$version"
mkdir -p "$home/versions" "$home/data" "$home/data/grove-data"
if [ -d "$target" ]; then
  printf 'version %s is already in place; keeping it\n' "$version"
else
  stage="$home/versions/.$version.partial"
  rm -rf "$stage"
  mkdir -p "$stage"
  tar -xzf "$archive" -C "$stage"
  [ -f "$stage/dashboard.py" ] || fail 'the archive does not contain dashboard.py'
  mv "$stage" "$target"
fi

# Keep an existing owner inventory when upgrading from a version that did not link it.
if [ ! -e "$home/data/cluster.json" ] && [ ! -L "$home/data/cluster.json" ]; then
  for existing in "$home/current/cluster.json" "$target/cluster.json"; do
    if [ -f "$existing" ] && [ ! -L "$existing" ]; then
      cp -p "$existing" "$home/data/cluster.json"
      break
    fi
  done
fi
# Link user data into the version so an update changes code only.
for name in settings.json assistant.db packs.db models training.log conversations.jsonl settings_changes.log cluster.json data grove-data; do
  if [ -e "$target/$name" ] && [ ! -L "$target/$name" ]; then
    mv "$target/$name" "$target/.bundled-$name" 2>/dev/null || true
  fi
  rm -f "$target/$name"
  ln -s "../../data/$name" "$target/$name"
done
# Seed the tracked chat corpus only when absent; never replace owner data.
if [ ! -e "$home/data/conversations.jsonl" ] && [ ! -L "$home/data/conversations.jsonl" ] && [ -f "$target/.bundled-conversations.jsonl" ]; then
  cp "$target/.bundled-conversations.jsonl" "$home/data/conversations.jsonl"
fi
# Settings are the owner's. Create them only when missing, with the paths this install uses.
if [ ! -e "$home/data/settings.json" ]; then
  cat > "$home/data/settings.json" <<'JSON'
{
  "bench": "bench",
  "packs_db": "packs.db",
  "web_library": "grove-data",
  "updates": {"manifest_url": ""},
  "models": {},
  "profiles": {"Default": ""},
  "knowledge": {},
  "vosk": ""
}
JSON
  printf 'created %s/data/settings.json\n' "$home"
fi

# Python and browser environment belong only to this inactive release.
export PLAYWRIGHT_BROWSERS_PATH="$target/.browsers"
if [ ! -x "$target/.venv/bin/python" ]; then
  python3 -m venv "$target/.venv"
fi
"$target/.venv/bin/python" -m pip install --quiet --upgrade pip
"$target/.venv/bin/python" -m pip install --quiet -r "$target/requirements.txt"
# Provision browser libraries and the browser now, before activating this version.
# Playwright uses apt (and sudo when not root) for supported Debian/Ubuntu hosts.
"$target/.venv/bin/python" -m playwright install --with-deps chromium || fail 'Chromium/system-library installation failed'
"$target/.venv/bin/python" "$target/research_runtime_setup.py" || fail 'OCR/browser readiness check failed'
if [ "$voice" -eq 1 ]; then
  # shellcheck disable=SC2086
  "$target/.venv/bin/python" -m pip install --quiet $VOICE_PINS
fi

# Native engine: only with an existing compiler, as before.
if command -v g++ >/dev/null 2>&1 && [ -f "$target/grove.cpp" ]; then
  ( cd "$target" && g++ -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove && g++ -O3 -std=c++17 -shared -fPIC native.cpp -o grove.so ) \
    || printf 'native engine did not build; the Python engine is used\n'
fi

# User service units. An existing unit is backed up before it is replaced.
if [ "$systemd" -eq 1 ]; then
  mkdir -p "$unit_dir"
  for kind in main voice; do
    [ "$kind" = main ] || [ "$voice" -eq 1 ] || continue
    if [ "$kind" = main ]; then unit="$unit_main"; else unit="$unit_voice"; fi
    if [ -f "$unit" ]; then cp "$unit" "$work/$kind.unit"; touch "$work/$kind.existed"
    else touch "$work/$kind.created"; fi
  done
  touch "$work/units-prepared"
  write_unit() {
    file="$1"; content="$2"
    printf '%s\n' "$content" > "$file.new"
    if [ -f "$file" ] && ! cmp -s "$file" "$file.new"; then
      cp "$file" "$file.bak.$(date +%Y%m%d%H%M%S)"
    fi
    mv "$file.new" "$file"
  }
  main_unit="[Unit]
Description=Grove console
[Service]
WorkingDirectory=$home/current
ExecStart=$home/current/.venv/bin/python dashboard.py
Environment=\"PLAYWRIGHT_BROWSERS_PATH=$home/current/.browsers\"
Restart=on-failure
UMask=0077
[Install]
WantedBy=default.target"
  write_unit "$unit_main" "$main_unit"
  if [ "$voice" -eq 1 ]; then
    voice_unit="[Unit]
Description=Grove offline voice assistant
[Service]
WorkingDirectory=$home/current
ExecStart=$home/current/.venv/bin/python voice_service.py
Environment=\"PLAYWRIGHT_BROWSERS_PATH=$home/current/.browsers\"
Restart=on-failure
RestartSec=5
UMask=0077
[Install]
WantedBy=default.target"
    write_unit "$unit_voice" "$voice_unit"
  fi
  systemctl --user daemon-reload || printf 'could not reach the user systemd bus; enable the units later\n'
  printf 'units written. To start Grove now, run:\n  systemctl --user enable --now grove.service\n'
  [ "$voice" -eq 1 ] && printf '  systemctl --user enable --now grove-voice.service\n'
fi

# Preserve legacy runtime compatibility for manual rollback to pre-isolation releases.
if [ -L "$home/current" ] && [ -d "$home/.venv" ] && [ ! -e "$home/current/.venv" ]; then
  ln -s "$home/.venv" "$home/current/.venv"
fi
# Make the active link point at this version.
tmp_link="$home/.current.tmp"
rm -f "$tmp_link"
ln -s "versions/$version" "$tmp_link"
mv -T "$tmp_link" "$home/current"

printf '\nGrove %s is installed in %s.\n' "$version" "$home"
printf 'Updates: %s/current/.venv/bin/python %s/current/grove_update.py status --root %s\n' "$home" "$home" "$home"

"""Raspberry Pi AI HAT (Hailo) detection and capability reporting.

A Pi 5 with an AI HAT has a Hailo PCIe accelerator. There are two families
and they are not interchangeable:

- **AI HAT+** (Hailo-8 / Hailo-8L, 13-26 TOPS, no onboard RAM): vision only.
  YOLO, pose, segmentation and other HEF-compiled models run on the chip;
  language models do not. Software package: ``hailo-all``.
- **AI HAT+ 2** (Hailo-10H, 40 TOPS, 8 GB onboard RAM): vision *and*
  language models up to roughly 6B parameters. The LLM lives on the HAT's
  own memory, not in the Pi's RAM, and is served by Hailo's ``hailo-ollama``
  server (Ollama-API compatible, listens on ``127.0.0.1:8000``, models are
  pre-compiled HEF files, not GGUF). Software package: ``hailo-h10-all``.
  The two packages are mutually exclusive and cannot be installed together.

This module is stdlib-only (it must import before NumPy and before any
optional Hailo package) and provides:

- ``parse_hailo_arch``: pure mapping from ``hailortcli``/``dmesg`` text to
  an architecture id, so it can be tested without hardware.
- ``detect``: best-effort hardware probe (``/dev/hailo*``, the Hailo PCI
  vendor id ``0x1e60`` with device id ``45c4``=10H / ``2864``=8/8L, and
  ``hailortcli fw-control identify`` when present). Cached: the hat cannot
  appear or vanish while the process runs.
- ``enabled``: true when ``GROVE_HAILO`` is ``on``/``1``/``true`` or
  (``auto``/unset) the hardware is present. ``GROVE_HAILO=off`` forces the
  CPU-only path even with a hat fitted, which is how "run without the hat"
  is tested on a machine that has one.
- ``profile``: JSON-serialisable capability summary for ``hardware.report()``
  and the dashboard status panel.
- ``ollama_endpoint``: where Grove should send ``ollama:`` chat requests.
  Upstream Ollama is ``127.0.0.1:11434``; Hailo's LLM server is
  ``127.0.0.1:8000``. The endpoint switches only for a stated reason:
  an explicit ``GROVE_OLLAMA_PORT``, an explicit ``GROVE_HAILO_LLM=1``
  request, or autonomous mode deciding on its own (below).
- ``autonomy_allowed`` / ``llm_via_autonomy`` / ``llm_decision``: autonomous
  (idle) mode may choose the Hailo LLM itself. When autonomy is allowed
  (the same gate as ``dashboard.autonomy_enabled``), the fitted chip is
  LLM-capable, the operator has not declined (``GROVE_HAILO_LLM=0``), and
  no explicit port is pinned, chat goes to ``hailo-ollama`` without the
  operator setting ``GROVE_HAILO_LLM=1``. ``llm_decision`` names the
  reason (``explicit-port`` / ``operator`` / ``autonomy`` / ``none``) so
  the choice is always visible in ``profile()``, never silent. Autonomy
  is on by default under every profile (including ``pi5``/``laptop``);
  ``GROVE_IDLE_AUTONOMY=0`` turns the autonomous choice off.

What the hat does *not* accelerate: Grove's native ``.grove`` decoder
(custom C++), NumPy training and ``.npz`` models, GGUF on the CPU,
RapidOCR/ONNX on the CPU, and Vosk. Those keep running on the Pi's
Cortex-A76 cores with or without the hat. See docs/PI5_AI_HAT.md.
"""
import os
import platform
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

HAT_ENV = 'GROVE_HAILO'
LLM_ENV = 'GROVE_HAILO_LLM'
OLLAMA_HOST_ENV = 'GROVE_OLLAMA_HOST'
OLLAMA_PORT_ENV = 'GROVE_OLLAMA_PORT'
# Read by low_power.autonomy_allowed(); named here only for docs/profile.
IDLE_AUTONOMY_ENV = 'GROVE_IDLE_AUTONOMY'

UPSTREAM_OLLAMA_HOST = '127.0.0.1'
UPSTREAM_OLLAMA_PORT = 11434
HAILO_OLLAMA_HOST = '127.0.0.1'
HAILO_OLLAMA_PORT = 8000

# Hailo's PCI vendor id (PCI_VENDOR_ID_HAILO in hailort-drivers). A Pi 5 with
# an AI HAT shows a device with this vendor under /sys/bus/pci/devices/*/vendor,
# and the device id tells the chip apart without a driver loaded:
#   0x45c4 -> Hailo-10H (AI HAT+ 2, LLM-capable)
#   0x2864 -> Hailo-8 / Hailo-8L (AI HAT+, vision only)
#   0x43a2 -> Hailo-15L (not an RPi HAT; listed only so detection stays honest)
HAILO_PCI_VENDOR = '0x1e60'
HAILO_PCI_DEVICES = {'45c4': 'hailo-10h', '2864': 'hailo-8', '43a2': 'hailo-15l'}

# Architecture facts. TOPS are INT8/INT4 peak figures from the chip
# datasheets; onboard RAM is what lets the 10H hold an LLM outside the
# Pi's own RAM. "package" is the Raspberry Pi apt meta-package that
# provides the driver, firmware and HailoRT for that chip.
ARCH_INFO = {
    'hailo-10h': {
        'name': 'Hailo-10H',
        'tops': 40,
        'llm_capable': True,
        'vision_capable': True,
        'onboard_ram_gib': 8,
        'package': 'hailo-h10-all',
    },
    'hailo-8': {
        'name': 'Hailo-8',
        'tops': 26,
        'llm_capable': False,
        'vision_capable': True,
        'onboard_ram_gib': 0,
        'package': 'hailo-all',
    },
    'hailo-8l': {
        'name': 'Hailo-8L',
        'tops': 13,
        'llm_capable': False,
        'vision_capable': True,
        'onboard_ram_gib': 0,
        'package': 'hailo-all',
    },
}


def parse_hailo_arch(text):
    """Map hailortcli/dmesg text to an architecture id, or None.

    Pure function so it can be tested without a hat. Matching is
    case-insensitive. ``hailo8l`` is checked before ``hailo8`` so the
    8L is not misread as an 8, and ``hailo10``/``hailo10h`` both map to
    the 10H.
    """
    if not text or not isinstance(text, str):
        return None
    # Keep only alphanumerics, lowercased, so spacing, dashes and null bytes
    # do not hide the chip id: "Hailo 8L accelerator" -> "hailo8laccelerator".
    name = ''.join(ch for ch in text.lower() if ch.isalnum())
    if 'hailo10h' in name or 'hailo10' in name:
        return 'hailo-10h'
    if 'hailo8l' in name:
        return 'hailo-8l'
    if 'hailo8' in name:
        return 'hailo-8'
    return None


def _pci_devices():
    """Yield the lowercased PCI device ids of any Hailo cards present.

    Reads /sys/bus/pci/devices/*/{vendor,device}. This works as soon as PCIe
    enumeration completes, before any driver is loaded, so it is the most
    reliable presence check. Returns [] when there is no bus or no Hailo part.
    """
    found = []
    base = Path('/sys/bus/pci/devices')
    try:
        for device in base.iterdir():
            try:
                vendor = (device / 'vendor').read_text().strip().lower()
                dev_id = (device / 'device').read_text().strip().lower().lstrip('0x')
            except OSError:
                continue
            if vendor == HAILO_PCI_VENDOR:
                found.append(dev_id)
    except OSError:
        pass
    return found


def _pci_arch():
    """Architecture id from the fitted Hailo PCI device ids, or None."""
    for dev_id in _pci_devices():
        arch = HAILO_PCI_DEVICES.get(dev_id)
        if arch:
            return arch
    return None


def _pci_present():
    """True when a PCI device with the Hailo vendor id is visible."""
    return bool(_pci_devices())


def _device_present():
    """True when a /dev/hailo* node exists (driver loaded)."""
    try:
        return any(Path('/dev').glob('hailo*'))
    except OSError:
        return False


def _hailortcli_arch():
    """Architecture id from ``hailortcli fw-control identify``, or None.

    Returns None when the tool is missing, times out, or its output does
    not name a chip. Never raises: detection must not break startup on a
    machine without the Hailo software.
    """
    tool = shutil.which('hailortcli')
    if not tool:
        return None
    try:
        result = subprocess.run(
            [tool, 'fw-control', 'identify'],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return parse_hailo_arch((result.stdout or '') + '\n' + (result.stderr or ''))


@lru_cache(maxsize=1)
def detect():
    """Best-effort Hailo probe. Cached; tests patch the helpers, not files.

    Returns a dict with ``present`` (a chip answered on PCIe or the driver
    is loaded), ``arch`` (architecture id or None when the chip is present
    but its identity could not be read), and ``source`` naming the probe
    that fired. A present-but-unidentified chip is still reported as
    present with vision capability assumed and LLM capability withheld:
    claiming LLM support for an unknown chip would be worse than missing
    it.
    """
    arch = _hailortcli_arch()
    if arch is not None:
        return {'present': True, 'arch': arch, 'source': 'hailortcli'}
    if _device_present():
        return {'present': True, 'arch': _pci_arch(), 'source': '/dev/hailo'}
    if _pci_present():
        return {'present': True, 'arch': _pci_arch(), 'source': 'pci'}
    return {'present': False, 'arch': None, 'source': None}


def _value():
    return os.environ.get(HAT_ENV, '').strip().lower()


def enabled():
    """True when Hailo acceleration should be used.

    ``GROVE_HAILO=off``/``0``/``false``/``no`` forces CPU-only even with a
    hat fitted. ``on``/``1``/``true``/``yes`` forces on (used by tests and
    containers that report the board but cannot see the PCIe device).
    Anything else (including unset) follows the hardware probe.
    """
    value = _value()
    if value in ('off', '0', 'false', 'no', 'disabled'):
        return False
    if value in ('on', '1', 'true', 'yes', 'hailo'):
        return True
    return detect()['present']


def _llm_value():
    return os.environ.get(LLM_ENV, '').strip().lower()


def llm_requested():
    """True when the operator asked Grove to use the Hailo LLM server.

    ``GROVE_HAILO_LLM=1`` (or ``on``/``true``/``yes``) means "send ``ollama:``
    chat to hailo-ollama on port 8000". It is deliberately not implied by
    merely having a hat: hailo-ollama is a separate server the operator
    starts, and silently moving Grove's chat endpoint would break an
    existing upstream-Ollama setup. Autonomous mode is the one exception
    that may choose it without this flag (see ``llm_via_autonomy``).
    """
    return _llm_value() in ('1', 'on', 'true', 'yes')


def llm_declined():
    """True when the operator explicitly declined the Hailo LLM server.

    ``GROVE_HAILO_LLM=0``/``off``/``false``/``no``/``disabled`` is a veto:
    autonomous mode must not choose the hat on its own against it.
    Unset, empty, or ``auto`` is neither a request nor a decline, so
    autonomy may decide.
    """
    return _llm_value() in ('0', 'off', 'false', 'no', 'disabled')


def autonomy_allowed():
    """Whether autonomous (idle) mode may decide endpoint questions itself.

    Mirrors ``dashboard.autonomy_enabled()`` exactly: idle autonomy needs
    the operator's permission (``low_power.autonomy_allowed``) and a host
    that can spare a core (never on a Pi Zero W). The policy modules are
    imported lazily so this module stays importable standalone and before
    NumPy, and so there is one definition of the gate. Any failure to
    import or evaluate it falls back to False: explicit opt-in still
    works, autonomy simply does not choose. Never raises.
    """
    try:
        import low_power
        import pi_zero
        return not pi_zero.enabled() and low_power.autonomy_allowed()
    except Exception:
        return False


def ollama_host():
    """Host for ``ollama:`` chat. Defaults to loopback."""
    value = os.environ.get(OLLAMA_HOST_ENV, '').strip()
    return value or UPSTREAM_OLLAMA_HOST


def llm_capable():
    """True when the hat is active and its chip can actually run LLMs.

    Only the Hailo-10H (AI HAT+ 2) holds models on its own 8 GB. Vision-only
    hats (8/8L) never return True. Pure function of the probe and ``GROVE_HAILO``;
    does not call ``profile`` (which would recurse through ``ollama_port``).
    """
    if not enabled():
        return False
    info = ARCH_INFO.get(detect().get('arch'))
    return bool(info and info['llm_capable'])


def llm_via_autonomy():
    """True when autonomous mode should choose the Hailo LLM on its own.

    Requires autonomous mode to be allowed, the fitted chip to be
    LLM-capable, and no explicit operator stance: an explicit request is
    reported by ``llm_requested`` instead, and an explicit decline
    (``GROVE_HAILO_LLM=0``) vetoes autonomy. An explicit
    ``GROVE_OLLAMA_PORT`` still wins over this decision in
    ``ollama_port``; ``llm_decision`` reports that precedence.
    """
    return bool(autonomy_allowed() and llm_capable()
                and not llm_requested() and not llm_declined())


def llm_decision():
    """Why ``ollama:`` chat does or does not use the Hailo LLM server.

    One of ``explicit-port`` (``GROVE_OLLAMA_PORT`` pinned the endpoint),
    ``operator`` (``GROVE_HAILO_LLM=1`` on an LLM-capable chip),
    ``autonomy`` (autonomous mode chose the fitted 10H on its own), or
    ``none`` (stay on upstream Ollama). The first three map to the port
    ``ollama_port`` returns; ``none`` includes "operator asked but the
    chip is vision-only", which ``llm_requested``/``llm_capable`` still
    describe in ``profile()``.
    """
    if os.environ.get(OLLAMA_PORT_ENV, '').strip():
        return 'explicit-port'
    if llm_requested():
        return 'operator' if llm_capable() else 'none'
    if llm_via_autonomy():
        return 'autonomy'
    return 'none'


def ollama_port():
    """Port for ``ollama:`` chat.

    An explicit ``GROVE_OLLAMA_PORT`` always wins. Otherwise the Hailo
    LLM server's port is used when the fitted chip can actually run LLMs
    and either the operator requested it (``GROVE_HAILO_LLM=1``) or
    autonomous mode is allowed to decide and the operator has not
    declined it. Every other case stays on the upstream Ollama port so
    existing installs are unaffected.
    """
    raw = os.environ.get(OLLAMA_PORT_ENV, '').strip()
    if raw:
        try:
            port = int(raw)
        except ValueError:
            return UPSTREAM_OLLAMA_PORT
        return port if 1 <= port <= 65535 else UPSTREAM_OLLAMA_PORT
    if llm_capable() and not llm_declined() and (llm_requested() or autonomy_allowed()):
        return HAILO_OLLAMA_PORT
    return UPSTREAM_OLLAMA_PORT


def ollama_endpoint():
    """``(host, port)`` pair for ``ollama:`` chat requests."""
    return (ollama_host(), ollama_port())


def profile():
    """Describe the hat and what Grove will do with it (JSON-serialisable)."""
    found = detect()
    active = enabled()
    arch = found.get('arch')
    info = ARCH_INFO.get(arch) if arch else None
    if info is None and found.get('present'):
        # Present but unidentified: assume vision, withhold LLM.
        info = {'name': 'Hailo (unidentified)', 'tops': None,
                'llm_capable': False, 'vision_capable': True,
                'onboard_ram_gib': 0, 'package': None}
    llm_capable = bool(active and info and info['llm_capable'])
    return {
        'name': (info['name'] if info else 'none'),
        'enabled': active,
        'present': bool(found.get('present')),
        'arch': arch,
        'source': found.get('source'),
        'architecture': platform.machine(),
        'tops': info['tops'] if info else None,
        'llm_capable': llm_capable,
        'vision_capable': bool(active and info and info['vision_capable']),
        'onboard_ram_gib': info['onboard_ram_gib'] if info else 0,
        'package': info['package'] if info else None,
        'llm_requested': llm_requested(),
        'llm_declined': llm_declined(),
        'autonomy_allowed': autonomy_allowed(),
        'llm_via_autonomy': llm_via_autonomy(),
        'llm_decision': llm_decision(),
        'ollama_host': ollama_host(),
        'ollama_port': ollama_port(),
        'note': ('Hailo accelerates HEF vision models and (10H only) LLMs via '
                 'hailo-ollama. Autonomous mode may choose hailo-ollama on '
                 'its own when allowed (see llm_decision). Native .grove, '
                 'NumPy, GGUF-CPU, OCR and Vosk stay on the Pi CPU with or '
                 'without the hat.'),
    }


if __name__ == '__main__':
    # A one-liner so the module can be checked on a machine by hand:
    #   python hailo_hat.py
    import json
    print(json.dumps(profile(), indent=2, sort_keys=True))

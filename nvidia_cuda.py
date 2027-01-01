"""NVIDIA GPU detection for the LAMQ (LookAtMyQuant) CUDA setup option.

Grove offers to register a LAMQ model for ``lamq serve --device cuda``
only on a host that can actually run it: an NVIDIA GPU with compute
capability 7.5 (Turing, ``sm_75``) or newer, per the LAMQ CUDA runtime's
supported architectures (Turing / Ada / Hopper / newer). Detection is
read-only and stdlib-only, following the ``hailo_hat`` pattern:

- ``nvidia-smi`` (when present) gives name, compute capability and VRAM
  per GPU with one fixed query; ``parse_nvidia_smi`` is pure so it can be
  tested without hardware.
- Without ``nvidia-smi`` a PCI scan for vendor ``0x10de`` still reports
  "an NVIDIA device is present" but not its capability or VRAM, so no
  model is offered: eligibility is never guessed.
- ``GROVE_LAMQ_CUDA=off`` (0/false/no/disabled) hides the option even on
  an eligible host, mirroring ``GROVE_HAILO=off``.

``detect`` is cached: GPUs do not appear or vanish while the process runs,
and the dashboard status payload calls ``profile`` on every poll.
"""
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

CUDA_ENV = 'GROVE_LAMQ_CUDA'
NVIDIA_PCI_VENDOR = '0x10de'
MIN_COMPUTE_CAPABILITY = (7, 5)
SMI_QUERY = '--query-gpu=name,compute_capability,memory.total'
SMI_FORMAT = '--format=csv,noheader,nounits'


def forced_off():
    """True when the operator hid the LAMQ CUDA option explicitly."""
    return os.environ.get(CUDA_ENV, '').strip().casefold() in ('0', 'off', 'false', 'no', 'disabled')


def _capability(text):
    """(major, minor) from '8.9'-style text, or None when unparsable."""
    try:
        major, minor = str(text).strip().split('.', 1)
        return (int(major), int(minor))
    except (ValueError, AttributeError):
        return None


def capable(compute_capability):
    """True when a compute-capability string is Turing (7.5) or newer."""
    parsed = _capability(compute_capability)
    return parsed is not None and parsed >= MIN_COMPUTE_CAPABILITY


def parse_nvidia_smi(text):
    """Parse ``nvidia-smi --query-gpu=name,compute_capability,memory.total``.

    Lines are ``name, cc, memory MiB`` (``nounits``); anything else is
    skipped rather than guessed at. Pure function for testing.
    """
    gpus = []
    if not isinstance(text, str):
        return gpus
    for line in text.splitlines():
        parts = [part.strip() for part in line.split(',')]
        if len(parts) != 3:
            continue
        name, capability, memory = parts
        try:
            memory_mib = int(memory)
        except ValueError:
            continue
        if not name or memory_mib <= 0:
            continue
        gpus.append(dict(name=name, compute_capability=capability,
                         capability=capable(capability),
                         vram_mib=memory_mib, vram_gib=round(memory_mib / 1024, 1)))
    return gpus


def _query_gpus():
    """GPUs from nvidia-smi; [] when the tool is absent or fails."""
    executable = shutil.which('nvidia-smi')
    if not executable:
        return []
    try:
        result = subprocess.run([executable, SMI_QUERY, SMI_FORMAT],
                                capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return parse_nvidia_smi(result.stdout)


def _pci_present(root='/sys/bus/pci/devices'):
    """True when an NVIDIA PCI device exists (no capability/VRAM details)."""
    try:
        for vendor in Path(root).glob('*/vendor'):
            try:
                if vendor.read_text().strip().casefold() == NVIDIA_PCI_VENDOR:
                    return True
            except OSError:
                continue
    except OSError:
        pass
    return False


@lru_cache(maxsize=1)
def detect():
    """Best-effort NVIDIA probe: {'present', 'gpus', 'source'}."""
    gpus = _query_gpus()
    if gpus:
        return dict(present=True, gpus=gpus, source='nvidia-smi')
    if _pci_present():
        return dict(present=True, gpus=[], source='pci')
    return dict(present=False, gpus=[], source=None)


def profile():
    """JSON-serialisable capability summary for the dashboard status payload.

    ``eligible`` means at least one GPU is Turing-or-newer and the option
    was not switched off. Per-model VRAM filtering happens in
    ``chat_model_setup.lamq_cuda_options``; this module knows hardware
    only.
    """
    found = detect()
    gpus = found.get('gpus') or []
    eligible = bool(not forced_off() and any(gpu.get('capability') for gpu in gpus))
    if forced_off() and found.get('present'):
        reason = 'Hidden by GROVE_LAMQ_CUDA=off.'
    elif eligible:
        reason = 'NVIDIA GPU with compute capability 7.5 or newer detected.'
    elif found.get('source') == 'pci':
        reason = ('An NVIDIA device is present but nvidia-smi is unavailable, so '
                  'its compute capability and VRAM cannot be verified. Install the '
                  'NVIDIA driver userspace (nvidia-smi) to offer LAMQ models.')
    elif found.get('present'):
        reason = ('Detected NVIDIA GPU is older than compute capability 7.5 '
                  '(Turing); the LAMQ CUDA runtime needs sm_75 or newer.')
    else:
        reason = 'No NVIDIA GPU detected; LAMQ CUDA models are not offered on this host.'
    return {
        'present': bool(found.get('present')),
        'enabled': not forced_off(),
        'forced_off': forced_off(),
        'eligible': eligible,
        'source': found.get('source'),
        'gpus': gpus,
        'max_vram_mib': max((gpu['vram_mib'] for gpu in gpus), default=0),
        'reason': reason,
        'backend': 'cuda',
        'note': ('LAMQ models are offered only for an NVIDIA GPU here. '
                 'lamq serve --device cuda runs the weights on that GPU; '
                 'Apple Silicon MLX builds are not offered by this option.'),
    }


if __name__ == '__main__':
    import json
    print(json.dumps(profile(), indent=2))

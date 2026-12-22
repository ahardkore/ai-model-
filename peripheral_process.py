"""Bounded peripheral execution; no shell or model-selected command."""
import subprocess


def run(command, timeout, **kwargs):
    try:
        return subprocess.run(command, timeout=timeout, check=True, **kwargs)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f'{command[0]} failed or timed out; check the device and permissions') from error


def stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)

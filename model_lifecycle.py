"""Optional idle release under the same lock as interactive model requests."""
import logging
import os
import threading


def idle_seconds():
    raw = os.environ.get('GROVE_MODEL_IDLE_SECONDS')
    if raw is not None:
        try:
            value = int(raw)
        except ValueError:
            return 0
        return value if 0 <= value <= 86400 else 0
    # Modest hosts hand the resident engine's RAM back after five idle
    # minutes by default; larger hosts keep the never-release default so
    # repeat turns never pay a reload. An explicit env value (including 0
    # to opt out) wins on every host.
    try:
        import low_power
        return 300 if low_power.modest() else 0
    except Exception:
        return 0


def release_if_idle(bot, lock, seconds):
    if seconds <= 0 or not lock.acquire(blocking=False):
        return False
    try:
        return bot.release_idle_engine(seconds)
    finally:
        lock.release()


def start_reaper(bot, lock, seconds):
    """No thread when disabled; caller must set the returned event on shutdown."""
    stop = threading.Event()
    if seconds > 0:
        def loop():
            while not stop.wait(min(30, max(1, seconds/4))):
                try:
                    release_if_idle(bot, lock, seconds)
                except Exception:
                    logging.exception('Could not release idle local model')
        threading.Thread(target=loop, name='Grove idle model release', daemon=True).start()
    return stop

"""Optional idle release under the same lock as interactive model requests."""
import logging
import os
import threading


def idle_seconds():
    try:
        value = int(os.environ.get('GROVE_MODEL_IDLE_SECONDS', '0'))
        return value if 0 <= value <= 86400 else 0
    except ValueError:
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

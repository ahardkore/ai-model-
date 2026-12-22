"""Small opt-in lazy references for optional, expensive specialist modules.

Uses normal importlib imports (and their import lock), without modifying
sys.modules or installing global import hooks. Import failures remain visible
when the specialist is first used.
"""
from importlib import import_module


class DeferredModule:
    def __init__(self, name):
        self._name = name

    def __getattr__(self, name):
        return getattr(import_module(self._name), name)

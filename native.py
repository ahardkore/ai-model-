"""Optional shared library for compressed projections during decoding."""
import ctypes as ct
from pathlib import Path
import numpy as np

_kernel = ct.CDLL(str(Path(__file__).with_name('grove.so').resolve())).project
_kernel.argtypes = [np.ctypeslib.ndpointer(dtype=t, flags='C_CONTIGUOUS')
                    for t in (np.float32, np.int8, np.float32)] + [ct.c_size_t]*3 + [ct.c_float]
_kernel.restype = None


class Matrix:
    __array_priority__ = 1000

    def __init__(self, weights, scale):
        if weights.dtype != np.int8 or weights.ndim != 2 or not 0 < weights.shape[0] <= 131071:
            raise ValueError('Expected an int8 projection fitting an int32 accumulator')
        self.data = np.ascontiguousarray(weights.T)
        self.scale = float(scale)
        self.shape = weights.shape

    def __rmatmul__(self, x):
        a = np.ascontiguousarray(x, dtype=np.float32)
        cols, width = self.data.shape
        if a.shape[-1] != width:
            raise ValueError('Mismatched input width')
        result = np.empty((*a.shape[:-1], cols), dtype=np.float32)
        _kernel(a, self.data, result, a.size//width, width, cols, self.scale)
        return result


_attend = ct.CDLL(str(Path(__file__).with_name('grove.so').resolve())).attend
_attend.argtypes = [np.ctypeslib.ndpointer(dtype=np.float32, flags='C_CONTIGUOUS')]*4 + [ct.c_size_t]*5
_attend.restype = None


def attention(q, k, v):
    rows, heads, dim = q.shape
    n, kv, width = k.shape
    if not (0 < rows <= n and kv and heads and heads % kv == 0 and dim == width > 0 and k.shape == v.shape):
        raise ValueError('Incompatible attention shapes')
    out = np.empty(q.shape, dtype='f')
    _attend(q, k, v, out, rows, n, heads, kv, dim)
    return out

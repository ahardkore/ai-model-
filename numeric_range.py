"""Float arithmetic that reports nonzero multiplication/division underflow."""
import math


class RangeFloat(float):
    def _result(self, other, operation):
        value = operation(float(self), float(other))
        if not math.isfinite(value):
            raise ValueError('No finite real result; rescale the units.')
        if value == 0 and self != 0 and other != 0:
            raise ValueError('Nonzero result underflowed floating-point range; rescale the units.')
        return RangeFloat(value)

    def __mul__(self, other):
        return self._result(other, lambda a, b: a*b)

    __rmul__ = __mul__

    def __truediv__(self, other):
        return self._result(other, lambda a, b: a/b)

    def __rtruediv__(self, other):
        return RangeFloat(other).__truediv__(self)


def converted(quantity, target):
    result = quantity.to(target).magnitude
    # For multiplicative conversions zero cannot arise from a nonzero input.
    # Offset conversions can legitimately produce zero (e.g. 32 F -> C).
    if result == 0 and quantity.magnitude != 0:
        zero = (0 * quantity.units).to(target).magnitude
        if zero == 0:
            raise ValueError('Nonzero conversion underflowed floating-point range; rescale the units.')
    if not math.isfinite(result):
        raise ValueError('No finite real result; rescale the units.')
    return RangeFloat(result)

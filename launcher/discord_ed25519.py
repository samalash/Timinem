"""Pure-Python RFC 8032 Ed25519 signature verifier for Discord HTTP Interactions."""

from __future__ import annotations

import hashlib

_P = 2**255 - 19
_D = -121665 * pow(121666, _P - 2, _P) % _P
_Q = 2**252 + 27742317777372353535851937790883648493
_I = pow(2, (_P - 1) // 4, _P)


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_D * y * y + 1) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = 4 * _inv(5) % _P
_BX = _xrecover(_BY)
_B = (_BX % _P, _BY % _P, 1, (_BX * _BY) % _P)
_NEUTRAL = (0, 1, 1, 0)


def _point_add(
    p: tuple[int, int, int, int], q: tuple[int, int, int, int]
) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e = b - a
    f = d - c
    g = d + c
    h = b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _scalar_mult(point: tuple[int, int, int, int], scalar: int) -> tuple[int, int, int, int]:
    result = _NEUTRAL
    addend = point
    while scalar > 0:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def _decode_point(data: bytes) -> tuple[int, int, int, int] | None:
    if len(data) != 32:
        return None
    y_bytes = bytearray(data)
    sign = (y_bytes[31] >> 7) & 1
    y_bytes[31] &= 0x7F
    y = int.from_bytes(y_bytes, "little")
    if y >= _P:
        return None

    u = (y * y - 1) % _P
    v = (_D * y * y + 1) % _P
    if v == 0:
        return None
    x = pow(u * _inv(v) % _P, (_P + 3) // 8, _P)
    if (v * x * x - u) % _P != 0:
        x = (x * _I) % _P
    if (v * x * x - u) % _P != 0:
        return None
    if x == 0 and sign == 1:
        return None
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, (x * y) % _P)


def _points_equal(p: tuple[int, int, int, int], q: tuple[int, int, int, int]) -> bool:
    x1, y1, z1, _ = p
    x2, y2, z2, _ = q
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def verify_ed25519(public_key_hex: str, signature_hex: str, message: bytes) -> bool:
    """Verify an Ed25519 signature per RFC 8032 without third-party native deps."""
    try:
        public_key = bytes.fromhex(public_key_hex)
        signature = bytes.fromhex(signature_hex)
    except ValueError:
        return False

    if len(public_key) != 32 or len(signature) != 64:
        return False

    point_a = _decode_point(public_key)
    point_r = _decode_point(signature[:32])
    if point_a is None or point_r is None:
        return False

    s = int.from_bytes(signature[32:], "little")
    if s >= _Q:
        return False

    h = int.from_bytes(
        hashlib.sha512(signature[:32] + public_key + message).digest(),
        "little",
    ) % _Q

    lhs = _scalar_mult(_B, s)
    rhs = _point_add(point_r, _scalar_mult(point_a, h))
    return _points_equal(lhs, rhs)

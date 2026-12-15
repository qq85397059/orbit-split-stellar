"""Minimal zero-dependency Stellar client for OrbitSplit.

Implements just enough of the protocol to build, sign and submit a
multi-operation payment transaction on testnet:

- Ed25519 signing (RFC 8032, pure Python — fine for a demo key used once)
- StrKey encoding (G... account ids, CRC16-XModem checksum)
- XDR encoding of a v1 TransactionEnvelope with payment operations
- Horizon submission

Zero dependencies means judges can clone and run with a stock Python 3,
no pip install and no network access to a package index. For production
mainnet use, prefer the official `stellar-sdk`.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import struct

# ---------------------------------------------------------------- Ed25519
# Curve parameters (RFC 8032). Pure-Python reference-style arithmetic.
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = (4 * pow(5, _Q - 2, _Q)) % _Q
_BX = _xrecover(_BY)
_B = (_BX, _BY)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    x3 = (x1 * y2 + x2 * y1) * denom % _Q
    denom = pow(1 - _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    y3 = (y1 * y2 + x1 * x2) * denom % _Q
    return x3, y3


def _scalarmult(p, e: int):
    if e == 0:
        return (0, 1)
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _encode_point(p) -> bytes:
    x, y = p
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8)) for i in range(32))


def _hint(m: bytes) -> int:
    h = hashlib.sha512(m).digest()
    return int.from_bytes(h, "little")


class Keypair:
    """A throwaway Ed25519 keypair. Secret never leaves memory."""

    def __init__(self, seed: bytes | None = None):
        self._seed = seed or secrets.token_bytes(32)
        h = hashlib.sha512(self._seed).digest()
        a = int.from_bytes(h[:32], "little")
        a &= (1 << 254) - 8
        a |= 1 << 254
        self._a = a
        self._prefix = h[32:]
        self.public_key_bytes = _encode_point(_scalarmult(_B, a))

    @classmethod
    def random(cls) -> "Keypair":
        return cls()

    @property
    def public_key(self) -> str:
        return strkey_encode(self.public_key_bytes)

    def sign(self, message: bytes) -> bytes:
        r = _hint(self._prefix + message) % _L
        r_point = _encode_point(_scalarmult(_B, r))
        s = (r + _hint(r_point + self.public_key_bytes + message) * self._a) % _L
        return r_point + s.to_bytes(32, "little")


# ------------------------------------------------------------------ StrKey
def _crc16(data: bytes) -> bytes:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return struct.pack("<H", crc)


def strkey_encode(raw_public_key: bytes) -> str:
    payload = bytes([6 << 3]) + raw_public_key  # version byte for G... accounts
    return base64.b32encode(payload + _crc16(payload)).decode().rstrip("=")


def strkey_decode(address: str) -> bytes:
    padded = address + "=" * (-len(address) % 8)
    raw = base64.b32decode(padded)
    payload, checksum = raw[:-2], raw[-2:]
    if _crc16(payload) != checksum or payload[0] != (6 << 3):
        raise ValueError(f"invalid Stellar account id: {address}")
    return payload[1:]


# --------------------------------------------------------------------- XDR
def _i32(v: int) -> bytes:
    return struct.pack(">i", v)


def _u32(v: int) -> bytes:
    return struct.pack(">I", v)


def _i64(v: int) -> bytes:
    return struct.pack(">q", v)


def _muxed_account(raw_public_key: bytes) -> bytes:
    return _i32(0) + raw_public_key  # KEY_TYPE_ED25519


def build_payment_tx(
    source: Keypair,
    sequence: int,
    payments: list[tuple[str, int]],  # (destination G..., amount in stroops)
    memo_hash: bytes,
    network_passphrase: str,
    fee_per_op: int = 100,
    max_time: int = 0,
) -> str:
    """Build + sign a v1 envelope; return base64 XDR for Horizon."""
    if len(memo_hash) != 32:
        raise ValueError("memo hash must be 32 bytes")
    tx = b"".join([
        _muxed_account(source.public_key_bytes),
        _u32(fee_per_op * len(payments)),
        _i64(sequence),
        _i32(1), _i64(0), _i64(max_time),          # PRECOND_TIME, min=0
        _i32(3), memo_hash,                          # MEMO_HASH
        _u32(len(payments)),
    ])
    for destination, stroops in payments:
        tx += b"".join([
            _u32(0),                                 # no per-op source account
            _i32(1),                                 # PAYMENT
            _muxed_account(strkey_decode(destination)),
            _i32(0),                                 # native asset (XLM)
            _i64(stroops),
        ])
    tx += _i32(0)                                    # ext v0

    network_id = hashlib.sha256(network_passphrase.encode()).digest()
    payload = network_id + _i32(2) + tx              # ENVELOPE_TYPE_TX
    signature = source.sign(hashlib.sha256(payload).digest())

    envelope = b"".join([
        _i32(2), tx,
        _u32(1),                                     # one signature
        source.public_key_bytes[-4:],                # hint
        _u32(len(signature)), signature,             # opaque<> (64 B, no padding)
    ])
    return base64.b64encode(envelope).decode()

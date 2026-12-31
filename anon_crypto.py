#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anon-leak v2 使用的 Ed25519 和签名记录编码。

本模块只依赖 Python 标准库。Ed25519 实现遵循 RFC 8032；所有记录字段使用
固定长度二进制编码，避免文本分隔符或 JSON 键顺序造成签名歧义。
"""

import hashlib
import secrets
import struct


SIGNATURE_VERSION = 2
NORMALIZATION_VERSION = "aln-norm-v1"
SIGNED_SCHEME = "anon-leak-record-v2"

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)

_CHAIN_DOMAIN = b"anon-leak-chain-v2\x00"
_SIGN_DOMAIN = b"anon-leak-signature-v2\x00"
_RECORD_DOMAIN = b"anon-leak-record-v2\x00"


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = (x * _I) % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _xrecover(_BY)
_BASE = (_BX, _BY, 1, (_BX * _BY) % _P)
_IDENTITY = (0, 1, 1, 0)


def _point_add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (2 * _D * t1 * t2) % _P
    d = (2 * z1 * z2) % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return ((e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P)


def _scalar_mult(point, scalar):
    result = _IDENTITY
    addend = point
    while scalar:
        if scalar & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        scalar >>= 1
    return result


def _point_equal(p, q):
    x1, y1, z1, _ = p
    x2, y2, z2, _ = q
    return ((x1 * z2 - x2 * z1) % _P == 0 and
            (y1 * z2 - y2 * z1) % _P == 0)


def _encode_point(point):
    x, y, z, _ = point
    zi = pow(z, _P - 2, _P)
    x = (x * zi) % _P
    y = (y * zi) % _P
    encoded = y | ((x & 1) << 255)
    return encoded.to_bytes(32, "little")


def _decode_point(encoded):
    if not isinstance(encoded, bytes) or len(encoded) != 32:
        return None
    value = int.from_bytes(encoded, "little")
    sign = value >> 255
    y = value & ((1 << 255) - 1)
    if y >= _P:
        return None
    x = _xrecover(y)
    if (-x * x + y * y - 1 - _D * x * x * y * y) % _P != 0:
        return None
    if x == 0 and sign:
        return None
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, (x * y) % _P)


def _secret_scalar(seed):
    digest = hashlib.sha512(seed).digest()
    scalar_bytes = bytearray(digest[:32])
    scalar_bytes[0] &= 248
    scalar_bytes[31] &= 63
    scalar_bytes[31] |= 64
    return int.from_bytes(scalar_bytes, "little"), digest[32:]


def generate_seed():
    """生成 32 字节随机 Ed25519 私钥种子。"""
    return secrets.token_bytes(32)


def public_key_from_seed(seed):
    """从 32 字节私钥种子派生 32 字节公钥。"""
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    scalar, _ = _secret_scalar(seed)
    return _encode_point(_scalar_mult(_BASE, scalar & ((1 << 255) - 1)))


def sign(seed, message):
    """返回 64 字节 Ed25519 签名。"""
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    if not isinstance(message, bytes):
        raise ValueError("Ed25519 message must be bytes")
    scalar, prefix = _secret_scalar(seed)
    digest = hashlib.sha512(prefix + message).digest()
    nonce = int.from_bytes(digest, "little") % _L
    encoded_r = _encode_point(_scalar_mult(_BASE, nonce))
    public_key = _encode_point(_scalar_mult(_BASE, scalar & ((1 << 255) - 1)))
    challenge = int.from_bytes(
        hashlib.sha512(encoded_r + public_key + message).digest(), "little"
    ) % _L
    response = (nonce + challenge * scalar) % _L
    return encoded_r + response.to_bytes(32, "little")


def verify(public_key, message, signature):
    """验证 Ed25519 签名；格式错误、弱公钥和无效签名均返回 False。"""
    if (not isinstance(public_key, bytes) or len(public_key) != 32 or
            not isinstance(signature, bytes) or len(signature) != 64 or
            not isinstance(message, bytes)):
        return False
    public_point = _decode_point(public_key)
    r_point = _decode_point(signature[:32])
    if public_point is None or r_point is None:
        return False
    response = int.from_bytes(signature[32:], "little")
    if response >= _L:
        return False
    if _point_equal(_scalar_mult(public_point, 8), _IDENTITY):
        return False
    if _point_equal(_scalar_mult(r_point, 8), _IDENTITY):
        return False
    challenge = int.from_bytes(
        hashlib.sha512(signature[:32] + public_key + message).digest(), "little"
    ) % _L
    left = _scalar_mult(_BASE, response)
    right = _point_add(r_point, _scalar_mult(public_point, challenge))
    return _point_equal(left, right)


def make_chain_id(public_key, nonce):
    """为一个匿名公钥和随机起点生成唯一链 ID。"""
    if len(public_key) != 32 or len(nonce) != 32:
        raise ValueError("public key and chain nonce must be 32 bytes")
    return hashlib.sha256(_CHAIN_DOMAIN + public_key + nonce).digest()


def record_message(chain_id, index, public_key, prev_id, content_hash):
    """返回第 index 帖的规范签名消息。"""
    if (len(chain_id) != 32 or len(public_key) != 32 or
            len(content_hash) != 32 or index < 1 or index >= 2 ** 64):
        raise ValueError("invalid signed record field")
    if prev_id in (b"", b"\x00" * 32):
        previous = b"\x00" * 32
    elif len(prev_id) == 32:
        previous = prev_id
    else:
        raise ValueError("previous record id must be empty or 32 bytes")
    normalization = NORMALIZATION_VERSION.encode("ascii")
    return (
        _SIGN_DOMAIN +
        chain_id +
        struct.pack(">Q", index) +
        public_key +
        previous +
        content_hash +
        struct.pack(">H", len(normalization)) +
        normalization
    )


def make_record_id(message, signature):
    """摘要完整签名记录，供下一帖的 prev 引用。"""
    if len(signature) != 64:
        raise ValueError("Ed25519 signature must be 64 bytes")
    return hashlib.sha256(_RECORD_DOMAIN + message + signature).digest()

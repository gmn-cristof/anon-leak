#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anon-leak v2 使用的 Ed25519 和签名记录编码。

Ed25519 由 cryptography 提供，底层使用经过长期维护的 OpenSSL 实现。
记录字段使用固定长度二进制编码，避免文本分隔符或 JSON 键顺序造成签名歧义。
"""

import hashlib
import secrets
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


SIGNATURE_VERSION = 2
NORMALIZATION_VERSION = "aln-norm-v1"
SIGNED_SCHEME = "anon-leak-record-v2"

_CHAIN_DOMAIN = b"anon-leak-chain-v2\x00"
_SIGN_DOMAIN = b"anon-leak-signature-v2\x00"
_RECORD_DOMAIN = b"anon-leak-record-v2\x00"


def generate_seed():
    """生成 32 字节随机 Ed25519 私钥种子。"""
    return secrets.token_bytes(32)


def public_key_from_seed(seed):
    """从 32 字节私钥种子派生 32 字节公钥。"""
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    private_key = Ed25519PrivateKey.from_private_bytes(seed)
    return private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def sign(seed, message):
    """返回 64 字节 Ed25519 签名。"""
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    if not isinstance(message, bytes):
        raise ValueError("Ed25519 message must be bytes")
    return Ed25519PrivateKey.from_private_bytes(seed).sign(message)


def verify(public_key, message, signature):
    """验证 Ed25519 签名；格式错误或无效签名均返回 False。"""
    if (not isinstance(public_key, bytes) or len(public_key) != 32 or
            not isinstance(signature, bytes) or len(signature) != 64 or
            not isinstance(message, bytes)):
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(public_key)
        key.verify(signature, message)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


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

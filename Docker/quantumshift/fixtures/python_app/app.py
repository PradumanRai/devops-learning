"""Fixture app: deliberately uses quantum-vulnerable cryptography."""
import hashlib

import jwt
from cryptography.hazmat.primitives.asymmetric import dsa, ec, rsa
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

KEY_BITS = 2048


def make_rsa():
    return rsa.generate_private_key(public_exponent=65537, key_size=KEY_BITS)


def make_rsa_dynamic(bits):
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


def make_ec():
    return ec.generate_private_key(ec.SECP256R1())


def make_dsa():
    return dsa.generate_private_key(key_size=3072)


def kex():
    return X25519PrivateKey.generate()


def sign(payload, key):
    return jwt.encode(payload, key, algorithm="RS256")


def verify(token, key):
    return jwt.decode(token, key, algorithms=["ES256", "HS256"])


def checksum(data):
    return hashlib.md5(data).hexdigest()


def safe_hash(data):
    return hashlib.sha256(data).hexdigest()


def not_crypto():
    return len("rsa.generate_private_key")

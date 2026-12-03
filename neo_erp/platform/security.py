"""Passwords, sign-in tokens and permission checks.

Passwords are hashed with scrypt from the standard library. Tokens are random
and only their SHA-256 hash is stored, so a database leak does not leak sessions.
"""

import hashlib
import hmac
import secrets
from fnmatch import fnmatchcase

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    check = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    return hmac.compare_digest(check.hex(), digest)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def allows(granted: list[str] | set[str], needed: str) -> bool:
    """True if any granted pattern covers the needed permission.

    allows(["procurement.*"], "procurement.purchase_order:approve") -> True
    allows(["*:read"], "finance.journal:read") -> True
    """
    return any(fnmatchcase(needed, pattern) for pattern in granted)

"""Two-factor sign-in (TOTP, RFC 6238) with single-use recovery codes.

The same file is used by the server and the agent. No storage here: the caller
keeps the encrypted secret, the last accepted step and the hashed recovery codes.
"""
import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
from urllib.parse import quote

import segno

STEP = 30
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def match(secret: str, code, last=0):
    """The step this code belongs to, or None. One step of clock drift is accepted; a step
    already used (or older) is refused, so a code seen over the shoulder can't be replayed."""
    code = re.sub(r"\s", "", str(code or ""))
    if not secret or not re.fullmatch(r"[0-9]{6}", code):
        return None
    now = int(time.time()) // STEP
    for step in (now, now - 1, now + 1):
        if step > (last or 0) and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def _digest(code) -> str:
    return hashlib.sha256(re.sub(r"[^A-Z0-9]", "", str(code or "").upper()).encode()).hexdigest()


def new_recovery(count=8):
    """(codes to show once, hashes to keep)"""
    raw = ["".join(secrets.choice(ALPHABET) for _ in range(12)) for _ in range(count)]
    return ["-".join(r[i:i + 4] for i in range(0, 12, 4)) for r in raw], [_digest(r) for r in raw]


def spend_recovery(code, hashes):
    """The remaining hashes if this code is valid, otherwise None."""
    d = _digest(code)
    return [h for h in hashes if h != d] if d in hashes else None


def enrolment(secret: str, username: str, issuer: str) -> dict:
    label = quote(f"{issuer}:{username}")
    uri = f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
    return {"secret": secret, "qr": segno.make(uri, error="m").svg_data_uri(scale=5, border=3, light="#fff")}

"""Minimal bencode encoder/decoder (BEP-3).

decode() keeps the exact raw bytes of the `info` dictionary so the
info-hash can be computed on what was actually sent, never on a re-encoding.
"""


class BencodeError(ValueError):
    pass


def encode(obj) -> bytes:
    if isinstance(obj, bool):
        obj = int(obj)
    if isinstance(obj, int):
        return b"i%de" % obj
    if isinstance(obj, str):
        obj = obj.encode("utf-8")
    if isinstance(obj, (bytes, bytearray)):
        return b"%d:%s" % (len(obj), bytes(obj))
    if isinstance(obj, (list, tuple)):
        return b"l" + b"".join(encode(x) for x in obj) + b"e"
    if isinstance(obj, dict):
        items = []
        for k, v in obj.items():
            kb = k.encode("utf-8") if isinstance(k, str) else bytes(k)
            items.append((kb, v))
        items.sort(key=lambda kv: kv[0])
        return b"d" + b"".join(encode(k) + encode(v) for k, v in items) + b"e"
    raise BencodeError(f"type non encodable : {type(obj).__name__}")


MAX_DEPTH = 50


def _decode(data: bytes, i: int, depth: int = 0):
    if depth > MAX_DEPTH:
        raise BencodeError("structure trop imbriquée")
    if i >= len(data):
        raise BencodeError("fin de données inattendue")
    c = data[i:i + 1]
    if c == b"i":
        end = data.index(b"e", i)
        raw = data[i + 1:end]
        if not raw or (raw != b"0" and raw.lstrip(b"-").startswith(b"0")) or raw == b"-0":
            raise BencodeError("entier invalide")
        return int(raw), end + 1
    if c == b"l":
        out, i = [], i + 1
        while data[i:i + 1] != b"e":
            v, i = _decode(data, i, depth + 1)
            out.append(v)
        return out, i + 1
    if c == b"d":
        out, i = {}, i + 1
        last = None
        while data[i:i + 1] != b"e":
            k, i = _decode(data, i, depth + 1)
            if not isinstance(k, bytes):
                raise BencodeError("clé de dictionnaire non textuelle")
            if last is not None and k <= last:
                raise BencodeError("clés de dictionnaire non triées")
            last = k
            start = i
            v, i = _decode(data, i, depth + 1)
            out[k] = v
            if k == b"info":
                out[b"__info_raw__"] = data[start:i]
        return out, i + 1
    if c.isdigit():
        colon = data.index(b":", i)
        n = int(data[i:colon])
        start = colon + 1
        if start + n > len(data):
            raise BencodeError("chaîne tronquée")
        return data[start:start + n], start + n
    raise BencodeError(f"octet inattendu {c!r} à la position {i}")


def decode(data: bytes):
    try:
        value, end = _decode(data, 0)
    except (IndexError, ValueError) as exc:
        if isinstance(exc, BencodeError):
            raise
        raise BencodeError(str(exc)) from exc
    if end != len(data):
        raise BencodeError("données en trop après la fin")
    return value

"""Read photos the way viewers show them, and keep their colour profile, which OpenCV drops."""
import os
import struct
import zlib

import cv2
import numpy as np


class Unreadable(ValueError):
    """A file that is not a picture, or is damaged."""


def _segments(data):
    """The marker segments of a JPEG up to its picture data."""
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        marker, size = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if marker == 0xDA:
            return
        yield marker, data[at + 4:at + 2 + size]
        at += 2 + size


def _chunks(data):
    at = 8
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        yield kind, data[at + 8:at + 8 + size]
        at += 12 + size


def profile(data):
    """The colour profile inside a JPEG or PNG, or None. Phones store wide colours that look dull without it."""
    if data[:2] == b"\xff\xd8":
        parts = {body[12]: body[14:] for marker, body in _segments(data)
                 if marker == 0xE2 and body[:12] == b"ICC_PROFILE\0" and len(body) > 14}
        return b"".join(parts[n] for n in sorted(parts)) or None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        for kind, body in _chunks(data):
            if kind == b"iCCP":
                try:
                    decoder = zlib.decompressobj()
                    raw = decoder.decompress(body.split(b"\0", 1)[1][1:], 16 * 1024 * 1024)
                    return raw if decoder.eof else None
                except (zlib.error, IndexError):
                    return None
    return None


def read(path):
    """(picture as BGR, colour profile). A photo taken with the phone upright comes back upright."""
    if not os.path.isfile(path):
        raise Unreadable(f"photo not found: {path}")
    with open(path, "rb") as f:
        data = f.read()
    picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if picture is None:
        raise Unreadable(f"{os.path.basename(path)} is not a picture that can be read. Save it as JPEG or PNG first")
    return picture, profile(data)


def write(path, picture, icc=None):
    done, data = cv2.imencode(".png", picture)
    if not done:
        raise OSError("the picture could not be written as PNG")
    data = data.tobytes()
    if icc and icc[16:20] == b"RGB ":
        body = b"icc\0\0" + zlib.compress(icc)
        chunk = struct.pack(">I", len(body)) + b"iCCP" + body + struct.pack(">I", zlib.crc32(b"iCCP" + body))
        data = data[:33] + chunk + data[33:]        # right after the header, before any pixels
    with open(path, "wb") as f:
        f.write(data)


def split_paths(value):
    """Names from a comma-separated list. A comma inside an existing file name is part of the name."""
    pieces, paths, start = str(value or "").split(","), [], 0
    while start < len(pieces):
        end = next((e for e in range(len(pieces), start, -1) if os.path.isfile(",".join(pieces[start:e]).strip())),
                   start + 1)
        name = ",".join(pieces[start:end]).strip()
        if name:
            paths.append(name)
        start = end
    return paths

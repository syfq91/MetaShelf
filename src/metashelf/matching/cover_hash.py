"""Perceptual cover-image hashing for auto-match verification.

ComicTagger identifies issues partly by comparing cover images; we use the
same idea defensively: a candidate issue whose Comic Vine cover looks
nothing like the archive's first page is rejected (left unmatched for
manual review) instead of silently mis-tagging the file.
"""

from io import BytesIO

from PIL import Image

# Maximum Hamming distance (of 64 bits) between average hashes for a match.
COVER_HASH_MAX_DISTANCE = 10


def image_average_hash(data: bytes, hash_size: int = 8) -> int | None:
    """Compute an average-hash perceptual fingerprint, or None if unreadable."""
    try:
        with Image.open(BytesIO(data)) as img:
            small = img.convert("L").resize((hash_size, hash_size), Image.Resampling.LANCZOS)
            pixels = small.tobytes()
    except Exception:  # noqa: BLE001 - any decode failure means "no hash available"
        return None
    mean = sum(pixels) / len(pixels)
    value = 0
    for pixel in pixels:
        value = (value << 1) | (1 if pixel > mean else 0)
    return value


def hash_distance(a: int, b: int) -> int:
    """Hamming distance between two perceptual hashes."""
    return bin(a ^ b).count("1")


def covers_look_same(local: bytes, remote: bytes) -> bool | None:
    """True/False if both covers hash successfully, else None (unknown)."""
    local_hash = image_average_hash(local)
    remote_hash = image_average_hash(remote)
    if local_hash is None or remote_hash is None:
        return None
    return hash_distance(local_hash, remote_hash) <= COVER_HASH_MAX_DISTANCE

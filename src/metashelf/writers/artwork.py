"""Artwork downloader with SSRF, content-type, size, and Pillow validation."""

import asyncio
import ipaddress
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

from metashelf.writers.atomic import atomic_write_bytes

ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
MAX_ARTWORK_BYTES = 20 * 1024 * 1024  # 20 MiB
MAX_REDIRECTS = 5
# Guard against decompression bombs: refuse images over ~50 MP (Pillow's
# own warning threshold is ~89 MP and only warns).
Image.MAX_IMAGE_PIXELS = 50_000_000


class ArtworkDownloadError(RuntimeError):
    """Raised when downloading or validating artwork fails."""


@dataclass
class DownloadedArtwork:
    """Metadata about a validated, saved artwork file."""

    path: Path
    width: int
    height: int


def validate_artwork_url(url: str) -> None:
    """Ensure artwork URL uses http(s) and does not target local/private hosts."""
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ArtworkDownloadError(f"Unsupported artwork URL: {url}")

    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ArtworkDownloadError(f"Refused local artwork host: {host}")

    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_unspecified
            or ip.is_multicast
        ):
            raise ArtworkDownloadError(f"Refused non-public artwork IP: {host}")
    except ValueError:
        pass  # hostname, not an IP literal — nothing more to check at this layer


def _validate_image(data: bytes) -> tuple[int, int]:
    """Verify image bytes with Pillow and return (width, height). Sync/CPU-bound."""
    with Image.open(BytesIO(data)) as img:
        img.verify()
    with Image.open(BytesIO(data)) as img2:
        return img2.size


async def download_bytes_capped(
    http_client: httpx.AsyncClient,
    url: str,
    allow_redirects: bool,
) -> bytes:
    """Stream a URL to memory, enforcing the size cap while reading.

    Redirects are followed manually (when allowed) so every hop's URL is
    revalidated — a redirect to a private/local host is refused rather
    than trusted.
    """
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        validate_artwork_url(current)
        async with http_client.stream(
            "GET", current, timeout=30.0, follow_redirects=False
        ) as resp:
            if allow_redirects and resp.is_redirect:
                location = resp.headers.get("location")
                if not location:
                    raise ArtworkDownloadError(f"Redirect without Location from {current}")
                current = str(httpx.URL(current).join(location))
                continue
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
                raise ArtworkDownloadError(
                    f"Invalid image content-type '{content_type}' from {current}"
                )
            chunks = bytearray()
            async for chunk in resp.aiter_bytes():
                chunks.extend(chunk)
                if len(chunks) > MAX_ARTWORK_BYTES:
                    raise ArtworkDownloadError(
                        f"Artwork exceeds {MAX_ARTWORK_BYTES} bytes limit"
                    )
            return bytes(chunks)
    raise ArtworkDownloadError(f"Too many redirects from {url}")


async def download_artwork(
    http_client: httpx.AsyncClient,
    url: str,
    target: Path,
    allow_redirects: bool = False,
) -> DownloadedArtwork:
    """Download, validate, and atomically save artwork to target."""
    try:
        data = await download_bytes_capped(http_client, url, allow_redirects)
    except httpx.HTTPError as exc:
        raise ArtworkDownloadError(f"Failed to download artwork from {url}: {exc}") from exc

    try:
        width, height = await asyncio.to_thread(_validate_image, data)
    except (UnidentifiedImageError, OSError) as exc:
        raise ArtworkDownloadError(f"Invalid image payload from {url}: {exc}") from exc

    atomic_write_bytes(target, data)
    return DownloadedArtwork(path=target, width=width, height=height)

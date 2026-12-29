"""Pictures that people send, made anew: small, and without anything else inside (ADR-004)."""

import base64
import binascii
import re
import threading
from io import BytesIO

from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError

LARGEST_FILE = 2 * 1024 * 1024
# A tiny file can claim to be enormous. JPEG is read in a smaller size at once, PNG is not.
_MOST_POINTS = {"PNG": 10_000_000, "JPEG": 50_000_000}
_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg"}
_ONE_AT_A_TIME = threading.Lock()  # each may take 100 MB of the memory of the process


def from_address(address: str) -> bytes:
    """The content of a `data:` address. ValueError if it is none."""
    found = re.fullmatch(r"data:image/(?:png|jpeg);base64,([A-Za-z0-9+/]+=*)", address)
    if found is None:
        raise ValueError("not a picture")
    try:
        content = base64.b64decode(found[1], validate=True)
    except binascii.Error:
        raise ValueError("not base64") from None
    if len(content) > LARGEST_FILE:
        raise ValueError("too large")
    return content


def small_picture(content: bytes, most: tuple[int, int]) -> tuple[str, bytes]:
    """(media type, content) of at most that width and height. ValueError if it is no PNG or
    JPEG. For a thread of its own."""
    with _ONE_AT_A_TIME:
        # WeasyPrint has this switched on for the whole process as soon as it is imported
        tolerant, ImageFile.LOAD_TRUNCATED_IMAGES = ImageFile.LOAD_TRUNCATED_IMAGES, False
        try:
            return _small(content, most)
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
            raise ValueError("not a picture") from None
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = tolerant


def _small(content: bytes, most: tuple[int, int]) -> tuple[str, bytes]:
    with Image.open(BytesIO(content), formats=list(_TYPES)) as opened:
        # Some cameras put a second picture into a JPEG, which then has another name: MPO.
        kind = "PNG" if opened.format == "PNG" else "JPEG"
        if opened.width * opened.height > _MOST_POINTS[kind]:
            raise ValueError("too many points")
        side = max(most) * 2  # it may still be turned
        if kind == "JPEG":
            opened.draft("RGB", (side, side))
        picture = opened if opened.mode in ("RGB", "RGBA", "L") else _with_colors(opened)
        picture.thumbnail((side, side))
        picture = ImageOps.exif_transpose(picture)
        picture = picture.convert("RGB" if kind == "JPEG" else "RGBA")
    picture.thumbnail(most)
    # without what the original said about itself, like where a photo was taken
    clean = Image.new(picture.mode, picture.size)
    clean.paste(picture)
    made = BytesIO()
    clean.save(made, kind, **({"quality": 90} if kind == "JPEG" else {"optimize": True}))
    return _TYPES[kind], made.getvalue()


def _with_colors(picture: Image.Image) -> Image.Image:
    if picture.mode.startswith("I"):  # 16 bits of grey, which `convert` would cut off at 255
        return picture.convert("F").point(lambda value: value * (1 / 256)).convert("L")
    return picture.convert("RGBA")

"""Pictures that people send, made anew: small, and without anything else inside."""

import base64
import binascii
import re
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

LARGEST_FILE = 2 * 1024 * 1024
_MOST_POINTS = 40_000_000  # a tiny file can claim to be enormous
_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg"}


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
    JPEG."""
    try:
        with Image.open(BytesIO(content), formats=list(_TYPES)) as opened:
            kind = opened.format or ""
            if opened.width * opened.height > _MOST_POINTS:
                raise ValueError("too many points")
            picture = ImageOps.exif_transpose(opened)
            picture = picture.convert("RGB" if kind == "JPEG" else "RGBA")
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("not a picture") from None
    picture.thumbnail(most)
    # without what the original said about itself, like where a photo was taken
    clean = Image.new(picture.mode, picture.size)
    clean.paste(picture)
    made = BytesIO()
    clean.save(made, kind, **({"quality": 90} if kind == "JPEG" else {"optimize": True}))
    return _TYPES[kind], made.getvalue()

"""Pictures that people send (AC-SET-16, 17)."""

from io import BytesIO

import pytest
from PIL import Image, ImageFile

from app.core.pictures import small_picture

MOST = (600, 300)


def file(picture: Image.Image, kind: str, **more) -> bytes:
    made = BytesIO()
    picture.save(made, kind, **more)
    return made.getvalue()


def opened(content: bytes) -> Image.Image:
    return Image.open(BytesIO(content))


def test_ac_set_16_small_and_clean():
    exif = Image.Exif()
    exif[0x010E] = "where it was taken"
    photo = file(Image.new("RGB", (4000, 1000), "red"), "JPEG", exif=exif)
    media_type, small = small_picture(photo, MOST)
    assert (media_type, opened(small).size) == ("image/jpeg", (600, 150))
    assert b"where it was taken" in photo and b"where it was taken" not in small
    # a small one keeps its size, and what is transparent stays so
    media_type, small = small_picture(file(Image.new("RGBA", (50, 20)), "PNG"), MOST)
    assert (media_type, opened(small).size) == ("image/png", (50, 20))
    assert opened(small).getpixel((0, 0)) == (0, 0, 0, 0)


def test_a_photo_that_was_turned():
    exif = Image.Exif()
    exif[0x0112] = 6  # to be turned by 90 degrees
    turned = file(Image.new("RGB", (400, 100), "red"), "JPEG", exif=exif)
    assert opened(small_picture(turned, MOST)[1]).size == (75, 300)


def test_a_jpeg_with_a_second_picture():
    one, two = Image.new("RGB", (80, 40), "red"), Image.new("RGB", (80, 40), "blue")
    both = file(one, "MPO", save_all=True, append_images=[two])
    media_type, small = small_picture(both, MOST)
    assert (media_type, opened(small).format) == ("image/jpeg", "JPEG")


def test_colors_of_every_kind():
    grey = Image.new("I;16", (10, 10), 30_000)
    [red, green, blue, seen] = opened(small_picture(file(grey, "PNG"), MOST)[1]).getpixel((0, 0))
    assert red == green == blue and abs(red - 117) <= 1 and seen == 255
    for mode in ("1", "L", "LA", "P"):
        assert small_picture(file(Image.new(mode, (10, 10)), "PNG"), MOST)[0] == "image/png"
    four = file(Image.new("CMYK", (10, 10)), "JPEG")
    assert small_picture(four, MOST)[0] == "image/jpeg"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"a text",
        file(Image.new("RGB", (9, 9)), "GIF"),
        file(Image.effect_noise((900, 900), 50), "PNG")[:200_000],  # the first part of it
        file(Image.new("1", (10_000, 5_000)), "PNG"),
    ],
)
@pytest.mark.parametrize("tolerant", [False, True])
def test_ac_set_17_no_picture(content, tolerant, monkeypatch):
    # True: as it is after the first PDF was made
    monkeypatch.setattr(ImageFile, "LOAD_TRUNCATED_IMAGES", tolerant)
    with pytest.raises(ValueError):
        small_picture(content, MOST)
    assert ImageFile.LOAD_TRUNCATED_IMAGES is tolerant

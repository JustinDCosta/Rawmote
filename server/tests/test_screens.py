"""Reading screenshots, with the real Tesseract."""

import io
import shutil

import pytest
from PIL import Image, ImageDraw, ImageFont

from rawmote import screens

WINDOW = ["Forza Horizon 5", "Downloading 62%", "9 minutes remaining"]


def screenshot(ink: str, ground: str, width: int = 1280) -> bytes:
    image = Image.new("RGB", (width, 720), ground)
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=22)
    for number, line in enumerate(WINDOW):
        draw.text((80, 120 + 60 * number), line, ink, font=font)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82)
    return out.getvalue()


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
@pytest.mark.parametrize(("ink", "ground"), [("black", "white"), ("#d0d0d0", "#0c0c0c")])
def test_text_is_read_from_light_and_dark_windows(ink, ground):
    assert screens.read_text(screenshot(ink, ground)).splitlines() == WINDOW


def test_the_last_screens_share_a_picture_if_there_are_too_many():
    shots = [screenshot("black", "white"), screenshot("black", "white"), screenshot("black", "white", width=1600)]
    assert screens.fit(shots, 3) == shots
    first, shared = screens.fit(shots, 2)
    assert first == shots[0]
    with Image.open(io.BytesIO(shared)) as image:
        assert image.size == (2880, 720)


def test_big_screens_are_made_smaller_and_small_ones_left_alone():
    small, big = screenshot("black", "white"), screenshot("black", "white", width=3840)
    assert screens.shrink(small) == small
    with Image.open(io.BytesIO(screens.shrink(big))) as image:
        assert image.size == (1600, 300)

"""Getting screenshots ready: smaller for sending and showing, or read into plain text."""

from __future__ import annotations

import io
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat

SHOWN_WIDTH = 1600
OCR_LANGUAGES = "eng+fra"
TEXT_LIMIT = 6000


def shrink(jpeg: bytes, width: int = SHOWN_WIDTH) -> bytes:
    with Image.open(io.BytesIO(jpeg)) as image:
        if image.width <= width:
            return jpeg
        image = image.convert("RGB")
        image.thumbnail((width, width * 4), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=82)
        return out.getvalue()


def fit(shots: list[bytes], most: int) -> list[bytes]:
    """Screenshots as a model gets them. If it takes fewer pictures than there are screens, the last ones share one."""
    small = [shrink(shot) for shot in shots]
    if len(small) <= most:
        return small
    images = [Image.open(io.BytesIO(shot)).convert("RGB") for shot in small[most - 1 :]]
    sheet = Image.new("RGB", (sum(image.width for image in images), max(image.height for image in images)))
    left = 0
    for image in images:
        sheet.paste(image, (left, 0))
        left += image.width
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=82)
    return [*small[: most - 1], out.getvalue()]


def read_text(jpeg: bytes) -> str:
    """Read the text on a screenshot with Tesseract."""
    with Image.open(io.BytesIO(jpeg)) as image:
        grey = ImageOps.autocontrast(image.convert("L"))
        # Tesseract expects dark letters on a light page; most installers and terminals are the reverse.
        if ImageStat.Stat(grey).mean[0] < 128:
            grey = ImageOps.invert(grey)
        grey = grey.resize((grey.width * 2, grey.height * 2), Image.Resampling.BICUBIC)
        page = io.BytesIO()
        grey.save(page, "PNG", compress_level=1)
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", OCR_LANGUAGES, "--psm", "3"],
        input=page.getvalue(),
        capture_output=True,
        timeout=90,
        check=True,
    )
    lines = (" ".join(line.split()) for line in result.stdout.decode("utf-8", "replace").splitlines())
    return "\n".join(line for line in lines if len(line) > 1)[:TEXT_LIMIT]


def number_card(number: str) -> bytes:
    """A picture of a number, used to find out whether a model really receives pictures."""
    image = Image.new("RGB", (420, 180), "white")
    ImageDraw.Draw(image).text((60, 40), number, fill="black", font=ImageFont.load_default(size=96))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()

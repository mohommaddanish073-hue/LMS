"""Generate clean, professional cover images for catalogue books.

Used when a book has no uploaded cover, so every title in the catalogue shows a
real cover instead of a blank placeholder.
"""

from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 600, 800
NAVY_TOP = (29, 53, 87)
NAVY_BOTTOM = (16, 35, 58)
BRASS = (196, 154, 92)
PAPER = (243, 238, 228)
PAPER_MUTED = (196, 208, 220)

BOLD_FONTS = [
    r"C:\Windows\Fonts\georgiab.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
REGULAR_FONTS = [
    r"C:\Windows\Fonts\georgia.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font(size, bold=True):
    for path in BOLD_FONTS if bold else REGULAR_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def _wrap(draw, text, font, max_width):
    words = text.split()
    lines, line = [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width:
            line = candidate
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines or [""]


def render_cover(title, author, library_name="VIT(Pune) Library"):
    """Return PNG bytes for a cover card."""
    image = Image.new("RGB", (WIDTH, HEIGHT), NAVY_BOTTOM)
    draw = ImageDraw.Draw(image)

    for y in range(HEIGHT):
        ratio = y / (HEIGHT - 1)
        colour = tuple(
            int(start + (end - start) * ratio)
            for start, end in zip(NAVY_TOP, NAVY_BOTTOM)
        )
        draw.line([(0, y), (WIDTH, y)], fill=colour)

    draw.rectangle([26, 26, WIDTH - 27, HEIGHT - 27], outline=BRASS, width=3)
    draw.rectangle([40, 40, WIDTH - 41, HEIGHT - 41], outline=(90, 112, 140), width=1)

    library_font = _font(19, bold=True)
    draw.text(
        (WIDTH / 2, 78),
        library_name.upper(),
        font=library_font,
        fill=BRASS,
        anchor="ma",
    )
    draw.line([(110, 112), (WIDTH - 110, 112)], fill=BRASS, width=2)

    title_font = _font(46, bold=True)
    title_lines = _wrap(draw, title, title_font, WIDTH - 150)
    if len(title_lines) > 4:
        title_font = _font(38, bold=True)
        title_lines = _wrap(draw, title, title_font, WIDTH - 150)

    line_height = int(title_font.size * 1.28)
    total_height = line_height * len(title_lines)
    y = max(200, int(HEIGHT / 2 - total_height / 2) - 20)
    for line in title_lines:
        draw.text((WIDTH / 2, y), line, font=title_font, fill=PAPER, anchor="ma")
        y += line_height

    y += 24
    draw.line([(WIDTH / 2 - 46, y), (WIDTH / 2 + 46, y)], fill=BRASS, width=3)
    y += 30

    author_font = _font(26, bold=False)
    for line in _wrap(draw, author, author_font, WIDTH - 170)[:2]:
        draw.text((WIDTH / 2, y), line, font=author_font, fill=PAPER_MUTED, anchor="ma")
        y += int(author_font.size * 1.35)

    footer_font = _font(15, bold=True)
    draw.text(
        (WIDTH / 2, HEIGHT - 84),
        "LIBRARY COLLECTION",
        font=footer_font,
        fill=(140, 160, 184),
        anchor="ma",
    )

    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def save_generated_cover(book, library_name="VIT(Pune) Library"):
    """Draw and store a cover for a book that has none."""
    data = render_cover(book.title, book.author, library_name)
    stem = Path(str(book.isbn) or f"book-{book.pk}").stem or f"book-{book.pk}"
    book.cover.save(f"{stem}.png", ContentFile(data), save=True)
    return book.cover

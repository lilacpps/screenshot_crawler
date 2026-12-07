import random

import pytest
from PIL import Image, ImageDraw, ImageOps

from screenshot_crawler.maintenance.volume_builder.frontmatter_matching import compare, describe


def synthetic_page(seed):
    rng = random.Random(seed)
    image = Image.new("L", (220, 310), 255)
    draw = ImageDraw.Draw(image)
    for panel in range(3):
        top = 18 + 90 * panel
        draw.rectangle((22, top, 196, top + 70), outline=0, width=2)
        for _ in range(8):
            x, y = rng.randrange(30, 178), rng.randrange(top + 6, top + 53)
            draw.ellipse((x, y, x + 13, y + 16), fill=rng.randrange(0, 200))
    return image


@pytest.mark.parametrize("count", [0, 4, 6, 8, 9, 10])
def test_boundary_with_page_resize_and_white_margins(count):
    images = [synthetic_page(index) for index in range(count + 3)]
    body = [ImageOps.expand(image.resize((264, 372)), 12, 255) for image in images[count:]]
    result = compare(list(map(describe, images)), list(map(describe, body)))
    assert (result.status, result.count, result.material_page, result.sequence) == ("high", count, count + 1, 3)


def test_blank_competing_later_and_terminal_anchors_are_never_high():
    blank = describe(Image.new("L", (220, 310), 255))
    assert blank is None
    a, b, c, d, e = (describe(synthetic_page(index)) for index in range(5))
    competed = compare([a, b, c, a, b, c], [a, b, c])
    assert competed.status == "review"
    later = compare([d, e, b, c], [a, b, c])
    assert (later.status, later.count, later.material_page, later.body_page) == ("review", None, 3, 2)
    tail = compare([d, e, a], [a, b, c])
    assert (tail.status, tail.count) == ("review", 2)
    assert compare([None, d, e], [a, b, c]).count is None

import random
from dataclasses import asdict

import pytest
from PIL import Image, ImageDraw, ImageOps

from screenshot_crawler.maintenance.volume_builder.frontmatter_matching import (
    Signature,
    compare,
    describe,
)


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
@pytest.mark.parametrize('outside_text', [False, True])
def test_boundary_with_page_resize_and_white_margins(count, outside_text):
    images = [synthetic_page(index) for index in range(count + 3)]
    body = [ImageOps.expand(image.resize((264, 372)), 12, 255) for image in images[count:]]
    if outside_text:
        for image in body:
            draw = ImageDraw.Draw(image)
            draw.text((0, 0), 'SITE TITLE / COMIC LOGO 2026', fill=0)
    result = compare(list(map(describe, images)), list(map(describe, body)))
    assert (result.status, result.count, result.material_page, result.sequence) == ("high", count, count + 1, 3)
    assert [match.material_page for match in result.matches] == list(range(count + 1, count + 4))


def test_blank_competing_later_and_terminal_anchors_are_never_high():
    blank = describe(Image.new("L", (220, 310), 255))
    assert blank is None
    a, b, c, d, e = (describe(synthetic_page(index)) for index in range(5))
    competed = compare([a, b, c, a, b, c], [a, b, c])
    assert competed.status == "review"
    later = compare([d, e, b, c], [a, b, c])
    assert (later.status, later.count, later.material_page, later.body_page) == ("review", None, 3, 2)
    tail = compare([d, e, a], [a, b, c])
    assert (tail.status, tail.count) == ("review", None)
    assert compare([None, d, e], [a, b, c]).count is None


def _signature(value, center=None):
    return Signature(value, value, center)


@pytest.mark.parametrize('distance', [25, 48, 72, 73])
def test_relaxed_cap_requires_all_three_global_best_positions(distance):
    values = (0, (1 << 170) - 1, ((1 << 85) - 1) | (((1 << 85) - 1) << 170))
    body = [_signature(value) for value in values]
    material = [_signature((1 << 255) - 1),
                *(_signature(value ^ ((1 << distance) - 1)) for value in values)]
    result = compare(material, body)
    assert [match.distance for match in result.matches] == [distance] * 3
    assert (result.status == 'high') == (distance <= 72)
    assert result.count == (1 if distance <= 72 else None)


@pytest.mark.parametrize('fault', ['later_best_elsewhere', 'close_runner_up', 'short_body', 'blank'])
def test_only_an_unambiguous_three_page_sequence_proposes_a_boundary(fault):
    a, b, c = map(_signature, (0, (1 << 127) - 1, ((1 << 127) - 1) << 128))
    body, material = [a, b, c], [a, b, c]
    if fault == 'later_best_elsewhere':
        material = [a, _signature(b.full ^ ((1 << 24) - 1)), c, b]
    elif fault == 'close_runner_up':
        material.append(_signature(b.full ^ ((1 << 11) - 1)))
    elif fault == 'short_body':
        body = body[:2]
    else:
        body[1] = None
    result = compare(material, body)
    assert result.status != 'high' and result.count is None
    assert '照合NG' in result.reason
    if fault == 'later_best_elsewhere':
        assert [match.material_page for match in result.matches] == [1, 4, 3]


def test_central_hashes_must_also_be_global_unique_and_consecutive():
    values = (0, (1 << 127) - 1, ((1 << 127) - 1) << 128)
    body = [_signature(value, value) for value in values]
    material = [_signature(value ^ ((1 << 80) - 1), value) for value in values]
    result = compare(material, body)
    assert result.status == 'high' and result.count == 0
    assert all(match.method == 'center' for match in result.matches)


@pytest.mark.parametrize('fault', [None, 'old_algorithm', 'missing_matches', 'weak_count', 'partial_sequence'])
def test_saved_suggestions_require_current_algorithm_and_complete_evidence(fault):
    from screenshot_crawler.maintenance.volume_builder.frontmatter_review import (
        _ALGORITHM,
        _saved_suggestion,
    )

    values = (0, (1 << 127) - 1, ((1 << 127) - 1) << 128)
    pages = [_signature(value) for value in values]
    previous = {'suggestion_input': 'same', 'algorithm': dict(_ALGORITHM),
                'suggestion': asdict(compare(pages, pages))}
    if fault == 'old_algorithm':
        previous['algorithm']['version'] = 'phash256-v1'
    elif fault == 'missing_matches':
        del previous['suggestion']['matches']
    elif fault == 'weak_count':
        previous['suggestion']['status'] = 'review'
    elif fault == 'partial_sequence':
        previous['suggestion']['sequence'] = 2
    restored = _saved_suggestion(previous, 'same', 3, 3)
    assert (restored is not None) == (fault is None)
    if restored:
        assert restored.matches[0].body_page == 1 and restored.count == 0

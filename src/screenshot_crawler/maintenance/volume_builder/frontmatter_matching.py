"""Propose a volume frontmatter boundary from ordered single-page signatures."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, pi
from operator import mul
from statistics import median

from PIL import Image, ImageChops, ImageOps, ImageStat

ALGORITHM_VERSION = "phash255-nearest-sequence-v2"
PRIMARY_DISTANCE = 72
CENTRAL_DISTANCE = 72
MIN_CANDIDATE_GAP = 12
_SIZE = 32
_COS = tuple(
    tuple(cos((2 * index + 1) * frequency * pi / (2 * _SIZE)) for index in range(_SIZE))
    for frequency in range(16)
)


@dataclass(frozen=True, slots=True)
class Signature:
    full: int
    trimmed: int
    center: int | None


@dataclass(frozen=True, slots=True)
class PageMatch:
    body_page: int
    material_page: int | None
    distance: int | None
    runner_up: int | None
    method: str
    qualified: bool

    @property
    def within_limit(self) -> bool:
        limit = CENTRAL_DISTANCE if self.method == 'center' else PRIMARY_DISTANCE
        return self.distance is not None and self.distance <= limit


@dataclass(frozen=True, slots=True)
class Suggestion:
    status: str
    count: int | None
    material_page: int | None
    body_page: int | None
    distance: int | None
    runner_up: int | None
    sequence: int
    reason: str
    matches: tuple[PageMatch, ...] = ()


def _hash(gray: Image.Image) -> int:
    pixels = gray.resize((_SIZE, _SIZE), Image.Resampling.LANCZOS).tobytes()
    rows = [pixels[y:y + _SIZE] for y in range(0, len(pixels), _SIZE)]
    horizontal = [tuple(sum(map(mul, row, basis)) for row in rows) for basis in _COS]
    coefficients = [sum(map(mul, values, basis))
                    for values in horizontal for basis in _COS][1:]
    middle = median(coefficients)
    return sum(1 << index for index, value in enumerate(coefficients) if value > middle)


def describe(image: Image.Image) -> Signature | None:
    oriented = ImageOps.exif_transpose(image)
    oriented.thumbnail((512, 512), Image.Resampling.LANCZOS)
    rgba = oriented.convert("RGBA")
    white = Image.new("RGBA", rgba.size, "white")
    white.alpha_composite(rgba)
    gray = white.convert("L")
    width, height = gray.size
    if min(width, height) < 16 or ImageStat.Stat(gray).stddev[0] < 8:
        return None
    histogram = gray.histogram()
    if sum(histogram[:220]) < width * height * 0.015:
        return None
    bbox = ImageChops.invert(gray).point(lambda value: 255 if value > 35 else 0).getbbox()
    trimmed = gray
    if bbox is not None:
        x0, y0, x1, y1 = bbox
        if x1 - x0 >= width * 0.65 and y1 - y0 >= height * 0.65:
            trimmed = gray.crop(bbox)
    center = gray.crop((width // 8, height // 8, width - width // 8, height - height // 8))
    full = _hash(gray)
    return Signature(full, _hash(trimmed) if trimmed is not gray else full,
                     _hash(center) if ImageStat.Stat(center).stddev[0] >= 8 else None)


def _distances(first: Signature | None, second: Signature | None) -> tuple[int, int]:
    if first is None or second is None:
        return 256, 256
    primary = min((first.full ^ second.full).bit_count(), (first.trimmed ^ second.trimmed).bit_count())
    central = (first.center ^ second.center).bit_count() if first.center is not None and second.center is not None else 256
    return primary, central


def _nearest(distances: list[tuple[int, int]], body_page: int) -> PageMatch:
    ranked = sorted((primary, index, 'page') if primary <= center else (center, index, 'center')
                    for index, (primary, center) in enumerate(distances)
                    if min(primary, center) < 256)
    if not ranked:
        return PageMatch(body_page, None, None, None, 'page', False)
    score, index, method = ranked[0]
    runner_up = ranked[1][0] if len(ranked) > 1 else None
    limit = CENTRAL_DISTANCE if method == 'center' else PRIMARY_DISTANCE
    qualified = score <= limit and (runner_up is None or runner_up - score >= MIN_CANDIDATE_GAP)
    return PageMatch(body_page, index + 1, score, runner_up, method, qualified)


def compare(material: list[Signature | None], body: list[Signature | None]) -> Suggestion:
    distances = [[_distances(page, anchor) for page in material] for anchor in body[:3]]
    matches = tuple(_nearest(row, index + 1) for index, row in enumerate(distances))
    first = matches[0] if matches else None
    sequence = 0
    if first is not None and first.material_page is not None:
        for offset, match in enumerate(matches):
            if not match.qualified or match.material_page != first.material_page + offset:
                break
            sequence += 1
    if sequence == 3:
        return Suggestion('high', first.material_page - 1, first.material_page, 1,
                          first.distance, first.runner_up, sequence,
                          '照合OK：本編1〜3枚目の一意な最良候補が素材内で3枚連続しています', matches)
    if len(matches) < 3:
        reason = '照合NG：本編の比較画像が3枚揃っていません'
    elif any(match.material_page is None for match in matches):
        reason = '照合NG：白紙・単調な画像・素材不足により3枚の最良候補を確認できません'
    elif any(not match.qualified for match in matches):
        reason = '照合NG：距離上限超過、または最良候補と次点の差が12未満です'
    else:
        reason = '照合NG：本編1〜3枚目それぞれの最良候補が素材内で連続していません'
    hints = [match for match in matches if match.within_limit]
    anchor = hints[0] if hints else None
    if anchor is not None and anchor.body_page > 1:
        reason += f'。本編{anchor.body_page}枚目の途中一致は参考情報です（先頭未確認）'
    return Suggestion('review' if anchor else 'unknown', None,
                      anchor.material_page if anchor else None, anchor.body_page if anchor else None,
                      anchor.distance if anchor else None, anchor.runner_up if anchor else None,
                      sequence, reason, matches)

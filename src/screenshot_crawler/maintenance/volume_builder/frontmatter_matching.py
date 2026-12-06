"""Propose a volume frontmatter boundary from ordered single-page signatures."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, pi
from operator import mul
from statistics import median

from PIL import Image, ImageChops, ImageOps, ImageStat

ALGORITHM_VERSION = "phash256-v1"
PRIMARY_DISTANCE = 24
CENTRAL_DISTANCE = 22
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
class Suggestion:
    status: str
    count: int | None
    material_page: int | None
    body_page: int | None
    distance: int | None
    runner_up: int | None
    sequence: int
    reason: str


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


def _ranked(distances: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    return sorted((0, primary, index) if primary <= PRIMARY_DISTANCE else (1, center, index)
                  for index, (primary, center) in enumerate(distances)
                  if primary <= PRIMARY_DISTANCE or center <= CENTRAL_DISTANCE)


def compare(material: list[Signature | None], body: list[Signature | None]) -> Suggestion:
    distances = [[_distances(page, anchor) for page in material] for anchor in body[:3]]
    ranked = _ranked(distances[0]) if distances else []
    if not ranked:
        for offset, row in enumerate(distances[1:], 2):
            later = _ranked(row)
            if later:
                _, score, index = later[0]
                return Suggestion("review", None, index + 1, offset, score, None, 1,
                                  "本編途中だけが一致しました。境界を確認してください")
        return Suggestion("unknown", None, None, None, None, None, 0,
                          "先頭に一致する画像がありません。素材不足・版違い・白紙を確認してください")

    tier, score, index = ranked[0]
    runner_up = min((primary if tier == 0 else center for other, (primary, center)
                     in enumerate(distances[0]) if other != index), default=256)
    sequence = 1
    for offset in range(1, min(len(distances), len(material) - index)):
        if distances[offset][index + offset][0] > PRIMARY_DISTANCE:
            break
        sequence += 1
    if len(ranked) > 1 or runner_up - score < MIN_CANDIDATE_GAP:
        reason = "先頭ページの候補が競合しています"
    elif tier == 1:
        reason = "中央領域だけが一致しました"
    elif sequence < 2 or sequence < len(distances):
        reason = "後続との一致を確認できません。素材不足またはページ差が考えられます"
    else:
        return Suggestion("high", index, index + 1, 1, score, runner_up, sequence,
                          "本編先頭から連続して一致しました")
    return Suggestion("review", index, index + 1, 1, score, runner_up, sequence, reason)

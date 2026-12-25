"""Public volume-reference records shared by site readers and finalization."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime


def work_title_key(value: str) -> str:
    """Compare public work titles while preserving brackets and edition labels."""
    return " ".join(unicodedata.normalize("NFKC", value).translate(
        str.maketrans("〖〗", "【】"),
    ).split())


def authors_match(left: str, right: str) -> bool:
    """Compare ordered public credits, allowing slash/space separator differences."""
    def key(value: str) -> str | None:
        parts = unicodedata.normalize("NFKC", value).split("/")
        if any(not part.strip() for part in parts):
            return None
        return " ".join(" ".join(part.split()) for part in parts)

    expected = key(left)
    return expected is not None and expected == key(right)


@dataclass(frozen=True, slots=True)
class ReferenceEpisode:
    external_id: str
    title: str
    position: int
    first: bool
    last: bool
    cover: str | None = None


@dataclass(frozen=True, slots=True)
class ReferenceBook:
    external_id: str
    label: str
    number: int | None
    cover: str | None


@dataclass(frozen=True, slots=True)
class ReferenceRange:
    volume: int | None
    start: ReferenceEpisode
    end: ReferenceEpisode
    label: str | None = None


@dataclass(frozen=True, slots=True)
class NativeVolumeReference:
    site: str
    product: str
    url: str
    title: str
    author: str | None
    observed_at: str
    episodes: tuple[ReferenceEpisode, ...]
    books: tuple[ReferenceBook, ...]
    ranges: tuple[ReferenceRange, ...]
    issues: tuple[str, ...]
    evidence_digest: str

    def to_dict(self) -> dict:
        return asdict(self)

    def fingerprint(self) -> str:
        data = self.to_dict()
        del data["observed_at"], data["evidence_digest"]
        return hashlib.sha256(
            json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    @classmethod
    def from_dict(cls, data: dict) -> NativeVolumeReference:
        reference = cls(
            site=data["site"], product=data["product"], url=data["url"],
            title=data["title"], author=data["author"], observed_at=data["observed_at"],
            episodes=tuple(ReferenceEpisode(**row) for row in data["episodes"]),
            books=tuple(ReferenceBook(**row) for row in data["books"]),
            ranges=tuple(ReferenceRange(
                row["volume"], ReferenceEpisode(**row["start"]),
                ReferenceEpisode(**row["end"]), row.get("label"),
            ) for row in data["ranges"]),
            issues=tuple(data["issues"]), evidence_digest=data["evidence_digest"],
        )
        if reference.fingerprint() != reference.evidence_digest:
            raise ValueError("reference evidence changed")
        return reference


def native_reference(
    site: str, product: str, url: str, title: str, author: str | None,
    groups: list[tuple[ReferenceBook | None, list[tuple[str, str]]]],
) -> NativeVolumeReference:
    """Convert proven oldest-first groups. A final unnumbered group is outside the books."""
    episodes = []
    books = []
    ranges = []
    seen: set[str] = set()
    book_ids: set[str] = set()
    for index, (book, rows) in enumerate(groups):
        if not rows or (book is None and index != len(groups) - 1):
            raise ValueError("公開一覧の未確定区間が巻の途中にあります")
        begin = len(episodes)
        for offset, (external_id, label) in enumerate(rows):
            if not external_id or external_id in seen or not label:
                raise ValueError("公開一覧の話IDまたは話名を確認できません")
            seen.add(external_id)
            episodes.append(ReferenceEpisode(
                external_id, label, len(episodes) + 1, book is not None and offset == 0,
                book is not None and offset == len(rows) - 1,
            ))
        if book is not None:
            if book.number != len(books) + 1 or book.external_id in book_ids:
                raise ValueError("公開一覧の巻番号・巻IDが連続する一意な一覧になっていません")
            book_ids.add(book.external_id)
            books.append(book)
            ranges.append(ReferenceRange(book.number, episodes[begin], episodes[-1]))
        else:
            ranges.append(ReferenceRange(None, episodes[begin], episodes[-1], "巻との対応未確認"))
    if not books:
        raise ValueError("公開一覧に確定できる巻区間がありません")
    result = NativeVolumeReference(
        site, product, url, title, author, datetime.now(UTC).isoformat(),
        tuple(episodes), tuple(books), tuple(ranges), (), "",
    )
    return replace(result, evidence_digest=result.fingerprint())

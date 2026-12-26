"""Verify crawler ZIP layout and preserve each image byte stream during merging."""

from __future__ import annotations

import hashlib
import re
import stat
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from .inventory import IMAGE_SUFFIXES, FinalizationError, InputArchive, checked_path, file_state
from .planner import PlannedVolume

if TYPE_CHECKING:
    from .frontmatter_review import ReviewVolume

_CHUNK = 1024 * 1024
_MAX_PAGE_BYTES = 128 * _CHUNK
_MAX_ARCHIVE_PAGES = 25_000
_MAX_ARCHIVE_BYTES = 32 * 1024 * _CHUNK
_PAGE = re.compile(r"page-([0-9]{4,})\.[a-zA-Z]+\Z")


def stream_hash(source: BinaryIO, check: Callable[[], None], destination=None) -> str:
    sha256 = hashlib.sha256()
    while chunk := source.read(_CHUNK):
        check()
        sha256.update(chunk)
        if destination is not None:
            destination.write(chunk)
    return sha256.hexdigest()


def archive_hash(path: Path, check: Callable[[], None]) -> str:
    path = checked_path(path)
    before = file_state(path)
    with path.open("rb") as stream:
        result = stream_hash(stream, check)
    if file_state(path) != before:
        raise FinalizationError(f"ハッシュ検証中にファイルが変わりました: {path}")
    return result


def page_members(archive: ZipFile, filename: Path, count: int) -> list[ZipInfo]:
    members = archive.infolist()
    if not members or len(members) != count or len(members) > _MAX_ARCHIVE_PAGES:
        raise FinalizationError(f"ZIPのページ件数を確認できません: {filename}")
    size = 0
    for expected, member in enumerate(members, 1):
        name = member.filename
        match = _PAGE.fullmatch(name)
        if (
            not match or name != member.orig_filename or int(match[1]) != expected
            or Path(name).suffix.lower() not in IMAGE_SUFFIXES
            or member.flag_bits & 1
            or member.compress_type not in {ZIP_DEFLATED, ZIP_STORED}
            or stat.S_IFMT(member.external_attr >> 16) not in {0, stat.S_IFREG}
            or not 0 < member.file_size <= _MAX_PAGE_BYTES
        ):
            raise FinalizationError(f"安全な通しページ順を確認できないZIPメンバー: {name}")
        size += member.file_size
    if size > _MAX_ARCHIVE_BYTES:
        raise FinalizationError(f"ZIPの展開後サイズが上限を超えています: {filename}")
    return members


def inspect_volume(volume: PlannedVolume, *, prefix_count: int = 0, prefix_bytes: int = 0) -> int:
    total = prefix_bytes
    for row in volume.rows:
        assert row.path is not None and row.page_count is not None
        try:
            with ZipFile(row.path) as archive:
                total += sum(info.file_size for info in page_members(archive, row.path, row.page_count))
        except BadZipFile as exc:
            raise FinalizationError(f"不正なZIP: {row.path}") from exc
    if total > _MAX_ARCHIVE_BYTES or volume.page_count + prefix_count > _MAX_ARCHIVE_PAGES:
        raise FinalizationError(f"{volume.display_label}のページ件数またはサイズが上限を超えています")
    return total


def _page_evidence(
    row: InputArchive, check: Callable[[], None], output: ZipFile | None, start: int,
) -> list[dict]:
    assert row.path is not None and row.page_count is not None
    records: list[dict] = []
    try:
        with ZipFile(row.path) as archive:
            pages = page_members(archive, row.path, row.page_count)
            for index, page in enumerate(pages, start):
                check()
                with archive.open(page) as stream:
                    if output is None:
                        name = page.filename
                        sha256 = stream_hash(stream, check)
                    else:
                        name = f"page-{index:04d}{Path(page.filename).suffix}"
                        with output.open(name, "w") as destination:
                            sha256 = stream_hash(stream, check, destination)
                records.append({
                    "member": name, "sha256": sha256, "crc32": page.CRC,
                    "source_id": row.source.id, "input_member": page.filename,
                })
    except BadZipFile as exc:
        raise FinalizationError(f"ZIPのCRCまたは構造が不正です: {row.path}") from exc
    return records


def write_verified_volume(
    volume: PlannedVolume, destination: Path, check: Callable[[], None],
    *, frontmatter: ReviewVolume | None = None,
) -> dict:
    if volume.mode == "copy":
        if frontmatter is not None:
            raise FinalizationError("既存巻ZIPには巻頭素材を追加できません")
        row = volume.rows[0]
        assert row.path is not None and row.artifact is not None
        pages = _page_evidence(row, check, None, 1)
        with row.path.open("rb") as source, destination.open("xb") as result:
            copied_hash = stream_hash(source, check, result)
        if copied_hash != row.artifact.sha256.lower():
            raise FinalizationError(f"既存巻のZIPがCatalogと一致しません: {row.path}")
    else:
        pages = []
        with ZipFile(destination, "x", compression=ZIP_DEFLATED, compresslevel=1) as output:
            if frontmatter is not None and frontmatter.confirmed:
                pages.extend(_prepend_material(output, frontmatter, check))
            for row in volume.rows:
                pages.extend(_page_evidence(row, check, output, len(pages) + 1))
        copied_hash = None

    try:
        with ZipFile(destination) as archive:
            members = page_members(archive, destination, len(pages))
            for member, expected in zip(members, pages, strict=True):
                with archive.open(member) as stream:
                    actual = stream_hash(stream, check)
                if (member.filename != expected["member"] or actual != expected["sha256"]
                        or member.CRC != expected["crc32"]):
                    raise FinalizationError(f"生成した巻のページ検証に失敗: {member.filename}")
    except BadZipFile as exc:
        raise FinalizationError(f"生成した巻のZIP検証に失敗: {destination}") from exc
    sha256 = archive_hash(destination, check)
    if copied_hash is not None and copied_hash != sha256:
        raise FinalizationError(f"コピー後の巻ZIPが元ファイルと一致しません: {destination}")
    return {
        "volume": volume.number, "mode": volume.mode, "file": destination.name,
        "sha256": sha256, "page_count": len(pages), "pages": pages,
        **({"label": volume.label} if volume.number is None else {}),
    }


def _prepend_material(output: ZipFile, approved: ReviewVolume, check):
    count = approved.confirmed
    if approved.material is None or count is None or not 0 < count <= len(approved.pages):
        raise FinalizationError("巻頭素材と確定枚数を確認できません")
    records = []
    for index, (path, proof) in enumerate(zip(approved.pages[:count], approved.material["pages"][:count],
                                              strict=True), 1):
        check()
        path = checked_path(path)
        state = file_state(path)
        if state[0] != proof["size"]:
            raise FinalizationError("巻頭素材のサイズが確定時と異なります")
        name = f"page-{index:04d}{path.suffix}"
        with path.open("rb") as source, output.open(name, "w") as destination:
            sha256 = stream_hash(source, check, destination)
        if sha256 != proof["sha256"] or file_state(path) != state:
            raise FinalizationError("巻頭素材が確定時と異なります")
        records.append({"member": name, "sha256": sha256, "crc32": output.getinfo(name).CRC,
                        "frontmatter_index": index})
    return records

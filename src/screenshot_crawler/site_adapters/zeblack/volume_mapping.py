"""Join the public chapter and volume lists on their native volume IDs."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.volume_reference import ReferenceBook, native_reference

from .adapter import ZEBLACK_VIEWER_HOST
from .discovery import ZEBLACK_API_HOST, ZEBLACK_CHAPTER_LIST_PATH
from .discovery_protobuf import (
    MAX_PROTOBUF_BODY_BYTES,
    ZeblackProtobufError,
    _decode_utf8,
    _decode_varint,
    _fields_by_number,
    _single_field,
    parse_zeblack_protobuf_wire,
)

ORIGIN = f"https://{ZEBLACK_VIEWER_HOST}"
_VOLUME_API = "/api/browser/title_volume_list"
_SEARCH_API = "/api/v3/title_search"
_SEARCH_FORM_API = "/api/v3/title_search_form"


def parse_title_url(value: str) -> str | None:
    url = urlsplit(value)
    match = re.fullmatch(r"/title/([1-9][0-9]{0,11})(?:/chapter/list|/volume_list)?", url.path)
    if url.scheme == "https" and url.netloc == ZEBLACK_VIEWER_HOST and not url.query and not url.fragment and match:
        return match[1]
    return None


def chapter_list_url(product: str) -> str:
    return f"{ORIGIN}/title/{product}/chapter/list"


def _integer(fields, number):
    return _decode_varint(_single_field(fields, number, required=True), number)


def _string(fields, number, *, required=True):
    field = _single_field(fields, number, required=required)
    value = _decode_utf8(field) if field else None
    if required and value is None:
        raise ValueError("ゼブラックの公開一覧に必要な文字列がありません")
    return value


def _records(fields, number):
    for field in _fields_by_number(fields, number):
        if not field.nested:
            raise ValueError("ゼブラックの公開一覧データが不正です")
        yield field.nested


def _wire(data):
    fields = parse_zeblack_protobuf_wire(data)
    if _fields_by_number(fields, 1000):
        raise ObservationUnavailable("ゼブラックが公開一覧を返しませんでした")
    return fields


def _normal(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def read_volume_reference(chapters: bytes, volumes: bytes, product: str):
    chapter_fields = _wire(chapters)
    volume_fields = tuple(_records(_wire(volumes), 100))
    if str(_integer(chapter_fields, 1)) != product or len(volume_fields) != 1:
        raise ValueError("ゼブラックの公開一覧の作品IDが一致しません")
    panel = volume_fields[0]
    title = _string(panel, 1)
    books = {}
    authors = set()
    for row in _records(panel, 2):
        book_id = _integer(row, 3)
        label = _string(row, 5)
        number = re.fullmatch(re.escape(_normal(title)) + r"\s+([1-9][0-9]{0,2})", _normal(label))
        if (str(_integer(row, 2)) != product or _normal(_string(row, 4)) != _normal(title)
                or not number or not book_id or book_id in books):
            raise ValueError("ゼブラックの巻一覧の作品ID・巻番号を確認できません")
        books[book_id] = ReferenceBook(str(book_id), label, int(number[1]), None)
        author = _string(row, 15, required=False)
        if author and (author := author.removeprefix("著者 ").strip()):
            authors.add(author)
    groups = []
    known_groups = set()
    all_group_ids = set()
    tail = []
    for batch in _records(chapter_fields, 4):
        book_id = _integer(batch, 2)
        if not book_id or book_id in all_group_ids:
            raise ValueError("ゼブラックの話一覧で巻IDが欠落・重複しています")
        all_group_ids.add(book_id)
        rows = []
        for row in _records(batch, 3):
            key = _integer(row, 1)
            if str(_integer(row, 2)) != product or not key:
                raise ValueError("ゼブラックの話レコードの作品IDを確認できません")
            rows.append((str(key), _string(row, 3)))
        if not rows:
            raise ValueError("ゼブラックの話一覧に空の区間があります")
        if book_id in books and not tail:
            groups.append((books[book_id], rows))
            known_groups.add(book_id)
        elif known_groups == books.keys():
            tail.extend(rows)
        else:
            raise ValueError("ゼブラックの話一覧に巻一覧と一致しない巻IDがあります")
    if known_groups != books.keys() or len(authors) > 1:
        raise ValueError("ゼブラックの公開話・巻一覧の巻数または著者が一致しません")
    if tail:
        groups.append((None, tail))
    return native_reference("zeblack", product, chapter_list_url(product), title, next(iter(authors), None), groups)


def read_search(data: bytes):
    fields = _wire(data)
    if _string(fields, 3) != "検索結果" or _fields_by_number(fields, 4):
        raise ObservationUnavailable("ゼブラックの検索結果を確認できません")
    # SearchResultViewV3: 1=mangas, 2=novels, 3=pageName, 4=error,
    # 5=searchOrder, 6=noticeBadge. Field 2 is not a pagination flag.
    # Keep novels outside manga reference candidates, but validate their shape.
    for row in _records(fields, 2):
        if not re.fullmatch(r"garaku://title_detail\?titleId=([1-9][0-9]{0,11})", _string(row, 2)):
            raise ObservationUnavailable("ゼブラックの小説検索結果の作品IDを確認できません")
        _string(row, 3)
    for number in (5, 6):
        if _fields_by_number(fields, number):
            _integer(fields, number)
    found = {}
    for row in _records(fields, 1):
        match = re.fullmatch(r"garaku://title_detail\?titleId=([1-9][0-9]{0,11})", _string(row, 2))
        if not match or match[1] in found:
            raise ObservationUnavailable("ゼブラックの検索候補の作品IDを確認できません")
        author = _string(row, 4, required=False)
        found[match[1]] = (_string(row, 3), author.removeprefix("著者 ").strip() if author else None)
    return found, all(field.field_number in {1, 2, 3, 5, 6} for field in fields)


async def _read_public_api(page, url: str, path: str, *, key: str, value: str):
    def matches(request):
        parts = urlsplit(request.url)
        return (
            request.method == "GET" and parts.scheme == "https" and parts.netloc == ZEBLACK_API_HOST
            and parts.path == path and parse_qs(parts.query).get(key) == [value]
        )

    async def admit(route):
        request = route.request
        parts = urlsplit(request.url)
        if request.method == "GET" and request.redirected_from is None and (
            request.is_navigation_request() and request.frame == page.main_frame and request.url == url
            or parts.scheme == "https" and parts.netloc == ZEBLACK_VIEWER_HOST
            and request.resource_type in {"script", "stylesheet"}
            or matches(request)
            or path == _SEARCH_API and parts.scheme == "https" and parts.netloc == ZEBLACK_API_HOST
            and parts.path == _SEARCH_FORM_API
        ):
            await route.continue_()
        else:
            await route.abort()

    await page.route("**/*", admit)
    try:
        async with page.expect_response(lambda response: matches(response.request), timeout=15_000) as info:
            document = await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
        response = await info.value
    except PlaywrightTimeoutError as exc:
        raise ObservationUnavailable("ゼブラックの公開一覧を確認できません") from exc
    if (document is None or not document.ok or document.from_service_worker or page.url != url
            or not response.ok or response.from_service_worker
            or response.headers.get("content-type", "").split(";")[0] != "application/protobuf"):
        raise ObservationUnavailable("ゼブラックの公開一覧を確認できません")
    length = response.headers.get("content-length", "")
    if length.isascii() and length.isdecimal() and int(length) > MAX_PROTOBUF_BODY_BYTES:
        raise ObservationUnavailable("ゼブラックの公開一覧が上限を超えています")
    return await response.body()


async def observe_volume_reference(observe, product: str):
    chapters = await observe(lambda page: _read_public_api(
        page, chapter_list_url(product), ZEBLACK_CHAPTER_LIST_PATH, key="title_id", value=product,
    ))
    volumes = await observe(lambda page: _read_public_api(
        page, f"{ORIGIN}/title/{product}/volume_list", _VOLUME_API, key="title_id", value=product,
    ))
    try:
        return read_volume_reference(chapters, volumes, product)
    except ZeblackProtobufError as exc:
        raise ObservationUnavailable("ゼブラックの公開巻一覧の形式を確認できません") from exc


async def search_works(observe, title: str):
    url = f"{ORIGIN}/search?{urlencode({'keyword': title})}"
    data = await observe(lambda page: _read_public_api(
        page, url, _SEARCH_API, key="keyword", value=title,
    ))
    try:
        return read_search(data)
    except ZeblackProtobufError as exc:
        raise ObservationUnavailable("ゼブラックの検索結果が上限内の形式で取得できません") from exc

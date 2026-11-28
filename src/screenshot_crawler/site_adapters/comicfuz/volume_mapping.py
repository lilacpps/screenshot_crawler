"""Read COMIC FUZ's explicit book-issue breaks from its public Work page."""

from __future__ import annotations

import json
import re
import unicodedata

from screenshot_crawler.discovery.service import DiscoveryIncompleteError
from screenshot_crawler.site_adapters.volume_document import public_volume_document
from screenshot_crawler.volume_reference import ReferenceBook, native_reference

from .discovery import _flatten_chapters, parse_comicfuz_work_url


def _normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def read_issue_groups(data: dict, work_id: str, url: str):
    props = data["props"]["pageProps"]
    work = props["manga"]
    if (str(data["query"]["mangaId"]) != work_id or str(work["mangaId"]) != work_id
            or not isinstance(work.get("mangaName"), str) or not work["mangaName"].strip()):
        raise ValueError("COMIC FUZの作品IDまたはタイトルが一致しません")
    title = " ".join(work["mangaName"].split())
    authors = []
    for item in props.get("authorships", []):
        author = item.get("author", {})
        if isinstance(author, dict) and isinstance(author.get("authorName"), str):
            authors.append(author["authorName"].strip())
    flat = _flatten_chapters(props)
    offset = 0
    groups = []
    for group in props["chapters"]:
        rows = flat[offset:offset + len(group["chapters"])]
        offset += len(rows)
        header = group.get("bookIssueHeader")
        book = None
        if not isinstance(header, dict):
            raise TypeError("COMIC FUZの章区間に巻ヘッダーがありません")
        label = header.get("text")
        book_id = header.get("bookIssueId")
        if isinstance(label, str) and book_id is None and label == "最新エピソードはこちら！":
            pass
        elif isinstance(label, str) and type(book_id) in {int, str} and str(book_id).isascii() and str(book_id).isdigit():
            number = re.fullmatch(
                re.escape(_normalized(title)) + r"\s+(?:第\s*)?([1-9][0-9]{0,2})\s*巻", _normalized(label),
            )
            if number is None:
                raise ValueError("COMIC FUZの巻タイトルまたは巻番号を確認できません")
            book = ReferenceBook(str(book_id), label, int(number[1]), None)
        else:
            raise ValueError("COMIC FUZの巻ヘッダーが未対応の形式です")
        groups.append((book, [(f"{work_id}:{key}", label) for key, label in reversed(rows)]))
    return native_reference("comicfuz", work_id, url, title, " ".join(filter(None, authors)) or None,
                            list(reversed(groups)))


async def observe_volume_reference(page, value: str):
    parts = parse_comicfuz_work_url(value)
    if parts is None:
        raise ValueError("COMIC FUZの作品URLを指定してください")
    url = f"https://comic-fuz.com/manga/{parts.work_id}"
    async with public_volume_document(page, url):
        script = page.locator("script#__NEXT_DATA__")
        if await script.count() != 1:
            raise ValueError("COMIC FUZの公開一覧データを確認できません")
        raw = await script.text_content(timeout=4000)
        if not raw or len(raw) > 4_000_000:
            raise ValueError("COMIC FUZの公開一覧データのサイズが不正です")
        try:
            return read_issue_groups(json.loads(raw), parts.work_id, url)
        except (KeyError, TypeError, AttributeError, DiscoveryIncompleteError) as exc:
            raise ValueError("COMIC FUZの公開巻一覧の形式を確認できません") from exc

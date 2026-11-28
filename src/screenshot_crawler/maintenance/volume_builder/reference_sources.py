"""Canonical public listing URLs for finalization references."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from screenshot_crawler.site_adapters import hakusensha_volume
from screenshot_crawler.site_adapters.comicfuz.discovery import parse_comicfuz_work_url
from screenshot_crawler.site_adapters.piccoma.volume_mapping import product_id
from screenshot_crawler.site_adapters.zeblack import volume_mapping as zeblack

SITE_LABELS = {
    "piccoma": "ピッコマ",
    "zeblack": "ゼブラック",
    "younganimal": "ヤングアニマルWeb",
    "comicfuz": "COMIC FUZ",
    "hanayume": "花とゆめ＋",
}


def reference_location(value: str) -> tuple[str, str, str] | None:
    """Return the site, native work ID and canonical public listing URL."""
    try:
        if product := product_id(value):
            return "piccoma", product, f"https://piccoma.com/web/product/{product}/episodes"
        if product := zeblack.parse_title_url(value):
            return "zeblack", product, zeblack.chapter_list_url(product)
        if parts := parse_comicfuz_work_url(value):
            product = parts.work_id
            return "comicfuz", product, f"https://comic-fuz.com/manga/{product}"
        for site in hakusensha_volume.SITES:
            if product := hakusensha_volume.parse_series_url(site, value):
                return site, product, hakusensha_volume.series_url(site, product)
    except ValueError:
        return None
    return None


def acquisition_listing(site: str, url: str, external_id: str) -> tuple[str, str] | None:
    location = reference_location(url)
    if location is None and site == "hanayume":
        try:
            parts = urlsplit(url)
        except ValueError:
            return None
        product, _, episode_id = external_id.partition(":")
        if (parts.scheme == "https" and parts.netloc == "hanayume.com"
                and not parts.query and not parts.fragment
                and re.fullmatch(r"/episodes/[a-f0-9]{13}", parts.path)
                and re.fullmatch(r"[a-f0-9]{13}", product)
                and re.fullmatch(r"[a-f0-9]{13}", episode_id)):
            return site, hakusensha_volume.series_url(site, product)
    if location is not None and site == location[0]:
        if site != "zeblack" and not external_id.startswith(f"{location[1]}:"):
            return None
        return site, location[2]
    return None

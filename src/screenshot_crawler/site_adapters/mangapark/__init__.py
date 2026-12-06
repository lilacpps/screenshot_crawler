"""Manga Park site adapter components."""

from screenshot_crawler.site_adapters.mangapark.adapter import MangaParkAdapter
from screenshot_crawler.site_adapters.mangapark.discovery import (
    MangaParkDiscoveryAdapter,
)

__all__ = ["MangaParkAdapter", "MangaParkDiscoveryAdapter"]

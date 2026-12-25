from dataclasses import replace

import pytest

from screenshot_crawler.catalog.models import Work
from screenshot_crawler.maintenance.volume_builder.piccoma_reference import find_reference
from screenshot_crawler.registration.observation import ObservationUnavailable
from screenshot_crawler.site_adapters.piccoma.volume_mapping import make_reference
from screenshot_crawler.site_adapters.piccoma.work_search import (
    SearchPage,
    WorkCandidate,
    _confirmed_search_page,
    exact_candidate,
)
from screenshot_crawler.volume_reference import ReferenceBook, ReferenceEpisode

WORK = Work(1, "work", "試験作品", "著者", None, "", "")
REFERENCE = make_reference(
    "7",
    (WORK.title, WORK.author, (ReferenceEpisode("7:11", "第1話", 1, True, True, "episode-cover"),)),
    (WORK.title, (ReferenceBook("7:21", "第1巻", 1, "book-cover"),)),
)
EXACT = WorkCandidate("7", WORK.title)
EDITION = WorkCandidate("8", WORK.title + " 完全版")


class Session:
    def __init__(self, results, reference=REFERENCE):
        self.results = results
        self.data = reference
        self.calls = []

    async def search(self, title):
        self.calls.append(("search", title))
        if isinstance(self.results, Exception):
            raise self.results
        return self.results

    async def reference(self, product):
        self.calls.append(("reference", product))
        return self.data


@pytest.mark.parametrize(("entry", "expected_calls"), [
    ("saved", [("reference", "7")]),
    ("registered", [("reference", "7")]),
    ("search", [("search", WORK.title), ("reference", "7")]),
])
async def test_selection_prefers_verified_saved_or_registered_url_then_exact_search(
    entry, expected_calls,
):
    session = Session(SearchPage((EDITION, EXACT), True))
    result = await find_reference(
        session, WORK,
        ("https://piccoma.com/web/viewer/7/333",) if entry == "registered" else (),
        REFERENCE.to_dict() if entry == "saved" else None,
    )
    assert result.reference == REFERENCE and session.calls == expected_calls


@pytest.mark.parametrize("fault", ["duplicated", "author", "unknown_author", "edition", "partial"])
async def test_uncertain_work_stays_a_candidate(fault):
    reference = REFERENCE
    candidates = (EXACT,)
    if fault == "duplicated":
        candidates = (EXACT, replace(EXACT, product="10"))
    if fault == "author":
        reference = replace(reference, author="別の著者")
    if fault == "unknown_author":
        reference = replace(reference, author=None)
    if fault == "edition":
        candidates = (EDITION,)
    result = await find_reference(
        Session(SearchPage(candidates, fault != "partial"), reference), WORK, (), None,
    )
    assert result.reference is None and result.candidates


async def test_no_results_and_transport_failure_remain_distinct():
    empty = await find_reference(Session(SearchPage((), True)), WORK, (), None)
    assert empty.reference is None and not empty.candidates
    with pytest.raises(ObservationUnavailable):
        await find_reference(Session(ObservationUnavailable("offline")), WORK, (), None)
    assert exact_candidate((EXACT, EDITION), WORK.title) == EXACT


async def test_bracket_variant_search_retries_public_title_and_keeps_duplicate_candidates():
    work = replace(WORK, title="〖試験作品〗")
    reference = replace(REFERENCE, title="【試験作品】")
    candidate = replace(EXACT, title=reference.title)

    class BracketSession(Session):
        async def search(self, title):
            self.calls.append(("search", title))
            return SearchPage((candidate,) if title == reference.title else (), True)

    session = BracketSession(None, reference)
    result = await find_reference(session, work, (), None)
    assert result.reference == reference
    assert session.calls == [("search", work.title), ("search", reference.title), ("reference", "7")]
    assert exact_candidate((candidate, replace(candidate, product="8", title=work.title)), work.title) is None


def test_search_api_pagination_prevents_exact_auto_selection_without_a_more_button():
    visible = SearchPage((EXACT,), True)
    data = {"products": [{}], "total_count": 1, "total_page": 1, "no_search_result": False}
    assert _confirmed_search_page(visible, {"status": 0, "data": data}).complete
    assert not _confirmed_search_page(
        visible, {"status": 0, "data": {**data, "total_page": 2, "total_count": 31}},
    ).complete
    with pytest.raises(ObservationUnavailable):
        _confirmed_search_page(SearchPage((), True), {"status": 0, "data": data})

# チャンピオンクロス Free-only Site Adapter — Progress

Initialized: 2026-12-02  
Status: **PLANNED / NOT YET IMPLEMENTED**  
Site key: `championcross`  
Planned implementation branch: `feat/championcross-free`  
Authority: [README.md](README.md), subordinate to `AGENTS.md` and repository design documents.

## Confirmed scope

- User-approved plan: independent Championcross adapter, referencing current Hanayume, Younganimal and HERO'S WEB.
- Sample: https://championcross.jp/series/e1aa05ff39ede
- Full / Incremental Discovery, all public listing entries and evidence-based access classification, Catalog, free/direct Batch, existing GUI registration and preview.
- No ticket, wait, purchase, active rental, grant-only, or resource operations; no schema change or speculative shared refactor.
- Save/capture only content with permission; no protection or access-control circumvention. Use synthetic/authorized fixtures for E2E. Live evidence and permission remain unverified.

## Checkpoints

| Phase | Status | Evidence / remaining work |
| --- | --- | --- |
| 01 Site Probe | NOT STARTED | Latest DOM, identity, listing completeness, access labels, viewer, permission |
| 02 Discovery | NOT STARTED | Full/incremental, classification, incomplete-list safety |
| 03 Viewer / Capture | NOT STARTED | Supported layout, page integrity, authorized fixtures, END |
| 04 Free-only Batch | NOT STARTED | Policy, registries, pipeline, isolation, failure/retry |
| 05 URL registration / GUI | NOT STARTED | URL list, preview, exclusion, save |
| 06 E2E / review | NOT STARTED | Independent verification, regressions, notes |

## Baseline / handoff

- Runbook and initial progress were created on main as planning documents only.
- Implementation baseline commit and branch must be recorded at actual start.
- Current code reference: HERO'S WEB now supports finite active rental in its policy; this is deliberately excluded from Championcross's first release.
- No production code, configuration, Catalog, Watchlist, tests, or actual viewer state changed by planning.
- No new site note yet: create the numbered site note with actual implementation, as required by AGENTS.md.

For each phase append or update: date, revision, role, observed/inferred/unknown facts, changed paths, exact commands and counts, reviewer findings, evidence location (sanitized), PASS/FAIL/NOT VERIFIED, blocker and next action. Do not record secrets, copyrighted page bodies, signed URLs or private session data.

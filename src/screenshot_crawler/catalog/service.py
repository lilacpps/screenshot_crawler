"""Catalog v7 SQLite service."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Collection, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from screenshot_crawler.catalog import schema
from screenshot_crawler.catalog.job_lock import CatalogJobLock
from screenshot_crawler.catalog.models import (
    AcquisitionScopeSnapshot,
    AcquisitionScopeSync,
    Artifact,
    ArtifactInput,
    CatalogRecord,
    CrawlRun,
    DiscoveryInventoryEvidence,
    DiscoveryInventoryPosition,
    DiscoveryKeySource,
    Item,
    ItemInput,
    QuotaResourceState,
    Source,
    SourceInput,
    SourceTarget,
    SourceTargetInput,
    Work,
    WorkInput,
)

JST = timezone(timedelta(hours=9), name="JST")
_UNSET = object()
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class CatalogError(RuntimeError):
    """Base error for Catalog operations."""


class CatalogValidationError(CatalogError, ValueError):
    """Raised when Catalog input is invalid."""


class CatalogNotFoundError(CatalogError):
    """Raised when a requested Catalog row does not exist."""


class UnsupportedSchemaVersionError(CatalogError):
    """Raised when a database uses a schema version this code cannot handle."""


def now_jst() -> datetime:
    return datetime.now(JST)


def format_timestamp(value: datetime | str | None) -> str | None:
    """Normalize an aware datetime or ISO timestamp to JST."""

    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise CatalogValidationError(f"Invalid ISO timestamp: {value!r}") from exc
    else:
        raise CatalogValidationError("Timestamp must be an aware datetime, ISO string, or null")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CatalogValidationError("Naive datetimes are not allowed in the Catalog")
    return parsed.astimezone(JST).isoformat()


def _catalog_row_fingerprint(connection: sqlite3.Connection, tables: tuple[str, ...]) -> str:
    payload = {
        table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()]
        for table in tables
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def _catalog_non_target_fingerprint(
    connection: sqlite3.Connection,
    tables: tuple[str, ...],
    work_id: int,
) -> str:
    rows = {
        table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()]
        for table in tables
    }
    item_ids = {int(row["id"]) for row in rows["items"] if int(row["work_id"]) == work_id}
    source_ids = {int(row["id"]) for row in rows["sources"] if int(row["item_id"]) in item_ids}
    target_ids = {int(row["id"]) for row in rows["source_targets"] if int(row["source_id"]) in source_ids}
    run_ids = {
        int(row["id"])
        for row in rows["crawl_runs"]
        if int(row["item_id"]) in item_ids
        or int(row["source_id"]) in source_ids
        or int(row["target_id"]) in target_ids
    }
    artifact_ids = {
        int(row["id"])
        for row in rows["artifacts"]
        if int(row["item_id"]) in item_ids
        or (row["crawl_run_id"] is not None and int(row["crawl_run_id"]) in run_ids)
    }
    discovery_keys = {
        str(row["discovery_key"])
        for row in rows["discovery_inventory_evidence"]
        if int(row["work_id"]) == work_id
    }
    ids_by_table = {
        "items": item_ids, "sources": source_ids, "source_targets": target_ids,
        "crawl_runs": run_ids, "artifacts": artifact_ids,
        "quota_resource_states": {int(row["id"]) for row in rows["quota_resource_states"] if int(row["work_id"]) == work_id},
    }
    filtered: dict[str, list[dict[str, object]]] = {}
    for table, table_rows in rows.items():
        kept = []
        for row in table_rows:
            if table == "works" and int(row["id"]) == work_id:
                continue
            if table in ids_by_table and int(row["id"]) in ids_by_table[table]:
                continue
            if table in {"acquisition_scope_sync", "discovery_inventory_evidence"} and int(row["work_id"]) == work_id:
                continue
            if table == "discovery_inventory_positions" and str(row["discovery_key"]) in discovery_keys:
                continue
            kept.append(row)
        filtered[table] = kept
    return hashlib.sha256(
        json.dumps(filtered, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


class CatalogService:
    """Connection-per-operation Catalog service with foreign keys enabled."""

    def __init__(self, path: str | Path = "catalog.sqlite") -> None:
        self.path = Path(path)

    def job_lock(self) -> CatalogJobLock:
        """Return the shared fail-fast lock for this Catalog's mutating jobs."""

        return CatalogJobLock(self.path)

    def initialize(self) -> None:
        with self._connection(initialize_schema=False) as connection:
            try:
                schema.initialize(connection)
            except schema.SchemaError as exc:
                raise self._schema_error(exc) from exc

    def schema_version(self) -> int:
        if not self.path.exists():
            return 0
        with self._connection(initialize_schema=False) as connection:
            return schema.user_version(connection)

    def delete_work_records(
        self,
        work_id: int,
        *,
        expected_fingerprint: str,
        expected_non_target_fingerprint: str,
    ) -> None:
        """Delete one complete Work graph under one CAS transaction.

        The caller must have performed the read-only preview.  The fingerprint
        is checked again inside ``BEGIN IMMEDIATE`` so no stale plan can delete
        a changed graph.  The non-target fingerprint is mandatory and is
        checked again after the DELETE, before the transaction can commit. No
        foreign-key disabling or whole-database restore is used.
        """

        tables = (
            "works", "items", "sources", "source_targets", "crawl_runs", "artifacts",
            "quota_resource_states", "acquisition_scope_sync",
            "discovery_inventory_evidence", "discovery_inventory_positions",
        )
        with self._connection(initialize_schema=False) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = _catalog_row_fingerprint(connection, tables)
            if current != expected_fingerprint:
                raise CatalogError("Catalog changed since work deletion preview")
            work = connection.execute("SELECT id FROM works WHERE id = ?", (work_id,)).fetchone()
            if work is None:
                raise CatalogNotFoundError(f"Catalog Work not found: {work_id}")
            connection.execute(
                "DELETE FROM discovery_inventory_positions WHERE discovery_key IN "
                "(SELECT discovery_key FROM discovery_inventory_evidence WHERE work_id = ?)",
                (work_id,),
            )
            connection.execute("DELETE FROM discovery_inventory_evidence WHERE work_id = ?", (work_id,))
            connection.execute("DELETE FROM artifacts WHERE item_id IN (SELECT id FROM items WHERE work_id = ?)", (work_id,))
            connection.execute("DELETE FROM crawl_runs WHERE item_id IN (SELECT id FROM items WHERE work_id = ?)", (work_id,))
            connection.execute("DELETE FROM source_targets WHERE source_id IN (SELECT id FROM sources WHERE item_id IN (SELECT id FROM items WHERE work_id = ?))", (work_id,))
            connection.execute("DELETE FROM sources WHERE item_id IN (SELECT id FROM items WHERE work_id = ?)", (work_id,))
            connection.execute("DELETE FROM acquisition_scope_sync WHERE work_id = ?", (work_id,))
            connection.execute("DELETE FROM quota_resource_states WHERE work_id = ?", (work_id,))
            connection.execute("DELETE FROM items WHERE work_id = ?", (work_id,))
            connection.execute("DELETE FROM works WHERE id = ?", (work_id,))
            if connection.execute("SELECT 1 FROM works WHERE id = ?", (work_id,)).fetchone() is not None:
                raise CatalogError("Catalog Work deletion did not remove the requested Work")
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise CatalogError("Catalog foreign-key check failed after Work deletion")
            actual_non_target = _catalog_non_target_fingerprint(connection, tables, work_id)
            if actual_non_target != expected_non_target_fingerprint:
                raise CatalogError("Catalog non-target rows changed during Work deletion")
    def delete_discovery_key_records(
        self,
        work_id: int,
        key: str,
        record_ids: Mapping[str, Collection[int]],
        evidence_keys: Collection[str],
        *,
        expected_fingerprint: str,
        expected_after_fingerprint: str,
    ) -> None:
        """Commit the key-scoped deletion plan and verify the exact after state."""
        dependency_order = ("artifacts", "crawl_runs", "source_targets", "sources", "items")
        tables = (
            "works", "items", "sources", "source_targets", "crawl_runs", "artifacts",
            "quota_resource_states", "acquisition_scope_sync",
            "discovery_inventory_evidence", "discovery_inventory_positions",
        )
        if set(record_ids) != set(dependency_order) or set(evidence_keys) - {key}:
            raise CatalogError("Invalid discovery-key deletion plan")
        with self._connection(initialize_schema=False) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if _catalog_row_fingerprint(connection, tables) != expected_fingerprint:
                raise CatalogError("Catalog changed since key deletion preview")
            for evidence_key in evidence_keys:
                connection.execute("DELETE FROM discovery_inventory_positions WHERE discovery_key = ?", (evidence_key,))
                connection.execute(
                    "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ? AND work_id = ?",
                    (evidence_key, work_id),
                )
            for table in dependency_order:
                connection.executemany(f"DELETE FROM {table} WHERE id = ?", ((row_id,) for row_id in record_ids[table]))
            self._mark_acquisition_scope_stale(connection, work_id)
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise CatalogError("Catalog foreign-key check failed after key deletion")
            if _catalog_row_fingerprint(connection, tables) != expected_after_fingerprint:
                raise CatalogError("Catalog differs from the previewed key deletion result")

    # Work API ---------------------------------------------------------

    def create_work(self, work: WorkInput | Mapping[str, Any] | None = None, **fields: Any) -> Work:
        work_input = self._coerce_work_input(work, fields)
        self._validate_work_input(work_input)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            try:
                cursor = connection.execute(
                    "INSERT INTO works (work_key, title, author, genre, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (work_input.work_key, work_input.title, work_input.author, work_input.genre,
                     timestamp, timestamp),
                )
            except sqlite3.IntegrityError as exc:
                raise CatalogValidationError(f"Could not create work: {exc}") from exc
            row = connection.execute("SELECT * FROM works WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return self._work_from_row(row)

    def upsert_work(self, work: WorkInput | Mapping[str, Any], **fields: Any) -> Work:
        work_input = self._coerce_work_input(work, fields)
        self._validate_work_input(work_input)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT id FROM works WHERE work_key = ?", (work_input.work_key,)
            ).fetchone()
            if existing is None:
                cursor = connection.execute(
                    "INSERT INTO works (work_key, title, author, genre, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (work_input.work_key, work_input.title, work_input.author, work_input.genre,
                     timestamp, timestamp),
                )
                work_id = cursor.lastrowid
            else:
                work_id = existing["id"]
                connection.execute(
                    "UPDATE works SET title = ?, author = ?, genre = ?, updated_at = ? WHERE id = ?",
                    (work_input.title, work_input.author, work_input.genre, timestamp, work_id),
                )
            row = connection.execute("SELECT * FROM works WHERE id = ?", (work_id,)).fetchone()
        return self._work_from_row(row)

    def get_work(self, work_id: int) -> Work:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM works WHERE id = ?", (work_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog work not found: {work_id}")
        return self._work_from_row(row)

    def find_work(self, work_key: str) -> Work | None:
        self._validate_nonempty(work_key, "work_key")
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM works WHERE work_key = ?", (work_key,)).fetchone()
        return None if row is None else self._work_from_row(row)

    def list_works(self) -> list[Work]:
        with self._connection() as connection:
            rows = connection.execute("SELECT * FROM works ORDER BY id").fetchall()
        return [self._work_from_row(row) for row in rows]

    def fill_work_metadata(
        self,
        work_id: int,
        *,
        author: str | None = None,
        genre: str | None = None,
    ) -> Work:
        """Fill only currently-null Work metadata from non-null observations."""

        self._validate_optional_text(author, "author")
        self._validate_optional_text(genre, "genre")
        with self._connection() as connection:
            row = self._require_row(connection, "works", work_id, "work")
            assignments: list[str] = []
            values: list[Any] = []
            for column, incoming in (("author", author), ("genre", genre)):
                if incoming is not None and row[column] is None:
                    assignments.append(f"{column} = ?")
                    values.append(incoming)
            if assignments:
                assignments.append("updated_at = ?")
                values.extend([format_timestamp(now_jst()), work_id])
                connection.execute(
                    "UPDATE works SET " + ", ".join(assignments) + " WHERE id = ?", values
                )
            updated = connection.execute("SELECT * FROM works WHERE id = ?", (work_id,)).fetchone()
        return self._work_from_row(updated)

    # Item API ---------------------------------------------------------

    def create_item(
        self,
        item: ItemInput | Mapping[str, Any] | None = None,
        *,
        work_id: int | None = None,
        **fields: Any,
    ) -> Item:
        item_input = self._coerce_item_input(item, fields)
        self._validate_status(item_input.status)
        self._validate_optional_text(item_input.note, "note")
        if work_id is None:
            raise CatalogValidationError("work_id is required")
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            self._require_row(connection, "works", work_id, "work")
            cursor = connection.execute(
                "INSERT INTO items (work_id, item_title, kind, order_key, order_label, status, "
                "created_at, updated_at, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (work_id, item_input.item_title, item_input.kind, item_input.order_key,
                 item_input.order_label, item_input.status, timestamp, timestamp, item_input.note),
            )
            row = connection.execute("SELECT * FROM items WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return self._item_from_row(row)

    def get_item(self, item_id: int) -> Item:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog item not found: {item_id}")
        return self._item_from_row(row)

    def list_items(self, *, work_id: int | None = None, status: str | None = None) -> list[Item]:
        if status is not None:
            self._validate_status(status)
        conditions: list[str] = []
        values: list[Any] = []
        if work_id is not None:
            conditions.append("work_id = ?")
            values.append(work_id)
        if status is not None:
            conditions.append("status = ?")
            values.append(status)
        query = "SELECT * FROM items"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(query, values).fetchall()
        return [self._item_from_row(row) for row in rows]

    def set_item_status(
        self,
        item_id: int,
        status: str,
        *,
        completed_at: datetime | str | None = None,
    ) -> Item:
        """Set an Item status while enforcing the v6 completed_at invariant."""

        self._validate_status(status)
        finished = (
            format_timestamp(completed_at) or format_timestamp(now_jst())
            if status == "completed"
            else None
        )
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE items SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (status, finished, timestamp, item_id),
            )
            if cursor.rowcount == 0:
                raise CatalogNotFoundError(f"Catalog item not found: {item_id}")
            row = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._item_from_row(row)

    def mark_item_completed(
        self, item_id: int, *, completed_at: datetime | str | None = None
    ) -> Item:
        return self.set_item_status(item_id, "completed", completed_at=completed_at)

    def mark_item_pending(self, item_id: int) -> Item:
        """Return an item to Batch eligibility and clear its completion timestamp."""

        return self.set_item_status(item_id, "pending")

    def mark_item_skipped(self, item_id: int) -> Item:
        """Intentionally exclude an Item from normal Batch planning."""

        return self.set_item_status(item_id, "skipped")

    def mark_item_external(self, item_id: int) -> Item:
        """Record that an Item was acquired outside this crawler."""

        return self.set_item_status(item_id, "external")

    def update_item_note(self, item_id: int, note: str | None) -> Item:
        """Set, replace, or clear an operator-maintained Item note."""

        self._validate_optional_text(note, "note")
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE items SET note = ?, updated_at = ? WHERE id = ?",
                (note, timestamp, item_id),
            )
            if cursor.rowcount == 0:
                raise CatalogNotFoundError(f"Catalog item not found: {item_id}")
            row = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._item_from_row(row)

    def set_item_note(self, item_id: int, note: str) -> Item:
        """Set or replace an operator-maintained Item note."""

        return self.update_item_note(item_id, note)

    def clear_item_note(self, item_id: int) -> Item:
        """Clear an operator-maintained Item note."""

        return self.update_item_note(item_id, None)

    def update_item_metadata(
        self,
        item_id: int,
        *,
        item_title: str | None = None,
        kind: str | None = None,
        order_key: str | None = None,
        order_label: str | None = None,
    ) -> Item:
        """Patch observed Item metadata without clearing values with NULL."""

        for field, value in (
            ("item_title", item_title),
            ("kind", kind),
            ("order_key", order_key),
            ("order_label", order_label),
        ):
            self._validate_optional_text(value, field)
        with self._connection() as connection:
            self._require_row(connection, "items", item_id, "item")
            assignments: list[str] = []
            values: list[Any] = []
            for column, incoming in (
                ("item_title", item_title),
                ("kind", kind),
                ("order_key", order_key),
                ("order_label", order_label),
            ):
                if incoming is not None:
                    assignments.append(f"{column} = ?")
                    values.append(incoming)
            if assignments:
                assignments.append("updated_at = ?")
                values.extend([format_timestamp(now_jst()), item_id])
                connection.execute(
                    "UPDATE items SET " + ", ".join(assignments) + " WHERE id = ?", values
                )
            updated = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._item_from_row(updated)

    # Source API -------------------------------------------------------

    def create_source(
        self, source: SourceInput | Mapping[str, Any], *, item_id: int
    ) -> Source:
        source_input = self._coerce_source_input(source)
        self._validate_source_input(source_input)
        timestamp = format_timestamp(now_jst())
        last_seen = format_timestamp(source_input.last_seen_at) or timestamp
        with self._connection() as connection:
            item = self._require_row(connection, "items", item_id, "item")
            try:
                cursor = connection.execute(
                    "INSERT INTO sources (item_id, site, external_id, discovery_key, access_mode, "
                    "free_until, available, access_checked_at, last_seen_at, quota_started_at, "
                    "access_granted_until, published_at, created_at, updated_at, display_position) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (item_id, source_input.site, source_input.external_id, source_input.discovery_key,
                     source_input.access_mode, format_timestamp(source_input.free_until),
                     1 if source_input.available is None else int(source_input.available),
                     format_timestamp(source_input.access_checked_at), last_seen,
                     format_timestamp(source_input.quota_started_at),
                     format_timestamp(source_input.access_granted_until),
                     format_timestamp(source_input.published_at), timestamp, timestamp,
                     source_input.display_position),
                )
            except sqlite3.IntegrityError as exc:
                raise CatalogValidationError(f"Could not create source: {exc}") from exc
            if source_input.discovery_key is not None:
                connection.execute(
                    "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                    (source_input.discovery_key,),
                )
            self._mark_acquisition_scope_stale(connection, int(item["work_id"]))
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return self._source_from_row(row)

    def find_source(self, site: str, external_id: str) -> Source | None:
        self._validate_nonempty(site, "site")
        self._validate_nonempty(external_id, "external_id")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM sources WHERE site = ? AND external_id = ?", (site, external_id)
            ).fetchone()
        return None if row is None else self._source_from_row(row)

    find_source_by_external_id = find_source
    find_source_by_identity = find_source

    def get_source_by_external_id(self, site: str, external_id: str) -> Source:
        source = self.find_source(site, external_id)
        if source is None:
            raise CatalogNotFoundError(f"Catalog source not found: ({site}, {external_id})")
        return source

    def get_source(self, source_id: int) -> Source:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog source not found: {source_id}")
        return self._source_from_row(row)

    def list_sources(
        self, *, item_id: int | None = None, site: str | None = None,
        discovery_key: str | None = None,
    ) -> list[Source]:
        conditions: list[str] = []
        values: list[Any] = []
        if item_id is not None:
            conditions.append("item_id = ?")
            values.append(item_id)
        if site is not None:
            self._validate_nonempty(site, "site")
            conditions.append("site = ?")
            values.append(site)
        if discovery_key is not None:
            conditions.append("discovery_key = ?")
            values.append(discovery_key)
        query = "SELECT * FROM sources"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(query, values).fetchall()
        return [self._source_from_row(row) for row in rows]

    def set_source_display_positions(
        self,
        *,
        site: str,
        discovery_key: str,
        assignments: Mapping[int, int],
    ) -> tuple[Source, ...]:
        """Atomically set display positions for Sources in one Discovery scope.

        All assignments are validated, and all Source identities are checked,
        before the first UPDATE is issued.  The connection context rolls the
        complete batch back if any update fails.
        """

        self._validate_nonempty(site, "site")
        self._validate_nonempty(discovery_key, "discovery_key")
        if not isinstance(assignments, Mapping):
            raise CatalogValidationError("assignments must be a mapping")
        if not assignments:
            return ()

        normalized: tuple[tuple[int, int], ...] = tuple(assignments.items())
        for source_id, position in normalized:
            if isinstance(source_id, bool) or not isinstance(source_id, int) or source_id < 1:
                raise CatalogValidationError("source_id must be a positive integer")
            if isinstance(position, bool) or not isinstance(position, int) or position < 1:
                raise CatalogValidationError("display_position must be an integer >= 1")

        timestamp = format_timestamp(now_jst())
        source_ids = tuple(source_id for source_id, _ in normalized)
        placeholders = ", ".join("?" for _ in source_ids)
        with self._connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM sources WHERE id IN ({placeholders})", source_ids
            ).fetchall()
            rows_by_id = {row["id"]: row for row in rows}
            for source_id in source_ids:
                row = rows_by_id.get(source_id)
                if row is None:
                    raise CatalogNotFoundError(f"Catalog source not found: {source_id}")
                if row["site"] != site:
                    raise CatalogValidationError(
                        f"Source {source_id} does not belong to site {site!r}"
                    )
                if row["discovery_key"] != discovery_key:
                    raise CatalogValidationError(
                        f"Source {source_id} does not belong to Discovery scope {discovery_key!r}"
                    )

            proof_changed = any(
                rows_by_id[source_id]["display_position"] != position
                for source_id, position in normalized
            )

            for source_id, position in normalized:
                connection.execute(
                    "UPDATE sources SET display_position = ?, updated_at = ? WHERE id = ?",
                    (position, timestamp, source_id),
                )
            if proof_changed:
                connection.execute(
                    "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                    (discovery_key,),
                )

            updated_rows = [
                connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
                for source_id in source_ids
            ]
        return tuple(self._source_from_row(row) for row in updated_rows)

    def get_acquisition_scope_sync(self, work_key: str) -> AcquisitionScopeSync | None:
        """Read the last successfully applied Watchlist fingerprint for a work."""

        self._validate_nonempty(work_key, "work_key")
        with self._read_only_connection() as connection:
            row = connection.execute(
                "SELECT w.work_key, s.fingerprint, s.definition_fingerprint, "
                "s.configuration_json, s.status, s.synced_at "
                "FROM acquisition_scope_sync s JOIN works w ON w.id = s.work_id "
                "WHERE w.work_key = ?",
                (work_key,),
            ).fetchone()
        return None if row is None else AcquisitionScopeSync(**dict(row))

    def read_acquisition_scope_snapshot(
        self, work_key: str, *, discovery_keys: Collection[str] = ()
    ) -> AcquisitionScopeSnapshot | None:
        """Read a consistent, genuinely read-only snapshot for scope preview."""

        self._validate_nonempty(work_key, "work_key")
        with self._read_only_connection() as connection:
            connection.execute("BEGIN")
            work = connection.execute(
                "SELECT id FROM works WHERE work_key = ?", (work_key,)
            ).fetchone()
            if work is None:
                return None
            work_id = int(work["id"])
            source_rows = connection.execute(
                "SELECT s.* FROM sources s JOIN items i ON i.id = s.item_id "
                "WHERE i.work_id = ? ORDER BY s.id",
                (work_id,),
            ).fetchall()
            sync_row = connection.execute(
                "SELECT w.work_key, s.fingerprint, s.definition_fingerprint, "
                "s.configuration_json, s.status, s.synced_at "
                "FROM acquisition_scope_sync s JOIN works w ON w.id = s.work_id "
                "WHERE s.work_id = ?",
                (work_id,),
            ).fetchone()
            evidence_rows = connection.execute(
                "SELECT w.work_key, e.* FROM discovery_inventory_evidence e "
                "JOIN works w ON w.id = e.work_id WHERE e.work_id = ? "
                "ORDER BY e.discovery_key",
                (work_id,),
            ).fetchall()
            evidence: list[DiscoveryInventoryEvidence] = []
            for row in evidence_rows:
                values = dict(row)
                discovery_key = str(values["discovery_key"])
                position_rows = connection.execute(
                    "SELECT external_id, display_position, in_scope "
                    "FROM discovery_inventory_positions WHERE discovery_key = ? "
                    "ORDER BY display_position",
                    (discovery_key,),
                ).fetchall()
                values["positions"] = tuple(
                    DiscoveryInventoryPosition(
                        external_id=str(position["external_id"]),
                        display_position=int(position["display_position"]),
                        in_scope=bool(position["in_scope"]),
                    )
                    for position in position_rows
                )
                values.pop("work_id", None)
                evidence.append(DiscoveryInventoryEvidence(**values))
            sync = (
                None if sync_row is None else AcquisitionScopeSync(**dict(sync_row))
            )
            sources = tuple(self._source_from_row(row) for row in source_rows)
            keys = tuple(sorted(set(discovery_keys)))
            key_sources: list[DiscoveryKeySource] = []
            if keys:
                placeholders = ", ".join("?" for _ in keys)
                owner_rows = connection.execute(
                    "SELECT s.*, w.work_key AS owner_work_key FROM sources s "
                    "JOIN items i ON i.id = s.item_id JOIN works w ON w.id = i.work_id "
                    f"WHERE s.discovery_key IN ({placeholders}) ORDER BY s.id",
                    keys,
                ).fetchall()
                key_sources = [
                    DiscoveryKeySource(
                        source=self._source_from_row(
                            {key: value for key, value in dict(row).items()
                             if key != "owner_work_key"}
                        ),
                        work_key=str(row["owner_work_key"]),
                    )
                    for row in owner_rows
                ]
            revision_token = self._scope_revision_token(connection, work_id, keys)
        return AcquisitionScopeSnapshot(
            work_key=work_key,
            work_id=work_id,
            sources=sources,
            inventory_evidence=tuple(evidence),
            sync=sync,
            key_sources=tuple(key_sources),
            revision_token=revision_token,
        )

    def read_work_archive_artifacts(
        self, work_key: str
    ) -> tuple[tuple[CrawlRun, Artifact], ...]:
        """Read successful ZIP Artifacts for a Work from one read-only snapshot."""

        self._validate_nonempty(work_key, "work_key")
        with self._read_only_connection() as connection:
            connection.execute("BEGIN")
            work = connection.execute(
                "SELECT id FROM works WHERE work_key = ?", (work_key,)
            ).fetchone()
            if work is None:
                return ()
            work_id = int(work["id"])
            run_rows = connection.execute(
                "SELECT r.* FROM crawl_runs r JOIN items i ON i.id = r.item_id "
                "WHERE i.work_id = ? AND r.status = 'succeeded' ORDER BY r.id",
                (work_id,),
            ).fetchall()
            artifact_rows = connection.execute(
                "SELECT a.* FROM artifacts a JOIN crawl_runs r ON r.id = a.crawl_run_id "
                "JOIN items i ON i.id = r.item_id "
                "WHERE i.work_id = ? AND r.status = 'succeeded' "
                "AND a.kind = 'archive' AND a.format = 'zip' ORDER BY r.id, a.id",
                (work_id,),
            ).fetchall()
        runs_by_id = {
            int(row["id"]): self._crawl_run_from_row(row) for row in run_rows
        }
        return tuple(
            (runs_by_id[int(row["crawl_run_id"])], self._artifact_from_row(row))
            for row in artifact_rows
        )

    def read_work_archive_references(self, work_key: str) -> tuple[Artifact, ...]:
        """Read every ZIP Artifact reference for a Work, including history/imports."""

        self._validate_nonempty(work_key, "work_key")
        with self._read_only_connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                "SELECT a.* FROM artifacts a JOIN items i ON i.id = a.item_id "
                "JOIN works w ON w.id = i.work_id WHERE w.work_key = ? "
                "AND a.kind = 'archive' AND a.format = 'zip' ORDER BY a.id",
                (work_key,),
            ).fetchall()
        return tuple(self._artifact_from_row(row) for row in rows)

    def read_all_archive_references(self, *, include_other_formats: bool = False) -> tuple[Artifact, ...]:
        """Read Artifact references across Works for locator-alias checks."""

        with self._read_only_connection() as connection:
            connection.execute("BEGIN")
            where = " WHERE kind = 'archive' AND format = 'zip'" if not include_other_formats else ""
            rows = connection.execute("SELECT * FROM artifacts" + where + " ORDER BY id").fetchall()
        return tuple(self._artifact_from_row(row) for row in rows)

    def read_artifact_locators(self, artifact_ids: Collection[int]) -> dict[int, str | None]:
        """Read Artifact locators for recovery verification from one read-only snapshot."""

        ids = tuple(artifact_ids)
        if not ids:
            return {}
        if any(isinstance(artifact_id, bool) or not isinstance(artifact_id, int) for artifact_id in ids):
            raise CatalogValidationError("artifact_ids must contain integers")
        if len(set(ids)) != len(ids):
            raise CatalogValidationError("artifact_ids must be unique")
        placeholders = ", ".join("?" for _ in ids)
        with self._read_only_connection() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                f"SELECT id, locator FROM artifacts WHERE id IN ({placeholders})", ids
            ).fetchall()
        result = {int(row["id"]): row["locator"] for row in rows}
        missing = set(ids) - result.keys()
        if missing:
            raise CatalogNotFoundError(
                "Catalog artifacts not found: " + ", ".join(str(value) for value in sorted(missing))
            )
        return result

    @staticmethod
    def _scope_revision_token(
        connection: sqlite3.Connection, work_id: int, discovery_keys: Collection[str] = ()
    ) -> str:
        source_rows = connection.execute(
            "SELECT s.id, s.item_id, s.site, s.external_id, s.discovery_key, "
            "s.display_position, s.acquisition_enabled FROM sources s "
            "JOIN items i ON i.id = s.item_id WHERE i.work_id = ? ORDER BY s.id",
            (work_id,),
        ).fetchall()
        evidence_rows = connection.execute(
            "SELECT discovery_key, site, target_url, scope_fingerprint, listing_identity, "
            "inventory_digest, source_count, completed_at FROM discovery_inventory_evidence "
            "WHERE work_id = ? ORDER BY discovery_key",
            (work_id,),
        ).fetchall()
        evidence = []
        for row in evidence_rows:
            values = dict(row)
            values["positions"] = [
                list(position)
                for position in connection.execute(
                    "SELECT external_id, display_position, in_scope "
                    "FROM discovery_inventory_positions WHERE discovery_key = ? "
                    "ORDER BY display_position",
                    (row["discovery_key"],),
                ).fetchall()
            ]
            evidence.append(values)
        sync = connection.execute(
            "SELECT fingerprint, definition_fingerprint, configuration_json, status, synced_at "
            "FROM acquisition_scope_sync WHERE work_id = ?",
            (work_id,),
        ).fetchone()
        keys = tuple(sorted(set(discovery_keys)))
        key_sources = []
        if keys:
            placeholders = ", ".join("?" for _ in keys)
            key_sources = [
                dict(row)
                for row in connection.execute(
                    "SELECT s.id, s.item_id, s.site, s.external_id, s.discovery_key, "
                    "i.work_id, w.work_key AS owner_work_key "
                    "FROM sources s JOIN items i ON i.id = s.item_id "
                    "JOIN works w ON w.id = i.work_id "
                    f"WHERE s.discovery_key IN ({placeholders}) ORDER BY s.id",
                    keys,
                ).fetchall()
            ]
        payload = {
            "sources": [dict(row) for row in source_rows],
            "evidence": evidence,
            "sync": None if sync is None else dict(sync),
            "key_sources": key_sources,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    def apply_acquisition_scope_sync(
        self,
        *,
        work_key: str,
        fingerprint: str,
        source_flags: Mapping[int, bool],
        definition_fingerprint: str | None = None,
        configuration_json: str = "[]",
        expected_revision_token: str | None = None,
        discovery_keys: Collection[str] = (),
    ) -> tuple[Source, ...]:
        """Atomically set one Work's acquisition flags and successful sync marker."""

        self._validate_nonempty(work_key, "work_key")
        self._validate_nonempty(fingerprint, "fingerprint")
        self._validate_nonempty(configuration_json, "configuration_json")
        if definition_fingerprint is None:
            definition_fingerprint = fingerprint
        self._validate_nonempty(definition_fingerprint, "definition_fingerprint")
        if not isinstance(source_flags, Mapping):
            raise CatalogValidationError("source_flags must be a mapping")
        normalized: tuple[tuple[int, bool], ...] = tuple(source_flags.items())
        for source_id, enabled in normalized:
            if isinstance(source_id, bool) or not isinstance(source_id, int) or source_id < 1:
                raise CatalogValidationError("source_id must be a positive integer")
            if not isinstance(enabled, bool):
                raise CatalogValidationError("acquisition_enabled must be a boolean")
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            work = connection.execute(
                "SELECT id FROM works WHERE work_key = ?", (work_key,)
            ).fetchone()
            if work is None:
                raise CatalogNotFoundError(f"Catalog work not found: {work_key}")
            work_id = int(work["id"])
            if expected_revision_token is not None:
                actual_revision = self._scope_revision_token(
                    connection, work_id, discovery_keys
                )
                if actual_revision != expected_revision_token:
                    raise CatalogValidationError(
                        "Catalog scope state changed after preview; create a new preview"
                    )
            all_source_ids = {
                int(row["id"])
                for row in connection.execute(
                    "SELECT s.id FROM sources s JOIN items i ON i.id = s.item_id "
                    "WHERE i.work_id = ?",
                    (work_id,),
                )
            }
            if {source_id for source_id, _ in normalized} != all_source_ids:
                raise CatalogValidationError(
                    "source_flags must cover every current Source in the work"
                )
            if normalized:
                ids = tuple(source_id for source_id, _ in normalized)
                placeholders = ", ".join("?" for _ in ids)
                rows = connection.execute(
                    "SELECT s.id FROM sources s JOIN items i ON i.id = s.item_id "
                    f"WHERE s.id IN ({placeholders}) AND i.work_id = ?",
                    (*ids, work_id),
                ).fetchall()
                if {int(row["id"]) for row in rows} != set(ids):
                    raise CatalogValidationError(
                        "source_flags contains a missing Source or a Source from another work"
                    )
                for source_id, enabled in normalized:
                    connection.execute(
                        "UPDATE sources SET acquisition_enabled = ?, updated_at = ? WHERE id = ?",
                        (int(enabled), timestamp, source_id),
                    )
            connection.execute(
                "INSERT INTO acquisition_scope_sync(work_id, fingerprint, definition_fingerprint, "
                "configuration_json, status, synced_at) VALUES (?, ?, ?, ?, 'synced', ?) "
                "ON CONFLICT(work_id) DO UPDATE SET fingerprint = excluded.fingerprint, "
                "definition_fingerprint = excluded.definition_fingerprint, "
                "configuration_json = excluded.configuration_json, status = 'synced', "
                "synced_at = excluded.synced_at",
                (work_id, fingerprint, definition_fingerprint, configuration_json, timestamp),
            )
            rows = connection.execute(
                "SELECT s.* FROM sources s JOIN items i ON i.id = s.item_id "
                "WHERE i.work_id = ? ORDER BY s.id",
                (work_id,),
            ).fetchall()
        return tuple(self._source_from_row(row) for row in rows)

    def apply_discovery_acquisition_flags(
        self,
        *,
        work_id: int,
        site: str,
        discovery_key: str,
        flags_by_external_id: Mapping[str, bool] | None,
    ) -> None:
        """Reflect one successful Discovery key without requiring other keys.

        None enables all Sources owned by this unbounded key. A mapping changes
        only classified rows; unobserved/other-key history keeps its prior flag.
        This does not claim that a complete Work scope sync has been performed.
        """
        self._validate_nonempty(site, "site")
        self._validate_nonempty(discovery_key, "discovery_key")
        if flags_by_external_id is not None:
            for external_id, enabled in flags_by_external_id.items():
                self._validate_nonempty(external_id, "external_id")
                if not isinstance(enabled, bool):
                    raise CatalogValidationError("acquisition_enabled must be a boolean")
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._require_row(connection, "works", work_id, "work")
            rows = connection.execute(
                "SELECT s.id, s.external_id, s.acquisition_enabled FROM sources s "
                "JOIN items i ON i.id = s.item_id "
                "WHERE i.work_id = ? AND s.site = ? AND s.discovery_key = ?",
                (work_id, site, discovery_key),
            ).fetchall()
            changed = False
            for row in rows:
                desired = (
                    True if flags_by_external_id is None
                    else flags_by_external_id.get(row["external_id"])
                )
                if desired is None or bool(row["acquisition_enabled"]) == desired:
                    continue
                connection.execute(
                    "UPDATE sources SET acquisition_enabled = ?, updated_at = ? WHERE id = ?",
                    (int(desired), timestamp, row["id"]),
                )
                changed = True
            if changed:
                self._mark_acquisition_scope_stale(connection, work_id)

    def get_discovery_inventory_evidence(
        self, discovery_key: str
    ) -> DiscoveryInventoryEvidence | None:
        """Return complete-listing evidence stored by a successful full Discovery."""

        self._validate_nonempty(discovery_key, "discovery_key")
        with self._read_only_connection() as connection:
            row = connection.execute(
                "SELECT w.work_key, e.* FROM discovery_inventory_evidence e "
                "JOIN works w ON w.id = e.work_id WHERE e.discovery_key = ?",
                (discovery_key,),
            ).fetchone()
            if row is None:
                return None
            position_rows = connection.execute(
                "SELECT external_id, display_position, in_scope FROM discovery_inventory_positions "
                "WHERE discovery_key = ? ORDER BY display_position",
                (discovery_key,),
            ).fetchall()
        values = dict(row)
        values.pop("work_id", None)
        values["positions"] = tuple(
            DiscoveryInventoryPosition(
                external_id=str(position_row["external_id"]),
                display_position=int(position_row["display_position"]),
                in_scope=bool(position_row["in_scope"]),
            )
            for position_row in position_rows
        )
        return DiscoveryInventoryEvidence(**values)

    def invalidate_discovery_inventory_evidence(self, discovery_key: str) -> None:
        """Invalidate listing proof without changing the saved acquisition binding."""
        self._validate_nonempty(discovery_key, "discovery_key")
        with self._connection() as connection:
            connection.execute(
                "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                (discovery_key,),
            )

    def record_discovery_inventory_evidence(
        self,
        *,
        work_key: str,
        discovery_key: str,
        site: str,
        target_url: str,
        scope_fingerprint: str,
        listing_identity: str,
        positions: Collection[DiscoveryInventoryPosition | Mapping[str, Any]],
    ) -> DiscoveryInventoryEvidence:
        """Replace one full-listing proof and refresh only its observed positions.

        No Item status, availability, access state, acquisition flag, target,
        or artifact history is changed. Call only after a site adapter proves
        that the complete listing (including both boundaries) was observed.
        """

        for value, label in (
            (work_key, "work_key"), (discovery_key, "discovery_key"),
            (site, "site"), (target_url, "target_url"),
            (scope_fingerprint, "scope_fingerprint"),
            (listing_identity, "listing_identity"),
        ):
            self._validate_nonempty(value, label)
        if not _SHA256.fullmatch(scope_fingerprint):
            raise CatalogValidationError("scope_fingerprint must be a SHA256 hex digest")
        normalized: list[DiscoveryInventoryPosition] = []
        for value in positions:
            if isinstance(value, DiscoveryInventoryPosition):
                position = value
            elif isinstance(value, Mapping):
                try:
                    position = DiscoveryInventoryPosition(**value)
                except TypeError as exc:
                    raise CatalogValidationError(str(exc)) from exc
            else:
                raise CatalogValidationError("positions must contain inventory position records")
            self._validate_nonempty(position.external_id, "external_id")
            if (isinstance(position.display_position, bool)
                    or not isinstance(position.display_position, int)
                    or position.display_position < 1):
                raise CatalogValidationError("display_position must be an integer >= 1")
            if not isinstance(position.in_scope, bool):
                raise CatalogValidationError("in_scope must be a boolean")
            normalized.append(position)
        ids = [position.external_id for position in normalized]
        order_values = [position.display_position for position in normalized]
        if len(ids) != len(set(ids)) or len(order_values) != len(set(order_values)):
            raise CatalogValidationError("inventory identities and positions must be unique")
        normalized.sort(key=lambda value: (value.display_position, value.external_id))
        digest_input = [
            (value.external_id, value.display_position, value.in_scope) for value in normalized
        ]
        digest = hashlib.sha256(
            json.dumps(digest_input, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        timestamp = format_timestamp(now_jst())
        in_scope_ids = {item.external_id for item in normalized if item.in_scope}
        with self._connection() as connection:
            work = connection.execute(
                "SELECT id FROM works WHERE work_key = ?", (work_key,)
            ).fetchone()
            if work is None:
                raise CatalogNotFoundError(f"Catalog work not found: {work_key}")
            work_id = int(work["id"])
            existing = connection.execute(
                "SELECT s.external_id, s.discovery_key, i.work_id FROM sources s "
                "JOIN items i ON i.id = s.item_id WHERE s.site = ? AND s.external_id IN ("
                + (", ".join("?" for _ in ids) if ids else "NULL")
                + ")",
                (site, *ids),
            ).fetchall()
            for row in existing:
                # The complete listing may include another key's disjoint scope
                # within this Work. Keep its ownership and Source state untouched.
                if int(row["work_id"]) != work_id or (
                    row["external_id"] in in_scope_ids
                    and row["discovery_key"] not in (None, discovery_key)
                ):
                    raise CatalogValidationError(
                        "inventory contains an existing Source owned by another work or Discovery key"
                    )
            if in_scope_ids:
                in_scope_rows = connection.execute(
                    "SELECT s.external_id FROM sources s JOIN items i ON i.id = s.item_id "
                    "WHERE s.site = ? AND s.discovery_key = ? AND i.work_id = ? AND "
                    "s.external_id IN ("
                    + ", ".join("?" for _ in in_scope_ids)
                    + ")",
                    (site, discovery_key, work_id, *sorted(in_scope_ids)),
                ).fetchall()
                if {str(row["external_id"]) for row in in_scope_rows} != in_scope_ids:
                    raise CatalogValidationError(
                        "complete in-scope inventory contains a Source not materialized in Catalog"
                    )
            connection.execute(
                "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                (discovery_key,),
            )
            connection.execute(
                "INSERT INTO discovery_inventory_evidence "
                "(discovery_key, work_id, site, target_url, scope_fingerprint, listing_identity, "
                "inventory_digest, source_count, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (discovery_key, work_id, site, target_url, scope_fingerprint, listing_identity,
                 digest, len(normalized), timestamp),
            )
            connection.executemany(
                "INSERT INTO discovery_inventory_positions "
                "(discovery_key, site, external_id, display_position, in_scope) "
                "VALUES (?, ?, ?, ?, ?)",
                [(discovery_key, site, item.external_id, item.display_position, int(item.in_scope))
                 for item in normalized],
            )
            for item in normalized:
                connection.execute(
                    "UPDATE sources SET display_position = ?, updated_at = ? WHERE site = ? "
                    "AND external_id = ? AND discovery_key = ? AND item_id IN "
                    "(SELECT id FROM items WHERE work_id = ?)",
                    (item.display_position, timestamp, site, item.external_id, discovery_key, work_id),
                )
        evidence = self.get_discovery_inventory_evidence(discovery_key)
        assert evidence is not None
        return evidence

    def update_source_external_state(
        self,
        site: str,
        external_id: str,
        *,
        discovery_key: str | None | object = _UNSET,
        access_mode: str | object = _UNSET,
        free_until: datetime | str | None | object = _UNSET,
        available: bool | object = _UNSET,
        access_checked_at: datetime | str | None | object = _UNSET,
        last_seen_at: datetime | str | None | object = _UNSET,
        published_at: datetime | str | None | object = _UNSET,
        display_position: int | None | object = _UNSET,
    ) -> Source:
        self._validate_nonempty(site, "site")
        self._validate_nonempty(external_id, "external_id")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM sources WHERE site = ? AND external_id = ?", (site, external_id)
            ).fetchone()
            if row is None:
                raise CatalogNotFoundError(f"Catalog source not found: ({site}, {external_id})")
            old_discovery_key = row["discovery_key"]
            new_discovery_key = old_discovery_key if discovery_key is _UNSET else discovery_key
            proof_changed = (
                new_discovery_key != old_discovery_key
                or (display_position is not _UNSET and display_position != row["display_position"])
            )
            assignments: list[str] = []
            values: list[Any] = []
            for column, value in (
                ("discovery_key", discovery_key), ("access_mode", access_mode),
                ("free_until", free_until), ("available", available),
                ("access_checked_at", access_checked_at), ("last_seen_at", last_seen_at),
                ("published_at", published_at), ("display_position", display_position),
            ):
                if value is _UNSET:
                    continue
                if column == "access_mode":
                    self._validate_access_mode(value)
                elif column == "available":
                    if not isinstance(value, bool):
                        raise CatalogValidationError("available must be a boolean")
                    value = int(value)
                elif column in {"free_until", "access_checked_at", "last_seen_at", "published_at"}:
                    value = format_timestamp(value)
                elif column == "display_position":
                    self._validate_display_position(value)
                assignments.append(f"{column} = ?")
                values.append(value)
            if assignments:
                assignments.append("updated_at = ?")
                values.extend([format_timestamp(now_jst()), site, external_id])
                connection.execute(
                    "UPDATE sources SET " + ", ".join(assignments) +
                    " WHERE site = ? AND external_id = ?", values
                )
                if proof_changed:
                    for invalidated_key in {old_discovery_key, new_discovery_key} - {None}:
                        connection.execute(
                            "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                            (invalidated_key,),
                        )
                    if old_discovery_key != new_discovery_key:
                        work_id_row = connection.execute(
                            "SELECT work_id FROM items WHERE id = ?", (row["item_id"],)
                        ).fetchone()
                        self._mark_acquisition_scope_stale(connection, int(work_id_row["work_id"]))
            updated = connection.execute(
                "SELECT * FROM sources WHERE site = ? AND external_id = ?", (site, external_id)
            ).fetchone()
        return self._source_from_row(updated)

    def record_quota_access(
        self,
        source_id: int,
        *,
        quota_started_at: datetime | str,
        access_granted_until: datetime | str | None,
    ) -> Source:
        started = format_timestamp(quota_started_at)
        if started is None:
            raise CatalogValidationError("quota_started_at is required")
        granted_until = format_timestamp(access_granted_until)
        with self._connection() as connection:
            self._require_row(connection, "sources", source_id, "source")
            connection.execute(
                "UPDATE sources SET quota_started_at = ?, access_granted_until = ?, updated_at = ? "
                "WHERE id = ?", (started, granted_until, format_timestamp(now_jst()), source_id)
            )
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        return self._source_from_row(row)

    def record_confirmed_access_grant(
        self,
        source_id: int,
        *,
        site: str,
        external_id: str,
        observed_at: datetime | str,
        access_granted_until: datetime | str,
    ) -> Source:
        """Persist one finite direct grant without changing quota or Item state."""

        self._validate_nonempty(site, "site")
        self._validate_nonempty(external_id, "external_id")
        observed = format_timestamp(observed_at)
        granted_until = format_timestamp(access_granted_until)
        if observed is None or granted_until is None:
            raise CatalogValidationError("confirmed grant timestamps are required")
        observed_dt = datetime.fromisoformat(observed)
        granted_until_dt = datetime.fromisoformat(granted_until)
        if granted_until_dt <= observed_dt:
            raise CatalogValidationError(
                "confirmed grant expiry must follow its observation"
            )

        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            source = self._require_row(connection, "sources", source_id, "source")
            if source["site"] != site or source["external_id"] != external_id:
                raise CatalogValidationError(
                    "confirmed grant identity does not match the selected source"
                )
            existing_value = source["access_granted_until"]
            if existing_value is not None:
                try:
                    existing = datetime.fromisoformat(existing_value)
                except ValueError as exc:
                    raise CatalogValidationError(
                        "existing access grant timestamp is invalid"
                    ) from exc
                if existing.tzinfo is None or existing.utcoffset() is None:
                    raise CatalogValidationError(
                        "existing access grant timestamp must be timezone-aware"
                    )
                if existing >= granted_until_dt:
                    return self._source_from_row(source)
            connection.execute(
                "UPDATE sources SET access_granted_until = ?, updated_at = ? "
                "WHERE id = ? AND site = ? AND external_id = ?",
                (granted_until, timestamp, source_id, site, external_id),
            )
            updated = self._require_row(connection, "sources", source_id, "source")
        return self._source_from_row(updated)

    def get_quota_resource_state(
        self, work_id: int, *, site: str, resource: str
    ) -> QuotaResourceState | None:
        """Return the last confirmed consumption for one Work/resource pair."""

        self._validate_nonempty(site, "site")
        self._validate_nonempty(resource, "resource")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM quota_resource_states "
                "WHERE work_id = ? AND site = ? AND resource = ?",
                (work_id, site, resource),
            ).fetchone()
        return None if row is None else self._quota_resource_state_from_row(row)

    def record_quota_access_with_resource_state(
        self,
        source_id: int,
        *,
        work_id: int,
        site: str,
        resource: str,
        consumed_at: datetime | str,
        access_granted_until: datetime | str | None,
    ) -> tuple[Source, QuotaResourceState]:
        """Atomically persist source grant and confirmed Work resource use."""

        self._validate_nonempty(site, "site")
        self._validate_nonempty(resource, "resource")
        consumed = format_timestamp(consumed_at)
        if consumed is None:
            raise CatalogValidationError("consumed_at is required")
        granted_until = format_timestamp(access_granted_until)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            source = self._require_row(connection, "sources", source_id, "source")
            item = self._require_row(connection, "items", source["item_id"], "item")
            if source["site"] != site:
                raise CatalogValidationError("source.site does not match site")
            if item["work_id"] != work_id:
                raise CatalogValidationError("source item does not belong to work_id")
            existing_state = connection.execute(
                "SELECT * FROM quota_resource_states "
                "WHERE work_id = ? AND site = ? AND resource = ?",
                (work_id, site, resource),
            ).fetchone()
            if existing_state is not None:
                existing_consumed = datetime.fromisoformat(
                    existing_state["last_consumed_at"]
                )
                observed_consumed = datetime.fromisoformat(consumed)
                if existing_consumed > observed_consumed:
                    source_row = connection.execute(
                        "SELECT * FROM sources WHERE id = ?", (source_id,)
                    ).fetchone()
                    return (
                        self._source_from_row(source_row),
                        self._quota_resource_state_from_row(existing_state),
                    )
            connection.execute(
                "UPDATE sources SET quota_started_at = ?, access_granted_until = ?, "
                "updated_at = ? WHERE id = ?",
                (consumed, granted_until, timestamp, source_id),
            )
            connection.execute(
                "INSERT INTO quota_resource_states "
                "(work_id, site, resource, last_consumed_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(work_id, site, resource) DO UPDATE SET "
                "last_consumed_at = excluded.last_consumed_at, updated_at = excluded.updated_at",
                (work_id, site, resource, consumed, timestamp, timestamp),
            )
            source_row = connection.execute(
                "SELECT * FROM sources WHERE id = ?", (source_id,)
            ).fetchone()
            state_row = connection.execute(
                "SELECT * FROM quota_resource_states "
                "WHERE work_id = ? AND site = ? AND resource = ?",
                (work_id, site, resource),
            ).fetchone()
        return self._source_from_row(source_row), self._quota_resource_state_from_row(state_row)

    def clear_quota_access(
        self,
        source_id: int,
        *,
        expected_quota_started_at: datetime | str,
    ) -> Source:
        """Clear one recorded quota reservation after an explicit repair.

        The expected timestamp makes the repair compare-and-set style: a
        concurrent or newer quota reservation is never silently cleared.
        ``access_mode`` and all crawl history remain unchanged.
        """

        expected = format_timestamp(expected_quota_started_at)
        if expected is None:
            raise CatalogValidationError("expected_quota_started_at is required")
        with self._connection() as connection:
            self._require_row(connection, "sources", source_id, "source")
            cursor = connection.execute(
                "UPDATE sources SET quota_started_at = NULL, access_granted_until = NULL, "
                "updated_at = ? WHERE id = ? AND quota_started_at = ?",
                (format_timestamp(now_jst()), source_id, expected),
            )
            if cursor.rowcount != 1:
                raise CatalogValidationError(
                    "Quota reservation changed or is already clear; refusing to overwrite it"
                )
            row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        return self._source_from_row(row)

    def mark_sources_unavailable_except(
        self, *, site: str, discovery_key: str, observed_external_ids: Collection[str]
    ) -> int:
        self._validate_nonempty(site, "site")
        self._validate_nonempty(discovery_key, "discovery_key")
        observed = tuple(dict.fromkeys(observed_external_ids))
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            where = "site = ? AND discovery_key = ? AND available = 1"
            values: list[Any] = [site, discovery_key]
            if observed:
                placeholders = ", ".join("?" for _ in observed)
                where += f" AND external_id NOT IN ({placeholders})"
                values.extend(observed)
            cursor = connection.execute(
                f"UPDATE sources SET available = 0, updated_at = ? WHERE {where}",
                [timestamp, *values],
            )
            if cursor.rowcount:
                affected_work_ids = connection.execute(
                    "SELECT DISTINCT i.work_id FROM sources s JOIN items i ON i.id = s.item_id "
                    "WHERE s.site = ? AND s.discovery_key = ?",
                    (site, discovery_key),
                ).fetchall()
                connection.execute(
                    "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                    (discovery_key,),
                )
                for row in affected_work_ids:
                    self._mark_acquisition_scope_stale(connection, int(row["work_id"]))
        return cursor.rowcount

    def create_discovered_item_source_target(
        self,
        *,
        work_id: int,
        item_input: ItemInput | Mapping[str, Any],
        source_input: SourceInput | Mapping[str, Any],
        web_target_input: SourceTargetInput | Mapping[str, Any],
    ) -> CatalogRecord:
        """Atomically create a new Discovery Item, Source, and Target graph."""

        item = self._coerce_item_input(item_input)
        source = self._coerce_source_input(source_input)
        target = self._coerce_source_target_input(web_target_input)
        self._validate_status(item.status)
        self._validate_optional_text(item.note, "note")
        self._validate_source_input(source)
        self._validate_source_target_input(target)
        timestamp = format_timestamp(now_jst())
        last_seen = format_timestamp(source.last_seen_at) or timestamp
        with self._connection() as connection:
            self._require_row(connection, "works", work_id, "work")
            try:
                item_cursor = connection.execute(
                    "INSERT INTO items (work_id, item_title, kind, order_key, order_label, status, "
                    "created_at, updated_at, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (work_id, item.item_title, item.kind, item.order_key, item.order_label,
                     item.status, timestamp, timestamp, item.note),
                )
                item_id = item_cursor.lastrowid
                source_cursor = connection.execute(
                    "INSERT INTO sources (item_id, site, external_id, discovery_key, access_mode, "
                    "free_until, available, access_checked_at, last_seen_at, quota_started_at, "
                    "access_granted_until, published_at, created_at, updated_at, display_position) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (item_id, source.site, source.external_id, source.discovery_key,
                     source.access_mode, format_timestamp(source.free_until),
                     1 if source.available is None else int(source.available),
                     format_timestamp(source.access_checked_at), last_seen, None,
                     format_timestamp(source.access_granted_until),
                     format_timestamp(source.published_at),
                     timestamp, timestamp, source.display_position),
                )
                source_id = source_cursor.lastrowid
                if source.discovery_key is not None:
                    connection.execute(
                        "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                        (source.discovery_key,),
                    )
                self._mark_acquisition_scope_stale(connection, work_id)
                target_cursor = connection.execute(
                    "INSERT INTO source_targets (source_id, backend, target_key, locator, priority, "
                    "enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (source_id, target.backend, target.target_key, target.locator, target.priority,
                     int(target.enabled), timestamp, timestamp),
                )
            except sqlite3.IntegrityError as exc:
                raise CatalogValidationError(
                    f"Could not create discovered item/source/target: {exc}"
                ) from exc
            item_row = connection.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
            source_row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
            target_row = connection.execute(
                "SELECT * FROM source_targets WHERE id = ?", (target_cursor.lastrowid,)
            ).fetchone()
        return CatalogRecord(
            item=self._item_from_row(item_row),
            source=self._source_from_row(source_row),
            target=self._source_target_from_row(target_row),
        )

    def refresh_discovered_source(
        self,
        *,
        work_id: int,
        source_id: int,
        item_input: ItemInput | Mapping[str, Any],
        source_input: SourceInput | Mapping[str, Any],
        web_target_input: SourceTargetInput | Mapping[str, Any],
        access_granted_until_observed: bool = False,
    ) -> CatalogRecord:
        """Atomically refresh an existing Discovery graph without local-state writes."""

        item = self._coerce_item_input(item_input)
        source = self._coerce_source_input(source_input)
        target = self._coerce_source_target_input(web_target_input)
        self._validate_status(item.status)
        self._validate_optional_text(item.note, "note")
        self._validate_source_input(source)
        self._validate_source_target_input(target)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            existing_source = self._require_row(connection, "sources", source_id, "source")
            existing_item = self._require_row(connection, "items", existing_source["item_id"], "item")
            if existing_item["work_id"] != work_id:
                raise CatalogValidationError("existing source belongs to a different work")
            if existing_source["site"] != source.site or existing_source["external_id"] != source.external_id:
                raise CatalogValidationError("source identity cannot be changed")
            existing_key = existing_source["discovery_key"]
            if existing_key is not None and existing_key != source.discovery_key:
                raise CatalogValidationError("source belongs to a different Discovery scope")
            proof_changed = (
                source.discovery_key != existing_key
                or (
                    source.display_position is not None
                    and source.display_position != existing_source["display_position"]
                )
            )
            if proof_changed:
                for invalidated_key in {existing_key, source.discovery_key} - {None}:
                    connection.execute(
                        "DELETE FROM discovery_inventory_evidence WHERE discovery_key = ?",
                        (invalidated_key,),
                    )
                if source.discovery_key != existing_key:
                    self._mark_acquisition_scope_stale(connection, work_id)
            assignments = [
                "discovery_key = ?",
                "access_mode = ?",
                "free_until = ?",
                "access_checked_at = ?",
                "last_seen_at = ?",
            ]
            values: list[Any] = [
                source.discovery_key,
                source.access_mode,
                format_timestamp(source.free_until),
                format_timestamp(source.access_checked_at),
                format_timestamp(source.last_seen_at) or timestamp,
            ]
            if source.available is not None:
                assignments.append("available = ?")
                values.append(int(source.available))
            if source.access_granted_until is not None or access_granted_until_observed:
                assignments.append("access_granted_until = ?")
                values.append(format_timestamp(source.access_granted_until))
            if source.published_at is not None:
                assignments.append("published_at = ?")
                values.append(format_timestamp(source.published_at))
            if source.display_position is not None:
                assignments.append("display_position = ?")
                values.append(source.display_position)
            assignments.append("updated_at = ?")
            values.extend([timestamp, source_id])
            connection.execute(
                "UPDATE sources SET " + ", ".join(assignments) + " WHERE id = ?", values
            )
            for column, incoming in (
                ("item_title", item.item_title),
                ("kind", item.kind),
                ("order_key", item.order_key),
                ("order_label", item.order_label),
            ):
                if incoming is not None:
                    connection.execute(
                        f"UPDATE items SET {column} = ?, updated_at = ? WHERE id = ?",
                        (incoming, timestamp, existing_item["id"]),
                    )
            existing_target = connection.execute(
                "SELECT id FROM source_targets WHERE source_id = ? AND backend = ? AND target_key = ?",
                (source_id, target.backend, target.target_key),
            ).fetchone()
            if existing_target is None:
                target_cursor = connection.execute(
                    "INSERT INTO source_targets (source_id, backend, target_key, locator, priority, "
                    "enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (source_id, target.backend, target.target_key, target.locator, target.priority,
                     int(target.enabled), timestamp, timestamp),
                )
                target_id = target_cursor.lastrowid
            else:
                target_id = existing_target["id"]
                connection.execute(
                    "UPDATE source_targets SET locator = ?, priority = ?, enabled = ?, updated_at = ? "
                    "WHERE id = ?",
                    (target.locator, target.priority, int(target.enabled), timestamp, target_id),
                )
            item_row = connection.execute("SELECT * FROM items WHERE id = ?", (existing_item["id"],)).fetchone()
            source_row = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
            target_row = connection.execute("SELECT * FROM source_targets WHERE id = ?", (target_id,)).fetchone()
        return CatalogRecord(
            item=self._item_from_row(item_row),
            source=self._source_from_row(source_row),
            target=self._source_target_from_row(target_row),
        )

    # SourceTarget API -------------------------------------------------

    def create_source_target(
        self, target: SourceTargetInput | Mapping[str, Any], *, source_id: int
    ) -> SourceTarget:
        target_input = self._coerce_source_target_input(target)
        self._validate_source_target_input(target_input)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            self._require_row(connection, "sources", source_id, "source")
            try:
                cursor = connection.execute(
                    "INSERT INTO source_targets (source_id, backend, target_key, locator, priority, "
                    "enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (source_id, target_input.backend, target_input.target_key, target_input.locator,
                     target_input.priority, int(target_input.enabled), timestamp, timestamp),
                )
            except sqlite3.IntegrityError as exc:
                raise CatalogValidationError(f"Could not create source target: {exc}") from exc
            row = connection.execute(
                "SELECT * FROM source_targets WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return self._source_target_from_row(row)

    def upsert_source_target(
        self, target: SourceTargetInput | Mapping[str, Any], *, source_id: int
    ) -> SourceTarget:
        target_input = self._coerce_source_target_input(target)
        self._validate_source_target_input(target_input)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            self._require_row(connection, "sources", source_id, "source")
            existing = connection.execute(
                "SELECT id FROM source_targets WHERE source_id = ? AND backend = ? AND target_key = ?",
                (source_id, target_input.backend, target_input.target_key),
            ).fetchone()
            if existing is None:
                cursor = connection.execute(
                    "INSERT INTO source_targets (source_id, backend, target_key, locator, priority, "
                    "enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (source_id, target_input.backend, target_input.target_key, target_input.locator,
                     target_input.priority, int(target_input.enabled), timestamp, timestamp),
                )
                target_id = cursor.lastrowid
            else:
                target_id = existing["id"]
                connection.execute(
                    "UPDATE source_targets SET locator = ?, priority = ?, enabled = ?, updated_at = ? "
                    "WHERE id = ?", (target_input.locator, target_input.priority,
                                      int(target_input.enabled), timestamp, target_id)
                )
            row = connection.execute(
                "SELECT * FROM source_targets WHERE id = ?", (target_id,)
            ).fetchone()
        return self._source_target_from_row(row)

    def find_source_target(
        self, source_id: int, backend: str, target_key: str = "default"
    ) -> SourceTarget | None:
        self._validate_nonempty(backend, "backend")
        self._validate_nonempty(target_key, "target_key")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM source_targets WHERE source_id = ? AND backend = ? AND target_key = ?",
                (source_id, backend, target_key),
            ).fetchone()
        return None if row is None else self._source_target_from_row(row)

    def get_source_target(self, target_id: int) -> SourceTarget:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM source_targets WHERE id = ?", (target_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog source target not found: {target_id}")
        return self._source_target_from_row(row)

    def list_source_targets(
        self, *, source_id: int | None = None, backend: str | None = None,
        target_key: str | None = None, enabled: bool | None = None,
    ) -> list[SourceTarget]:
        conditions: list[str] = []
        values: list[Any] = []
        if source_id is not None:
            conditions.append("source_id = ?")
            values.append(source_id)
        if backend is not None:
            self._validate_nonempty(backend, "backend")
            conditions.append("backend = ?")
            values.append(backend)
        if target_key is not None:
            self._validate_nonempty(target_key, "target_key")
            conditions.append("target_key = ?")
            values.append(target_key)
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise CatalogValidationError("enabled must be a boolean")
            conditions.append("enabled = ?")
            values.append(int(enabled))
        query = "SELECT * FROM source_targets"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(query, values).fetchall()
        return [self._source_target_from_row(row) for row in rows]

    # CrawlRun API -----------------------------------------------------

    def create_crawl_run(
        self,
        *,
        item_id: int,
        source_id: int,
        target_id: int,
        access_strategy: str,
        started_at: datetime | str | None = None,
    ) -> CrawlRun:
        self._validate_access_strategy(access_strategy)
        started = format_timestamp(started_at) or format_timestamp(now_jst())
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            self._require_row(connection, "items", item_id, "item")
            source = connection.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
            if source is None:
                raise CatalogNotFoundError(f"Catalog source not found: {source_id}")
            target = connection.execute(
                "SELECT * FROM source_targets WHERE id = ?", (target_id,)
            ).fetchone()
            if target is None:
                raise CatalogNotFoundError(f"Catalog source target not found: {target_id}")
            if source["item_id"] != item_id:
                raise CatalogValidationError("source.item_id does not match item_id")
            if target["source_id"] != source_id:
                raise CatalogValidationError("target.source_id does not match source_id")
            cursor = connection.execute(
                "INSERT INTO crawl_runs (item_id, source_id, target_id, site_snapshot, "
                "external_id_snapshot, backend_snapshot, target_key_snapshot, locator_snapshot, "
                "access_strategy, status, started_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)",
                (item_id, source_id, target_id, source["site"], source["external_id"],
                 target["backend"], target["target_key"], target["locator"], access_strategy,
                 started, timestamp, timestamp),
            )
            row = connection.execute("SELECT * FROM crawl_runs WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return self._crawl_run_from_row(row)

    def get_crawl_run(self, run_id: int) -> CrawlRun:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog crawl run not found: {run_id}")
        return self._crawl_run_from_row(row)

    def list_crawl_runs(
        self, *, item_id: int | None = None, source_id: int | None = None,
        target_id: int | None = None, status: str | None = None,
    ) -> list[CrawlRun]:
        if status is not None:
            self._validate_run_status(status)
        conditions: list[str] = []
        values: list[Any] = []
        for column, value in (("item_id", item_id), ("source_id", source_id), ("target_id", target_id),
                              ("status", status)):
            if value is not None:
                conditions.append(f"{column} = ?")
                values.append(value)
        query = "SELECT * FROM crawl_runs"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(query, values).fetchall()
        return [self._crawl_run_from_row(row) for row in rows]

    def mark_crawl_run_succeeded(
        self, run_id: int, *, page_count: int, stop_reason: str | None = None,
        finished_at: datetime | str | None = None,
    ) -> CrawlRun:
        self._validate_page_count(page_count, required=True)
        return self._finish_crawl_run(
            run_id, status="succeeded", page_count=page_count, stop_reason=stop_reason,
            finished_at=finished_at,
        )

    def mark_crawl_run_failed(
        self, run_id: int, *, error_type: str, error_message: str | None = None,
        page_count: int | None = None, stop_reason: str | None = None,
        finished_at: datetime | str | None = None,
    ) -> CrawlRun:
        self._validate_nonempty(error_type, "error_type")
        self._validate_page_count(page_count, required=False)
        return self._finish_crawl_run(
            run_id, status="failed", page_count=page_count, stop_reason=stop_reason,
            finished_at=finished_at, error_type=error_type, error_message=error_message,
        )

    def finalize_successful_crawl(
        self,
        run_id: int,
        *,
        artifact: ArtifactInput | Mapping[str, Any],
        page_count: int,
        stop_reason: str | None = None,
        finished_at: datetime | str | None = None,
    ) -> tuple[CrawlRun, Artifact, Item]:
        """Atomically persist the artifact, successful run, and completed item."""

        artifact_input = self._coerce_artifact_input(artifact)
        normalized_sha = self._validate_artifact_input(artifact_input)
        self._validate_page_count(page_count, required=True)
        completion = format_timestamp(finished_at) or format_timestamp(now_jst())
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            run = self._require_row(connection, "crawl_runs", run_id, "crawl run")
            if run["status"] != "running":
                raise CatalogValidationError(
                    f"CrawlRun {run_id} is terminal ({run['status']}) and cannot finalize"
                )
            self._require_row(connection, "items", run["item_id"], "item")
            cursor = connection.execute(
                "INSERT INTO artifacts (item_id, crawl_run_id, kind, format, sha256, byte_size, "
                "storage_backend, locator, state, last_verified_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run["item_id"],
                    run_id,
                    artifact_input.kind,
                    artifact_input.format,
                    normalized_sha,
                    artifact_input.byte_size,
                    artifact_input.storage_backend,
                    artifact_input.locator,
                    artifact_input.state,
                    completion,
                    timestamp,
                    timestamp,
                ),
            )
            artifact_row = connection.execute(
                "SELECT * FROM artifacts WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            connection.execute(
                "UPDATE crawl_runs SET status = 'succeeded', finished_at = ?, page_count = ?, "
                "stop_reason = ?, updated_at = ? WHERE id = ?",
                (completion, page_count, stop_reason, timestamp, run_id),
            )
            connection.execute(
                "UPDATE items SET status = 'completed', completed_at = ?, updated_at = ? "
                "WHERE id = ?",
                (completion, timestamp, run["item_id"]),
            )
            run_row = connection.execute(
                "SELECT * FROM crawl_runs WHERE id = ?", (run_id,)
            ).fetchone()
            item_row = connection.execute(
                "SELECT * FROM items WHERE id = ?", (run["item_id"],)
            ).fetchone()
        return (
            self._crawl_run_from_row(run_row),
            self._artifact_from_row(artifact_row),
            self._item_from_row(item_row),
        )

    # Artifact API -----------------------------------------------------

    def create_artifact(
        self,
        artifact: ArtifactInput | Mapping[str, Any] | None = None,
        *,
        item_id: int | None = None,
        crawl_run_id: int | None = None,
        **fields: Any,
    ) -> Artifact:
        artifact_input = self._coerce_artifact_input(artifact, fields)
        normalized_sha = self._validate_artifact_input(artifact_input)
        if item_id is None:
            raise CatalogValidationError("item_id is required")
        verified = format_timestamp(artifact_input.last_verified_at)
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            self._require_row(connection, "items", item_id, "item")
            if crawl_run_id is not None:
                run = connection.execute(
                    "SELECT item_id FROM crawl_runs WHERE id = ?", (crawl_run_id,)
                ).fetchone()
                if run is None:
                    raise CatalogNotFoundError(f"Catalog crawl run not found: {crawl_run_id}")
                if run["item_id"] != item_id:
                    raise CatalogValidationError("crawl_run.item_id does not match artifact item_id")
            cursor = connection.execute(
                "INSERT INTO artifacts (item_id, crawl_run_id, kind, format, sha256, byte_size, "
                "storage_backend, locator, state, last_verified_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (item_id, crawl_run_id, artifact_input.kind, artifact_input.format, normalized_sha,
                 artifact_input.byte_size, artifact_input.storage_backend, artifact_input.locator,
                 artifact_input.state, verified, timestamp, timestamp),
            )
            row = connection.execute("SELECT * FROM artifacts WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return self._artifact_from_row(row)

    def get_artifact(self, artifact_id: int) -> Artifact:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog artifact not found: {artifact_id}")
        return self._artifact_from_row(row)

    def list_artifacts(
        self, *, item_id: int | None = None, crawl_run_id: int | None = None,
        state: str | None = None,
    ) -> list[Artifact]:
        if state is not None:
            self._validate_artifact_state(state)
        conditions: list[str] = []
        values: list[Any] = []
        for column, value in (("item_id", item_id), ("crawl_run_id", crawl_run_id), ("state", state)):
            if value is not None:
                conditions.append(f"{column} = ?")
                values.append(value)
        query = "SELECT * FROM artifacts"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id"
        with self._connection() as connection:
            rows = connection.execute(query, values).fetchall()
        return [self._artifact_from_row(row) for row in rows]

    def update_artifact_storage(
        self,
        artifact_id: int,
        *,
        storage_backend: str | object = _UNSET,
        locator: str | None | object = _UNSET,
        state: str | object = _UNSET,
        last_verified_at: datetime | str | None | object = _UNSET,
    ) -> Artifact:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
            if row is None:
                raise CatalogNotFoundError(f"Catalog artifact not found: {artifact_id}")
            effective_backend = row["storage_backend"] if storage_backend is _UNSET else storage_backend
            effective_locator = row["locator"] if locator is _UNSET else locator
            effective_state = row["state"] if state is _UNSET else state
            self._validate_nonempty(effective_backend, "storage_backend")
            self._validate_artifact_state(effective_state)
            self._validate_locator(effective_locator, required=effective_state == "present")
            assignments: list[str] = []
            values: list[Any] = []
            if storage_backend is not _UNSET:
                assignments.append("storage_backend = ?")
                values.append(effective_backend)
            if locator is not _UNSET:
                assignments.append("locator = ?")
                values.append(effective_locator)
            if state is not _UNSET:
                assignments.append("state = ?")
                values.append(effective_state)
            if last_verified_at is not _UNSET:
                assignments.append("last_verified_at = ?")
                values.append(format_timestamp(last_verified_at))
            if assignments:
                assignments.append("updated_at = ?")
                values.extend([format_timestamp(now_jst()), artifact_id])
                connection.execute(
                    "UPDATE artifacts SET " + ", ".join(assignments) + " WHERE id = ?", values
                )
            updated = connection.execute("SELECT * FROM artifacts WHERE id = ?", (artifact_id,)).fetchone()
        return self._artifact_from_row(updated)

    def update_artifact_locators(
        self,
        assignments: Mapping[int, tuple[str | None, str]],
    ) -> tuple[Artifact, ...]:
        """Compare-and-set multiple Artifact locators in one transaction.

        Every Artifact and expected locator is validated before any UPDATE is
        issued.  Only ``locator`` and ``updated_at`` are changed.
        """

        if not isinstance(assignments, Mapping):
            raise CatalogValidationError("assignments must be a mapping")
        if not assignments:
            return ()

        normalized: list[tuple[int, str | None, str]] = []
        for artifact_id, assignment in assignments.items():
            if isinstance(artifact_id, bool) or not isinstance(artifact_id, int):
                raise CatalogValidationError("artifact_id must be an integer")
            if (
                not isinstance(assignment, tuple)
                or len(assignment) != 2
            ):
                raise CatalogValidationError(
                    "artifact locator assignment must be (expected_old_locator, new_locator)"
                )
            expected_old_locator, new_locator = assignment
            self._validate_locator(expected_old_locator, required=False)
            self._validate_locator(new_locator, required=True)
            normalized.append((artifact_id, expected_old_locator, new_locator))

        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows: list[sqlite3.Row] = []
            for artifact_id, expected_old_locator, _ in normalized:
                row = connection.execute(
                    "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
                ).fetchone()
                if row is None:
                    raise CatalogNotFoundError(f"Catalog artifact not found: {artifact_id}")
                if row["locator"] != expected_old_locator:
                    raise CatalogValidationError(
                        f"Artifact {artifact_id} locator changed from expected value"
                    )
                rows.append(row)

            for artifact_id, _, new_locator in normalized:
                connection.execute(
                    "UPDATE artifacts SET locator = ?, updated_at = ? WHERE id = ?",
                    (new_locator, timestamp, artifact_id),
                )

            updated_rows = [
                connection.execute(
                    "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
                ).fetchone()
                for artifact_id, _, _ in normalized
            ]
        return tuple(self._artifact_from_row(row) for row in updated_rows)

    def transition_archive_maintenance(
        self, *, item: Item, archive: Artifact, next_item: Item, next_archive: Artifact,
        latest_run_id: int, expected_archive_ids: list[int],
    ) -> None:
        """CAS the related Item and Artifact in one Catalog transaction."""
        if (
            item.id != next_item.id or item.work_id != next_item.work_id
            or archive.id != next_archive.id or archive.item_id != item.id
            or next_archive.item_id != item.id or next_archive.crawl_run_id != archive.crawl_run_id
        ):
            raise CatalogValidationError("Archive maintenance identity changed")
        self._validate_artifact_state(next_archive.state)
        self._validate_locator(next_archive.locator, required=next_archive.state == "present")
        with self._connection(initialize_schema=False) as connection:
            connection.execute("BEGIN IMMEDIATE")
            item_row = connection.execute("SELECT * FROM items WHERE id = ?", (item.id,)).fetchone()
            archive_row = connection.execute(
                "SELECT * FROM artifacts WHERE id = ?", (archive.id,),
            ).fetchone()
            latest = connection.execute(
                "SELECT max(id) FROM crawl_runs WHERE item_id = ? AND status = 'succeeded'", (item.id,),
            ).fetchone()
            archive_ids = [row[0] for row in connection.execute(
                "SELECT id FROM artifacts WHERE item_id = ? AND kind = 'archive' AND format = 'zip' ORDER BY id",
                (item.id,),
            )]
            if (
                item_row is None or self._item_from_row(item_row) != item
                or archive_row is None or self._artifact_from_row(archive_row) != archive
                or latest[0] != latest_run_id
                or archive_ids != expected_archive_ids
            ):
                raise CatalogValidationError("Archive maintenance input changed")
            if next_archive != archive:
                connection.execute(
                    "UPDATE artifacts SET locator = ?, state = ?, updated_at = ? WHERE id = ?",
                    (next_archive.locator, next_archive.state, next_archive.updated_at, archive.id),
                )
            if next_item != item:
                connection.execute(
                    "UPDATE items SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                    (next_item.status, next_item.completed_at, next_item.updated_at, item.id),
                )

    def adopt_archive_fingerprints(
        self, replacements: Mapping[Artifact, tuple[str, int]], *, verified_at: datetime,
    ) -> None:
        """Record explicitly approved bytes for current ZIPs in one transaction."""
        timestamp = format_timestamp(verified_at)
        with self._connection(initialize_schema=False) as connection:
            connection.execute("BEGIN IMMEDIATE")
            for archive, (sha256, size) in replacements.items():
                if (
                    (archive.kind, archive.format, archive.storage_backend, archive.state)
                    != ("archive", "zip", "filesystem", "present")
                    or not archive.locator or not _SHA256.fullmatch(sha256) or size <= 0
                ):
                    raise CatalogValidationError("Invalid archive adoption")
                row = connection.execute(
                    "SELECT a.* FROM artifacts a JOIN items i ON i.id = a.item_id "
                    "JOIN crawl_runs r ON r.id = a.crawl_run_id AND r.item_id = i.id "
                    "JOIN sources s ON s.id = r.source_id AND s.item_id = i.id "
                    "WHERE a.id = ? AND i.status = 'completed' AND s.acquisition_enabled = 1 "
                    "AND r.id = (SELECT max(id) FROM crawl_runs WHERE item_id = i.id AND status = 'succeeded') "
                    "AND (SELECT count(*) FROM artifacts WHERE crawl_run_id = r.id "
                    "AND kind = 'archive' AND format = 'zip') = 1",
                    (archive.id,),
                ).fetchone()
                if row is None or self._artifact_from_row(row) != archive:
                    raise CatalogValidationError(f"Archive {archive.id} changed since review")
                connection.execute(
                    "UPDATE artifacts SET sha256 = ?, byte_size = ?, last_verified_at = ?, updated_at = ? "
                    "WHERE id = ?",
                    (sha256.lower(), size, timestamp, timestamp, archive.id),
                )

    def latest_successful_run_id(self, item_id: int) -> int | None:
        with self._read_only_connection() as connection:
            return connection.execute(
                "SELECT max(id) FROM crawl_runs WHERE item_id = ? AND status = 'succeeded'", (item_id,),
            ).fetchone()[0]

    # Read helpers retained for callers that only inspect Catalog rows. ----

    def read_items_and_sources(self, *, site: str) -> tuple[list[Item], list[Source]]:
        self._validate_nonempty(site, "site")
        with self._read_only_connection() as connection:
            items = connection.execute("SELECT * FROM items ORDER BY id").fetchall()
            sources = connection.execute(
                "SELECT * FROM sources WHERE site = ? ORDER BY id", (site,)
            ).fetchall()
        return ([self._item_from_row(row) for row in items],
                [self._source_from_row(row) for row in sources])

    def read_items_sources_and_targets(
        self, *, site: str
    ) -> tuple[list[Item], list[Source], list[SourceTarget]]:
        self._validate_nonempty(site, "site")
        with self._read_only_connection() as connection:
            items = connection.execute("SELECT * FROM items ORDER BY id").fetchall()
            sources = connection.execute(
                "SELECT * FROM sources WHERE site = ? ORDER BY id", (site,)
            ).fetchall()
            targets = connection.execute(
                "SELECT st.* FROM source_targets st JOIN sources s ON s.id = st.source_id "
                "WHERE s.site = ? ORDER BY st.id", (site,)
            ).fetchall()
        return ([self._item_from_row(row) for row in items],
                [self._source_from_row(row) for row in sources],
                [self._source_target_from_row(row) for row in targets])

    def read_work_items_and_sources(self, work_id: int) -> tuple[list[Item], list[Source]]:
        """Read all sites/statuses of one Work for current archive validation."""

        with self._read_only_connection() as connection:
            # Membership and naming must use the same database snapshot.
            connection.execute("BEGIN")
            self._require_row(connection, "works", work_id, "work")
            items = connection.execute(
                "SELECT * FROM items WHERE work_id = ? ORDER BY id", (work_id,)
            ).fetchall()
            sources = connection.execute(
                "SELECT s.* FROM sources s JOIN items i ON i.id = s.item_id "
                "WHERE i.work_id = ? ORDER BY s.id", (work_id,)
            ).fetchall()
        return (
            [self._item_from_row(row) for row in items],
            [self._source_from_row(row) for row in sources],
        )

    def read_works_items_sources_and_targets(
        self, *, site: str | None = None
    ) -> tuple[list[Work], list[Item], list[Source], list[SourceTarget]]:
        """Read the Work-aware site snapshot used by the Batch Planner."""

        if site is not None:
            self._validate_nonempty(site, "site")
        with self._read_only_connection() as connection:
            works = connection.execute("SELECT * FROM works ORDER BY id").fetchall()
            items = connection.execute("SELECT * FROM items ORDER BY id").fetchall()
            if site is None:
                sources = connection.execute("SELECT * FROM sources ORDER BY id").fetchall()
                targets = connection.execute(
                    "SELECT st.* FROM source_targets st ORDER BY st.id"
                ).fetchall()
            else:
                sources = connection.execute(
                    "SELECT * FROM sources WHERE site = ? ORDER BY id", (site,)
                ).fetchall()
                targets = connection.execute(
                    "SELECT st.* FROM source_targets st JOIN sources s ON s.id = st.source_id "
                    "WHERE s.site = ? ORDER BY st.id", (site,)
                ).fetchall()
        return (
            [self._work_from_row(row) for row in works],
            [self._item_from_row(row) for row in items],
            [self._source_from_row(row) for row in sources],
            [self._source_target_from_row(row) for row in targets],
        )

    # Validation and conversion ---------------------------------------

    def _finish_crawl_run(self, run_id: int, *, status: str, page_count: int | None,
                          stop_reason: str | None, finished_at: datetime | str | None,
                          error_type: str | None = None,
                          error_message: str | None = None) -> CrawlRun:
        finished = format_timestamp(finished_at) or format_timestamp(now_jst())
        timestamp = format_timestamp(now_jst())
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise CatalogNotFoundError(f"Catalog crawl run not found: {run_id}")
            if row["status"] != "running":
                raise CatalogValidationError(
                    f"CrawlRun {run_id} is terminal ({row['status']}) and cannot transition"
                )
            connection.execute(
                "UPDATE crawl_runs SET status = ?, finished_at = ?, page_count = ?, stop_reason = ?, "
                "error_type = ?, error_message = ?, updated_at = ? WHERE id = ?",
                (status, finished, page_count, stop_reason, error_type, error_message, timestamp, run_id),
            )
            updated = connection.execute("SELECT * FROM crawl_runs WHERE id = ?", (run_id,)).fetchone()
        return self._crawl_run_from_row(updated)

    @staticmethod
    def _require_row(connection: sqlite3.Connection, table: str, row_id: int, label: str) -> sqlite3.Row:
        row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        if row is None:
            raise CatalogNotFoundError(f"Catalog {label} not found: {row_id}")
        return row

    @staticmethod
    def _mark_acquisition_scope_stale(
        connection: sqlite3.Connection, work_id: int
    ) -> None:
        """Retain last scope bindings so a stale marker cannot bootstrap silently."""

        connection.execute(
            "UPDATE acquisition_scope_sync SET status = 'stale' WHERE work_id = ?",
            (work_id,),
        )

    @staticmethod
    def _validate_nonempty(value: Any, field: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise CatalogValidationError(f"{field} must be a non-empty string")

    @staticmethod
    def _validate_optional_text(value: Any, field: str) -> None:
        if value is not None and not isinstance(value, str):
            raise CatalogValidationError(f"{field} must be a string or null")

    @classmethod
    def _validate_work_input(cls, work: WorkInput) -> None:
        cls._validate_nonempty(work.work_key, "work_key")
        cls._validate_nonempty(work.title, "title")
        for field, value in (("author", work.author), ("genre", work.genre)):
            if value is not None and not isinstance(value, str):
                raise CatalogValidationError(f"{field} must be a string or null")

    @staticmethod
    def _validate_status(value: Any) -> None:
        if value not in {"pending", "completed", "skipped", "external"}:
            raise CatalogValidationError(
                "status must be one of pending, completed, skipped, external"
            )

    @staticmethod
    def _validate_display_position(value: Any) -> None:
        if value is None:
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise CatalogValidationError("display_position must be an integer or null")
        if value < 1:
            raise CatalogValidationError("display_position must be >= 1")

    @staticmethod
    def _validate_access_mode(value: Any) -> None:
        if value not in {"owned", "free", "quota", "paid", "unknown"}:
            raise CatalogValidationError(
                "access_mode must be one of owned, free, quota, paid, unknown"
            )

    @classmethod
    def _validate_source_input(cls, source: SourceInput) -> None:
        cls._validate_nonempty(source.site, "site")
        cls._validate_nonempty(source.external_id, "external_id")
        cls._validate_access_mode(source.access_mode)
        if source.available is not None and not isinstance(source.available, bool):
            raise CatalogValidationError("available must be a boolean")
        for value in (source.free_until, source.access_checked_at, source.last_seen_at,
                      source.quota_started_at, source.access_granted_until, source.published_at):
            format_timestamp(value)
        cls._validate_display_position(source.display_position)

    @classmethod
    def _validate_source_target_input(cls, target: SourceTargetInput) -> None:
        cls._validate_nonempty(target.backend, "backend")
        cls._validate_nonempty(target.target_key, "target_key")
        cls._validate_nonempty(target.locator, "locator")
        if isinstance(target.priority, bool) or not isinstance(target.priority, int):
            raise CatalogValidationError("priority must be an integer")
        if target.priority < 0:
            raise CatalogValidationError("priority must be >= 0")
        if not isinstance(target.enabled, bool):
            raise CatalogValidationError("enabled must be a boolean")

    @classmethod
    def _validate_artifact_input(cls, artifact: ArtifactInput) -> str:
        cls._validate_nonempty(artifact.kind, "kind")
        cls._validate_nonempty(artifact.format, "format")
        cls._validate_nonempty(artifact.storage_backend, "storage_backend")
        if not isinstance(artifact.sha256, str) or not _SHA256.fullmatch(artifact.sha256):
            raise CatalogValidationError("sha256 must be exactly 64 hexadecimal characters")
        if isinstance(artifact.byte_size, bool) or not isinstance(artifact.byte_size, int):
            raise CatalogValidationError("byte_size must be an integer")
        if artifact.byte_size < 0:
            raise CatalogValidationError("byte_size must be >= 0")
        cls._validate_artifact_state(artifact.state)
        cls._validate_locator(artifact.locator, required=artifact.state == "present")
        return artifact.sha256.lower()

    @classmethod
    def _validate_locator(cls, locator: Any, *, required: bool) -> None:
        if locator is None:
            if required:
                raise CatalogValidationError("locator is required when state is present")
            return
        cls._validate_nonempty(locator, "locator")

    @staticmethod
    def _validate_artifact_state(value: Any) -> None:
        if value not in {"present", "missing", "deleted", "unknown"}:
            raise CatalogValidationError(
                "state must be one of present, missing, deleted, unknown"
            )

    @staticmethod
    def _validate_access_strategy(value: Any) -> None:
        if value not in {"auto", "direct", "quota"}:
            raise CatalogValidationError("access_strategy must be one of auto, direct, quota")

    @staticmethod
    def _validate_run_status(value: Any) -> None:
        if value not in {"running", "succeeded", "failed"}:
            raise CatalogValidationError("status must be one of running, succeeded, failed")

    @staticmethod
    def _validate_page_count(value: Any, *, required: bool) -> None:
        if value is None and not required:
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise CatalogValidationError("page_count must be an integer")
        if value < 0:
            raise CatalogValidationError("page_count must be >= 0")

    @staticmethod
    def _coerce_mapping(value: Any, cls: type, label: str, fields: Mapping[str, Any] | None = None):
        values: dict[str, Any] = {}
        if value is not None:
            if isinstance(value, cls):
                values.update({name: getattr(value, name) for name in cls.__dataclass_fields__})
            elif isinstance(value, Mapping):
                values.update(value)
            else:
                raise CatalogValidationError(f"{label} must be {cls.__name__} or a mapping")
        if fields:
            values.update(fields)
        allowed = set(cls.__dataclass_fields__)
        unknown = set(values) - allowed
        if unknown:
            raise CatalogValidationError(f"Unknown {label} field(s): {', '.join(sorted(unknown))}")
        try:
            return cls(**values)
        except TypeError as exc:
            raise CatalogValidationError(str(exc)) from exc

    @classmethod
    def _coerce_work_input(cls, work: WorkInput | Mapping[str, Any] | None,
                           fields: Mapping[str, Any] | None = None) -> WorkInput:
        return cls._coerce_mapping(work, WorkInput, "work", fields)

    @classmethod
    def _coerce_item_input(cls, item: ItemInput | Mapping[str, Any] | None,
                           fields: Mapping[str, Any] | None = None) -> ItemInput:
        return cls._coerce_mapping(item, ItemInput, "item", fields)

    @classmethod
    def _coerce_source_input(cls, source: SourceInput | Mapping[str, Any]) -> SourceInput:
        return cls._coerce_mapping(source, SourceInput, "source")

    @classmethod
    def _coerce_source_target_input(cls, target: SourceTargetInput | Mapping[str, Any]) -> SourceTargetInput:
        return cls._coerce_mapping(target, SourceTargetInput, "source target")

    @classmethod
    def _coerce_artifact_input(cls, artifact: ArtifactInput | Mapping[str, Any] | None,
                               fields: Mapping[str, Any] | None = None) -> ArtifactInput:
        return cls._coerce_mapping(artifact, ArtifactInput, "artifact", fields)

    @contextmanager
    def _connection(self, *, initialize_schema: bool = True):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            if initialize_schema:
                try:
                    schema.initialize(connection)
                except schema.SchemaError as exc:
                    raise self._schema_error(exc) from exc
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
        finally:
            connection.close()

    @contextmanager
    def _read_only_connection(self):
        if not self.path.exists() or not self.path.is_file():
            raise CatalogNotFoundError(f"Catalog database not found: {self.path}")
        try:
            with self.path.open("rb") as stream:
                header = stream.read(20)
        except OSError as exc:
            raise CatalogError(f"Could not inspect Catalog database '{self.path}': {exc}") from exc
        # SQLite's header records the rollback/WAL read and write versions at
        # bytes 18/19.  A WAL database can recreate -wal/-shm while a URI
        # mode=ro connection is opened, so sidecar existence alone is not a
        # sufficient no-write proof for preview/recovery reads.
        if (
            len(header) < 20
            or header[18] == 2
            or header[19] == 2
            or Path(str(self.path) + "-wal").exists()
            or Path(str(self.path) + "-shm").exists()
        ):
            raise CatalogError(f"Catalog database is in WAL mode: {self.path}")
        try:
            connection = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        except sqlite3.Error as exc:
            raise CatalogError(f"Could not open Catalog database '{self.path}': {exc}") from exc
        try:
            if schema.user_version(connection) == 0:
                tables = {
                    row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    )
                }
                if not tables:
                    raise CatalogError("Catalog schema is not initialized")
            try:
                schema.initialize(connection)
            except schema.SchemaError as exc:
                raise self._schema_error(exc) from exc
            yield connection
        except sqlite3.DatabaseError as exc:
            raise CatalogError(f"Could not read Catalog database '{self.path}': {exc}") from exc
        finally:
            connection.close()

    @staticmethod
    def _schema_error(exc: schema.SchemaError) -> CatalogError:
        if "Unsupported Catalog schema version" in str(exc):
            return UnsupportedSchemaVersionError(str(exc))
        return CatalogError(str(exc))

    @staticmethod
    def _work_from_row(row: sqlite3.Row) -> Work:
        return Work(**dict(row))

    @staticmethod
    def _item_from_row(row: sqlite3.Row) -> Item:
        return Item(**dict(row))

    @staticmethod
    def _source_from_row(row: sqlite3.Row) -> Source:
        values = dict(row)
        values["available"] = bool(values["available"])
        values["acquisition_enabled"] = bool(values["acquisition_enabled"])
        return Source(**values)

    @staticmethod
    def _quota_resource_state_from_row(row: sqlite3.Row) -> QuotaResourceState:
        return QuotaResourceState(**dict(row))

    @staticmethod
    def _source_target_from_row(row: sqlite3.Row) -> SourceTarget:
        values = dict(row)
        values["enabled"] = bool(values["enabled"])
        return SourceTarget(**values)

    @staticmethod
    def _crawl_run_from_row(row: sqlite3.Row) -> CrawlRun:
        return CrawlRun(**dict(row))

    @staticmethod
    def _artifact_from_row(row: sqlite3.Row) -> Artifact:
        return Artifact(**dict(row))

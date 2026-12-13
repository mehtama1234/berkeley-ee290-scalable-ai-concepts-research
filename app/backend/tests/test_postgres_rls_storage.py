"""Offline unit tests for PostgreSQL 16 RLS schema & pluggable storage adapter."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

import pytest

from app.backend.storage import (
    DEFAULT_SCHEMA_PATH,
    GENESIS_EVENT_SHA256,
    SET_TENANT_CONFIG_SQL,
    PostgresPoolConfig,
    PostgresRLSStorageAdapter,
    TenantStorageProtocol,
    compute_audit_event_sha256,
    load_rls_schema_sql,
    verify_rls_schema_invariants,
)


class FakePostgresRLSBackend:
    """In-memory DB-API 2.0 simulator enforcing PostgreSQL 16 RLS semantics."""

    def __init__(self) -> None:
        self.decision_records: dict[tuple[str, str], dict[str, Any]] = {}
        self.audit_events: list[dict[str, Any]] = []
        self.next_event_id: int = 1
        self.executed_transactions: list[list[tuple[str, tuple[Any, ...] | None]]] = []
        self.rollbacks: int = 0
        self.commits: int = 0
        self.fail_on_next_insert: bool = False

    def connect(self, config: PostgresPoolConfig) -> "_FakeConnection":
        return _FakeConnection(self, config)


class _FakeConnection:
    def __init__(self, backend: FakePostgresRLSBackend, config: PostgresPoolConfig) -> None:
        self.backend = backend
        self.config = config
        self.tx_tenant_id: str | None = None
        self.statements: list[tuple[str, tuple[Any, ...] | None]] = []
        self.closed = False

    def cursor(self) -> "_FakeCursor":
        return _FakeCursor(self)

    def commit(self) -> None:
        self.backend.commits += 1
        self.backend.executed_transactions.append(list(self.statements))
        self.tx_tenant_id = None

    def rollback(self) -> None:
        self.backend.rollbacks += 1
        self.backend.executed_transactions.append(list(self.statements))
        self.tx_tenant_id = None

    def close(self) -> None:
        self.closed = True


class _FakeCursor:
    def __init__(self, conn: _FakeConnection) -> None:
        self.conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def _require_rls_tenant(self, target_tenant: str | None = None) -> str:
        active = self.conn.tx_tenant_id
        if not active:
            raise PermissionError("RLS violation: app.tenant_id is unset")
        if target_tenant is not None and active != target_tenant:
            raise PermissionError(
                f"RLS violation: app.tenant_id={active!r} != {target_tenant!r}"
            )
        return active

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        normalized = " ".join(sql.split())
        self.conn.statements.append((normalized, params))
        self._rows = []

        if normalized == SET_TENANT_CONFIG_SQL:
            assert params is not None and len(params) == 1
            self.conn.tx_tenant_id = str(params[0])
            self._rows = [(self.conn.tx_tenant_id,)]
            return

        if normalized == "SELECT 1":
            self._rows = [(1,)]
            return

        if normalized.startswith("INSERT INTO aetherstack_decision_records"):
            assert params is not None
            tenant_id, record_id, payload_json, content_sha256, status, reviewer, claims = params
            self._require_rls_tenant(tenant_id)
            if self.conn.backend.fail_on_next_insert:
                self.conn.backend.fail_on_next_insert = False
                raise RuntimeError("simulated database write failure")
            if claims and not reviewer:
                raise ValueError("CHECK constraint failed: claims_allowed requires reviewed_by")
            created_at = datetime.now(timezone.utc).isoformat()
            rec = {
                "tenant_id": tenant_id,
                "record_id": record_id,
                "created_at": created_at,
                "payload_jsonb": json.loads(payload_json),
                "content_sha256": content_sha256,
                "evidence_status": status,
                "reviewed_by": reviewer,
                "claims_allowed": bool(claims),
            }
            self.conn.backend.decision_records[(tenant_id, record_id)] = rec
            self._rows = [
                (
                    tenant_id,
                    record_id,
                    created_at,
                    content_sha256,
                    status,
                    reviewer,
                    bool(claims),
                )
            ]
            return

        if "FROM aetherstack_decision_records WHERE tenant_id = %s AND record_id = %s" in normalized:
            assert params is not None
            tenant_id, record_id = params
            active = self.conn.tx_tenant_id
            if not active or active != tenant_id:
                self._rows = []
                return
            rec = self.conn.backend.decision_records.get((active, record_id))
            if rec is not None:
                self._rows = [
                    (
                        rec["tenant_id"],
                        rec["record_id"],
                        rec["created_at"],
                        rec["payload_jsonb"],
                        rec["content_sha256"],
                        rec["evidence_status"],
                        rec["reviewed_by"],
                        rec["claims_allowed"],
                    )
                ]
            return

        if "FROM aetherstack_decision_records WHERE tenant_id = %s ORDER BY" in normalized:
            assert params is not None
            tenant_id, limit, offset = params
            active = self.conn.tx_tenant_id
            if not active or active != tenant_id:
                self._rows = []
                return
            matching = [
                r
                for r in self.conn.backend.decision_records.values()
                if r["tenant_id"] == active
            ]
            matching.sort(key=lambda r: (r["created_at"], r["record_id"]))
            matching = list(reversed(matching))[offset : offset + limit]
            self._rows = [
                (
                    r["tenant_id"],
                    r["record_id"],
                    r["created_at"],
                    r["payload_jsonb"],
                    r["content_sha256"],
                    r["evidence_status"],
                    r["reviewed_by"],
                    r["claims_allowed"],
                )
                for r in matching
            ]
            return

        if "SELECT sequence_num, event_sha256 FROM aetherstack_audit_events" in normalized:
            assert params is not None
            tenant_id, record_id = params
            active = self.conn.tx_tenant_id
            if not active or active != tenant_id:
                self._rows = []
                return
            matching = [
                e
                for e in self.conn.backend.audit_events
                if e["tenant_id"] == active and e["record_id"] == record_id
            ]
            if matching:
                latest = max(matching, key=lambda e: e["sequence_num"])
                self._rows = [(latest["sequence_num"], latest["event_sha256"])]
            return

        if normalized.startswith("INSERT INTO aetherstack_audit_events"):
            assert params is not None
            (
                tenant_id,
                record_id,
                sequence_num,
                event_type,
                prev_sha,
                event_sha,
                details_json,
            ) = params
            self._require_rls_tenant(tenant_id)
            event_id = self.conn.backend.next_event_id
            self.conn.backend.next_event_id += 1
            created_at = datetime.now(timezone.utc).isoformat()
            ev = {
                "event_id": event_id,
                "tenant_id": tenant_id,
                "record_id": record_id,
                "sequence_num": int(sequence_num),
                "event_type": event_type,
                "prev_event_sha256": prev_sha,
                "event_sha256": event_sha,
                "details_jsonb": json.loads(details_json),
                "created_at": created_at,
            }
            self.conn.backend.audit_events.append(ev)
            self._rows = [
                (
                    ev["event_id"],
                    ev["tenant_id"],
                    ev["record_id"],
                    ev["sequence_num"],
                    ev["event_type"],
                    ev["prev_event_sha256"],
                    ev["event_sha256"],
                    ev["details_jsonb"],
                    ev["created_at"],
                )
            ]
            return

        if "FROM aetherstack_audit_events WHERE tenant_id = %s AND record_id = %s" in normalized:
            assert params is not None
            tenant_id, record_id, limit = params
            active = self.conn.tx_tenant_id
            if not active or active != tenant_id:
                self._rows = []
                return
            matching = [
                e
                for e in self.conn.backend.audit_events
                if e["tenant_id"] == active and e["record_id"] == record_id
            ]
            matching.sort(key=lambda e: (e["sequence_num"], e["event_id"]))
            self._rows = [
                (
                    e["event_id"],
                    e["tenant_id"],
                    e["record_id"],
                    e["sequence_num"],
                    e["event_type"],
                    e["prev_event_sha256"],
                    e["event_sha256"],
                    e["details_jsonb"],
                    e["created_at"],
                )
                for e in matching[:limit]
            ]
            return

        if "FROM aetherstack_audit_events WHERE tenant_id = %s ORDER BY" in normalized:
            assert params is not None
            tenant_id, limit = params
            active = self.conn.tx_tenant_id
            if not active or active != tenant_id:
                self._rows = []
                return
            matching = [
                e for e in self.conn.backend.audit_events if e["tenant_id"] == active
            ]
            matching.sort(key=lambda e: (e["created_at"], e["event_id"]))
            self._rows = [
                (
                    e["event_id"],
                    e["tenant_id"],
                    e["record_id"],
                    e["sequence_num"],
                    e["event_type"],
                    e["prev_event_sha256"],
                    e["event_sha256"],
                    e["details_jsonb"],
                    e["created_at"],
                )
                for e in matching[:limit]
            ]
            return

        raise AssertionError(f"Unexpected SQL in test simulator: {normalized}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def close(self) -> None:
        pass


# ============================================================================
# 1. Schema DDL Invariant Verification Tests
# ============================================================================


def test_rls_schema_ddl_passes_all_invariants() -> None:
    assert DEFAULT_SCHEMA_PATH.is_file()
    sql_text = load_rls_schema_sql()
    report = verify_rls_schema_invariants(sql_text)

    assert report["ok"] is True
    assert report["missing"] == []
    assert report["checks"]["enable_row_level_security"] is True
    assert report["checks"]["force_row_level_security"] is True
    assert report["checks"]["tenant_setting_fail_closed"] is True
    assert report["checks"]["audit_forbid_mutation_trigger"] is True
    assert report["checks"]["claims_allowed_review_gate"] is True


@pytest.mark.parametrize(
    ("remove_substring", "expected_missing"),
    [
        ("FORCE ROW LEVEL SECURITY", "force_row_level_security"),
        ("ENABLE ROW LEVEL SECURITY", "enable_row_level_security"),
        ("current_setting('app.tenant_id', true)", "tenant_setting_fail_closed"),
        ("BEFORE UPDATE OR DELETE", "audit_forbid_mutation_trigger"),
        ("aetherstack_private_evidence_meta", "table:aetherstack_private_evidence_meta"),
    ],
)
def test_rls_schema_verifier_catches_missing_invariants(
    remove_substring: str,
    expected_missing: str,
) -> None:
    sql_text = load_rls_schema_sql().replace(remove_substring, "-- REMOVED --")
    report = verify_rls_schema_invariants(sql_text)
    assert report["ok"] is False
    assert expected_missing in report["missing"]


# ============================================================================
# 2. PostgresPoolConfig Strict SSL & Bounds Validation Tests
# ============================================================================


def test_pool_config_defaults_and_ssl_production_validation() -> None:
    cfg = PostgresPoolConfig()
    assert cfg.sslmode == "require"
    assert cfg.production_mode is True
    dsn = cfg.to_dsn_params()
    assert dsn["sslmode"] == "require"
    assert "statement_timeout=5000" in dsn["options"]

    for strict_mode in ("require", "verify-ca", "verify-full"):
        assert PostgresPoolConfig(sslmode=strict_mode).sslmode == strict_mode


@pytest.mark.parametrize("insecure_sslmode", ["disable", "allow", "prefer"])
def test_pool_config_rejects_insecure_sslmode_in_production(insecure_sslmode: str) -> None:
    with pytest.raises(ValueError, match="forbidden in production_mode"):
        PostgresPoolConfig(sslmode=insecure_sslmode, production_mode=True)


def test_pool_config_allows_disable_only_outside_production() -> None:
    dev_cfg = PostgresPoolConfig(sslmode="disable", production_mode=False)
    assert dev_cfg.sslmode == "disable"
    assert dev_cfg.production_mode is False


def test_pool_config_rejects_invalid_bounds() -> None:
    with pytest.raises(ValueError, match="sslmode"):
        PostgresPoolConfig(sslmode="bogus")
    with pytest.raises(ValueError, match="port"):
        PostgresPoolConfig(port=0)
    with pytest.raises(ValueError, match="max_conn"):
        PostgresPoolConfig(min_conn=10, max_conn=5)
    with pytest.raises(ValueError, match="statement_timeout_ms"):
        PostgresPoolConfig(statement_timeout_ms=0)
    with pytest.raises(ValueError, match="pool_timeout_s"):
        PostgresPoolConfig(pool_timeout_s=-1.0)


# ============================================================================
# 3. PostgresRLSStorageAdapter Offline DB-API & RLS Enforcement Tests
# ============================================================================


def test_adapter_satisfies_protocol_and_always_sets_rls_tenant_first() -> None:
    backend = FakePostgresRLSBackend()
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)
    assert isinstance(adapter, TenantStorageProtocol)

    rec = adapter.insert_decision_record(
        "tenant-alpha",
        "rec-001",
        {"decision": "defer", "score": 0.42},
    )
    assert rec["status"] == "inserted"
    assert rec["rls_scope_applied"] is True
    assert rec["claims_allowed"] is False

    fetched = adapter.get_decision_record("tenant-alpha", "rec-001")
    assert fetched is not None
    assert fetched["content_sha256"] == rec["content_sha256"]

    listed = adapter.list_decision_records("tenant-alpha")
    assert len(listed) == 1

    ev = adapter.append_audit_event(
        "tenant-alpha",
        "rec-001",
        "decision.created",
        {"actor": "system"},
    )
    assert ev["sequence_num"] == 1

    events = adapter.list_audit_events("tenant-alpha", "rec-001")
    assert len(events) == 1

    health = adapter.health_check(tenant_id="tenant-alpha")
    assert health["ok"] is True
    assert health["rls_tenant_scoped"] is True

    # Every single transaction must begin with SELECT set_config('app.tenant_id', %s, true)
    assert len(backend.executed_transactions) == 6
    for tx_statements in backend.executed_transactions:
        first_sql, first_params = tx_statements[0]
        assert first_sql == SET_TENANT_CONFIG_SQL
        assert first_params == ("tenant-alpha",)


def test_cross_tenant_isolation_for_records_and_audit_events() -> None:
    backend = FakePostgresRLSBackend()
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)

    adapter.insert_decision_record("tenant-a", "shared-id", {"secret": "alpha-only"})
    adapter.append_audit_event("tenant-a", "shared-id", "created", {"note": "alpha"})

    # Tenant B cannot see Tenant A's record or audit events even with the same record_id
    assert adapter.get_decision_record("tenant-b", "shared-id") is None
    assert adapter.list_decision_records("tenant-b") == []
    assert adapter.list_audit_events("tenant-b") == []
    assert adapter.list_audit_events("tenant-b", "shared-id") == []

    # Tenant B can independently write under the same record_id without colliding
    rec_b = adapter.insert_decision_record("tenant-b", "shared-id", {"secret": "beta-only"})
    ev_b = adapter.append_audit_event("tenant-b", "shared-id", "created", {"note": "beta"})
    assert rec_b["tenant_id"] == "tenant-b"
    assert ev_b["sequence_num"] == 1
    assert ev_b["prev_event_sha256"] == GENESIS_EVENT_SHA256

    fetched_a = adapter.get_decision_record("tenant-a", "shared-id")
    fetched_b = adapter.get_decision_record("tenant-b", "shared-id")
    assert fetched_a is not None and fetched_a["payload"]["secret"] == "alpha-only"
    assert fetched_b is not None and fetched_b["payload"]["secret"] == "beta-only"


def test_append_only_audit_hash_chain_linkage() -> None:
    backend = FakePostgresRLSBackend()
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)

    e1 = adapter.append_audit_event("tenant-x", "rec-42", "draft_created", {"step": 1})
    e2 = adapter.append_audit_event("tenant-x", "rec-42", "evidence_pinned", {"step": 2})
    e3 = adapter.append_audit_event("tenant-x", "rec-42", "meaning_reviewed", {"step": 3})

    assert e1["sequence_num"] == 1
    assert e1["prev_event_sha256"] == GENESIS_EVENT_SHA256
    assert e1["event_sha256"] == compute_audit_event_sha256(
        tenant_id="tenant-x",
        record_id="rec-42",
        sequence_num=1,
        event_type="draft_created",
        prev_event_sha256=GENESIS_EVENT_SHA256,
        details={"step": 1},
    )

    assert e2["sequence_num"] == 2
    assert e2["prev_event_sha256"] == e1["event_sha256"]
    assert e2["event_sha256"] == compute_audit_event_sha256(
        tenant_id="tenant-x",
        record_id="rec-42",
        sequence_num=2,
        event_type="evidence_pinned",
        prev_event_sha256=e1["event_sha256"],
        details={"step": 2},
    )

    assert e3["sequence_num"] == 3
    assert e3["prev_event_sha256"] == e2["event_sha256"]
    assert e3["event_sha256"] != e2["event_sha256"]

    chain = adapter.list_audit_events("tenant-x", "rec-42")
    assert [e["sequence_num"] for e in chain] == [1, 2, 3]
    assert chain[1]["prev_event_sha256"] == chain[0]["event_sha256"]
    assert chain[2]["prev_event_sha256"] == chain[1]["event_sha256"]


@pytest.mark.parametrize("bad_tenant", ["", "   ", "\t\n", "tenant\nnewline", None])
def test_rejects_empty_or_invalid_tenant_ids(bad_tenant: Any) -> None:
    backend = FakePostgresRLSBackend()
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)

    with pytest.raises(ValueError, match="tenant_id"):
        adapter.insert_decision_record(bad_tenant, "rec-1", {"k": "v"})
    with pytest.raises(ValueError, match="tenant_id"):
        adapter.get_decision_record(bad_tenant, "rec-1")
    with pytest.raises(ValueError, match="tenant_id"):
        adapter.list_decision_records(bad_tenant)
    with pytest.raises(ValueError, match="tenant_id"):
        adapter.append_audit_event(bad_tenant, "rec-1", "evt")
    with pytest.raises(ValueError, match="tenant_id"):
        adapter.list_audit_events(bad_tenant)

    # No DB transaction should have been opened for rejected inputs
    assert backend.executed_transactions == []


def test_claims_allowed_requires_reviewer_and_false_gate_invariants() -> None:
    backend = FakePostgresRLSBackend()
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)

    with pytest.raises(ValueError, match="reviewed_by"):
        adapter.insert_decision_record(
            "tenant-g",
            "rec-bad",
            {"claim": "unreviewed"},
            claims_allowed=True,
            reviewed_by=None,
        )

    # Default false-gate invariants: external_postgres_verified & production_authorized are False
    rec = adapter.insert_decision_record("tenant-g", "rec-ok", {"claim": "draft"})
    assert rec["external_postgres_verified"] is False
    assert rec["production_authorized"] is False

    health = adapter.health_check()
    assert health["ok"] is True
    assert health["external_postgres_verified"] is False
    assert health["production_authorized"] is False

    # Passing True without an external_attestation_ref MUST remain False (fail-closed)
    unattested = PostgresRLSStorageAdapter(
        PostgresPoolConfig(),
        backend.connect,
        external_postgres_verified=True,
        production_authorized=True,
        external_attestation_ref=None,
    )
    unattested_health = unattested.health_check()
    assert unattested_health["external_postgres_verified"] is False
    assert unattested_health["production_authorized"] is False

    # Only when explicitly backed by a non-empty external_attestation_ref do gates open
    attested = PostgresRLSStorageAdapter(
        PostgresPoolConfig(),
        backend.connect,
        external_postgres_verified=True,
        production_authorized=True,
        external_attestation_ref="attestation:pg16-staging-2026-12-13",
    )
    attested_health = attested.health_check()
    assert attested_health["external_postgres_verified"] is True
    assert attested_health["production_authorized"] is True
    assert attested_health["external_attestation_ref"] == "attestation:pg16-staging-2026-12-13"


def test_transaction_rolls_back_on_db_error() -> None:
    backend = FakePostgresRLSBackend()
    backend.fail_on_next_insert = True
    adapter = PostgresRLSStorageAdapter(PostgresPoolConfig(), backend.connect)

    with pytest.raises(RuntimeError, match="simulated database write failure"):
        adapter.insert_decision_record("tenant-err", "rec-fail", {"a": 1})

    assert backend.rollbacks == 1
    assert backend.commits == 0

"""PostgreSQL 16 Row-Level Security (RLS) pluggable storage adapter layer.

Stdlib-only implementation with injectable DB-API 2.0 connection factory so
multi-tenant RLS scoping, fail-closed validation, and append-only audit hash
chains are 100% unit-testable offline without a live PostgreSQL server.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Callable, Iterator, Protocol, runtime_checkable


GENESIS_EVENT_SHA256 = "0" * 64
VALID_SSLMODES = frozenset(
    {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}
)
PRODUCTION_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})
REQUIRED_SCHEMA_TABLES = (
    "aetherstack_decision_records",
    "aetherstack_audit_events",
    "aetherstack_private_evidence_meta",
)
DEFAULT_SCHEMA_PATH = (
    Path(__file__).resolve().parents[3]
    / "deploy"
    / "db"
    / "001_aetherstack_rls_schema.sql"
)

SET_TENANT_CONFIG_SQL = "SELECT set_config('app.tenant_id', %s, true)"

INSERT_DECISION_RECORD_SQL = """
INSERT INTO aetherstack_decision_records (
    tenant_id,
    record_id,
    payload_jsonb,
    content_sha256,
    evidence_status,
    reviewed_by,
    claims_allowed
)
VALUES (%s, %s, %s::jsonb, %s, %s, %s, %s)
RETURNING tenant_id, record_id, created_at, content_sha256,
          evidence_status, reviewed_by, claims_allowed
""".strip()

GET_DECISION_RECORD_SQL = """
SELECT tenant_id, record_id, created_at, payload_jsonb, content_sha256,
       evidence_status, reviewed_by, claims_allowed
FROM aetherstack_decision_records
WHERE tenant_id = %s AND record_id = %s
""".strip()

LIST_DECISION_RECORDS_SQL = """
SELECT tenant_id, record_id, created_at, payload_jsonb, content_sha256,
       evidence_status, reviewed_by, claims_allowed
FROM aetherstack_decision_records
WHERE tenant_id = %s
ORDER BY created_at DESC, record_id ASC
LIMIT %s OFFSET %s
""".strip()

SELECT_LATEST_AUDIT_EVENT_SQL = """
SELECT sequence_num, event_sha256
FROM aetherstack_audit_events
WHERE tenant_id = %s AND record_id = %s
ORDER BY sequence_num DESC
LIMIT 1
""".strip()

INSERT_AUDIT_EVENT_SQL = """
INSERT INTO aetherstack_audit_events (
    tenant_id,
    record_id,
    sequence_num,
    event_type,
    prev_event_sha256,
    event_sha256,
    details_jsonb
)
VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
RETURNING event_id, tenant_id, record_id, sequence_num, event_type,
          prev_event_sha256, event_sha256, details_jsonb, created_at
""".strip()

LIST_AUDIT_EVENTS_BY_RECORD_SQL = """
SELECT event_id, tenant_id, record_id, sequence_num, event_type,
       prev_event_sha256, event_sha256, details_jsonb, created_at
FROM aetherstack_audit_events
WHERE tenant_id = %s AND record_id = %s
ORDER BY sequence_num ASC, event_id ASC
LIMIT %s
""".strip()

LIST_AUDIT_EVENTS_ALL_SQL = """
SELECT event_id, tenant_id, record_id, sequence_num, event_type,
       prev_event_sha256, event_sha256, details_jsonb, created_at
FROM aetherstack_audit_events
WHERE tenant_id = %s
ORDER BY created_at ASC, event_id ASC
LIMIT %s
""".strip()

HEALTH_CHECK_SQL = "SELECT 1"


def _canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_non_empty_identifier(value: Any, field_name: str) -> str:
    """Validate that an identifier is a non-empty, non-whitespace string."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a non-empty string")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace")
    if any(ord(ch) < 32 for ch in stripped):
        raise ValueError(f"{field_name} must not contain control characters")
    return stripped


def compute_audit_event_sha256(
    *,
    tenant_id: str,
    record_id: str,
    sequence_num: int,
    event_type: str,
    prev_event_sha256: str,
    details: dict[str, Any],
) -> str:
    """Deterministically hash an audit event linked to its predecessor."""
    envelope = {
        "tenant_id": tenant_id,
        "record_id": record_id,
        "sequence_num": sequence_num,
        "event_type": event_type,
        "prev_event_sha256": prev_event_sha256,
        "details": details,
    }
    return _sha256_hex(_canonical_json(envelope))


@runtime_checkable
class TenantStorageProtocol(Protocol):
    """Pluggable tenant-scoped storage contract for AetherStack replicas."""

    def insert_decision_record(
        self,
        tenant_id: str,
        record_id: str,
        payload: dict[str, Any],
        *,
        evidence_status: str = "draft_awaiting_meaning_review",
        claims_allowed: bool = False,
        reviewed_by: str | None = None,
    ) -> dict[str, Any]: ...

    def get_decision_record(
        self,
        tenant_id: str,
        record_id: str,
    ) -> dict[str, Any] | None: ...

    def list_decision_records(
        self,
        tenant_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]: ...

    def append_audit_event(
        self,
        tenant_id: str,
        record_id: str,
        event_type: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...

    def list_audit_events(
        self,
        tenant_id: str,
        record_id: str | None = None,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]]: ...

    def health_check(
        self,
        tenant_id: str | None = None,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True)
class PostgresPoolConfig:
    """Validated PostgreSQL 16 connection pool configuration."""

    host: str = "127.0.0.1"
    port: int = 5432
    dbname: str = "aetherstack"
    user: str = "aetherstack_app"
    sslmode: str = "require"
    min_conn: int = 2
    max_conn: int = 20
    statement_timeout_ms: int = 5000
    pool_timeout_s: float = 5.0
    production_mode: bool = True

    def __post_init__(self) -> None:
        validate_non_empty_identifier(self.host, "host")
        validate_non_empty_identifier(self.dbname, "dbname")
        validate_non_empty_identifier(self.user, "user")

        if not isinstance(self.port, int) or not (1 <= self.port <= 65535):
            raise ValueError("port must be an integer between 1 and 65535")

        if self.sslmode not in VALID_SSLMODES:
            raise ValueError(
                f"sslmode must be one of {sorted(VALID_SSLMODES)}, got {self.sslmode!r}"
            )
        if self.production_mode and self.sslmode not in PRODUCTION_SSLMODES:
            raise ValueError(
                f"sslmode={self.sslmode!r} is forbidden in production_mode; "
                f"must be one of {sorted(PRODUCTION_SSLMODES)}"
            )

        if not isinstance(self.min_conn, int) or self.min_conn < 1:
            raise ValueError("min_conn must be an integer >= 1")
        if not isinstance(self.max_conn, int) or self.max_conn < self.min_conn:
            raise ValueError("max_conn must be an integer >= min_conn")
        if not isinstance(self.statement_timeout_ms, int) or self.statement_timeout_ms <= 0:
            raise ValueError("statement_timeout_ms must be a positive integer")
        if self.pool_timeout_s <= 0:
            raise ValueError("pool_timeout_s must be > 0")

    def to_dsn_params(self) -> dict[str, Any]:
        """Return non-secret connection parameters suitable for DB-API factories."""
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.dbname,
            "user": self.user,
            "sslmode": self.sslmode,
            "options": f"-c statement_timeout={self.statement_timeout_ms}",
        }


class PostgresRLSStorageAdapter:
    """PostgreSQL 16 Row-Level Security storage adapter with DB-API injection."""

    def __init__(
        self,
        config: PostgresPoolConfig,
        connection_factory: Callable[[PostgresPoolConfig], Any],
        *,
        external_postgres_verified: bool = False,
        production_authorized: bool = False,
        external_attestation_ref: str | None = None,
    ) -> None:
        if not isinstance(config, PostgresPoolConfig):
            raise TypeError("config must be a PostgresPoolConfig instance")
        if not callable(connection_factory):
            raise TypeError("connection_factory must be callable")

        self.config = config
        self._connection_factory = connection_factory

        has_attestation = bool(
            isinstance(external_attestation_ref, str)
            and external_attestation_ref.strip()
        )
        self._external_attestation_ref = (
            external_attestation_ref.strip() if has_attestation else None
        )
        self._external_postgres_verified = bool(
            external_postgres_verified and has_attestation
        )
        self._production_authorized = bool(
            production_authorized
            and self._external_postgres_verified
            and has_attestation
        )

    def _gate_flags(self) -> dict[str, Any]:
        return {
            "external_postgres_verified": self._external_postgres_verified,
            "production_authorized": self._production_authorized,
            "external_attestation_ref": self._external_attestation_ref,
        }

    @contextmanager
    def _tenant_transaction(self, tenant_id: str) -> Iterator[Any]:
        """Open a DB-API transaction and bind transaction-local app.tenant_id."""
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        conn = self._connection_factory(self.config)
        cursor = conn.cursor()
        try:
            cursor.execute(SET_TENANT_CONFIG_SQL, (clean_tenant,))
            yield cursor
            conn.commit()
        except Exception:
            rollback = getattr(conn, "rollback", None)
            if callable(rollback):
                rollback()
            raise
        finally:
            close_cur = getattr(cursor, "close", None)
            if callable(close_cur):
                close_cur()
            close_conn = getattr(conn, "close", None)
            if callable(close_conn):
                close_conn()

    @staticmethod
    def _decode_json_field(value: Any) -> Any:
        if isinstance(value, str):
            return json.loads(value)
        return value

    def _row_to_decision_record(self, row: Any) -> dict[str, Any]:
        if isinstance(row, dict):
            return {
                "tenant_id": row["tenant_id"],
                "record_id": row["record_id"],
                "created_at": row.get("created_at"),
                "payload": self._decode_json_field(
                    row.get("payload_jsonb", row.get("payload"))
                ),
                "content_sha256": row["content_sha256"],
                "evidence_status": row["evidence_status"],
                "reviewed_by": row.get("reviewed_by"),
                "claims_allowed": bool(row["claims_allowed"]),
                **self._gate_flags(),
            }
        return {
            "tenant_id": row[0],
            "record_id": row[1],
            "created_at": row[2],
            "payload": self._decode_json_field(row[3]),
            "content_sha256": row[4],
            "evidence_status": row[5],
            "reviewed_by": row[6],
            "claims_allowed": bool(row[7]),
            **self._gate_flags(),
        }

    def _row_to_audit_event(self, row: Any) -> dict[str, Any]:
        if isinstance(row, dict):
            return {
                "event_id": row.get("event_id"),
                "tenant_id": row["tenant_id"],
                "record_id": row["record_id"],
                "sequence_num": int(row["sequence_num"]),
                "event_type": row["event_type"],
                "prev_event_sha256": row["prev_event_sha256"],
                "event_sha256": row["event_sha256"],
                "details": self._decode_json_field(
                    row.get("details_jsonb", row.get("details", {}))
                ),
                "created_at": row.get("created_at"),
                **self._gate_flags(),
            }
        return {
            "event_id": row[0],
            "tenant_id": row[1],
            "record_id": row[2],
            "sequence_num": int(row[3]),
            "event_type": row[4],
            "prev_event_sha256": row[5],
            "event_sha256": row[6],
            "details": self._decode_json_field(row[7]),
            "created_at": row[8],
            **self._gate_flags(),
        }

    def insert_decision_record(
        self,
        tenant_id: str,
        record_id: str,
        payload: dict[str, Any],
        *,
        evidence_status: str = "draft_awaiting_meaning_review",
        claims_allowed: bool = False,
        reviewed_by: str | None = None,
    ) -> dict[str, Any]:
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        clean_record = validate_non_empty_identifier(record_id, "record_id")
        clean_status = validate_non_empty_identifier(evidence_status, "evidence_status")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON-serializable dict")

        clean_reviewer = (
            validate_non_empty_identifier(reviewed_by, "reviewed_by")
            if reviewed_by is not None
            else None
        )
        if claims_allowed and clean_reviewer is None:
            raise ValueError(
                "claims_allowed=True requires a non-empty reviewed_by reviewer"
            )

        payload_json = _canonical_json(payload)
        content_sha256 = _sha256_hex(payload_json)

        with self._tenant_transaction(clean_tenant) as cursor:
            cursor.execute(
                INSERT_DECISION_RECORD_SQL,
                (
                    clean_tenant,
                    clean_record,
                    payload_json,
                    content_sha256,
                    clean_status,
                    clean_reviewer,
                    bool(claims_allowed),
                ),
            )
            inserted = cursor.fetchone()

        created_at = None
        if inserted is not None:
            created_at = (
                inserted.get("created_at")
                if isinstance(inserted, dict)
                else inserted[2]
            )

        return {
            "status": "inserted",
            "tenant_id": clean_tenant,
            "record_id": clean_record,
            "created_at": created_at,
            "payload": payload,
            "content_sha256": content_sha256,
            "evidence_status": clean_status,
            "reviewed_by": clean_reviewer,
            "claims_allowed": bool(claims_allowed),
            "rls_scope_applied": True,
            **self._gate_flags(),
        }

    def get_decision_record(
        self,
        tenant_id: str,
        record_id: str,
    ) -> dict[str, Any] | None:
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        clean_record = validate_non_empty_identifier(record_id, "record_id")

        with self._tenant_transaction(clean_tenant) as cursor:
            cursor.execute(GET_DECISION_RECORD_SQL, (clean_tenant, clean_record))
            row = cursor.fetchone()

        if row is None:
            return None
        return self._row_to_decision_record(row)

    def list_decision_records(
        self,
        tenant_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be an integer >= 1")
        if not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be an integer >= 0")

        with self._tenant_transaction(clean_tenant) as cursor:
            cursor.execute(
                LIST_DECISION_RECORDS_SQL,
                (clean_tenant, limit, offset),
            )
            rows = cursor.fetchall()

        return [self._row_to_decision_record(row) for row in rows]

    def append_audit_event(
        self,
        tenant_id: str,
        record_id: str,
        event_type: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        clean_record = validate_non_empty_identifier(record_id, "record_id")
        clean_event_type = validate_non_empty_identifier(event_type, "event_type")
        event_details = {} if details is None else details
        if not isinstance(event_details, dict):
            raise ValueError("details must be a dict or None")

        details_json = _canonical_json(event_details)

        with self._tenant_transaction(clean_tenant) as cursor:
            cursor.execute(
                SELECT_LATEST_AUDIT_EVENT_SQL,
                (clean_tenant, clean_record),
            )
            latest = cursor.fetchone()
            if latest is None:
                sequence_num = 1
                prev_event_sha256 = GENESIS_EVENT_SHA256
            elif isinstance(latest, dict):
                sequence_num = int(latest["sequence_num"]) + 1
                prev_event_sha256 = str(latest["event_sha256"])
            else:
                sequence_num = int(latest[0]) + 1
                prev_event_sha256 = str(latest[1])

            event_sha256 = compute_audit_event_sha256(
                tenant_id=clean_tenant,
                record_id=clean_record,
                sequence_num=sequence_num,
                event_type=clean_event_type,
                prev_event_sha256=prev_event_sha256,
                details=event_details,
            )

            cursor.execute(
                INSERT_AUDIT_EVENT_SQL,
                (
                    clean_tenant,
                    clean_record,
                    sequence_num,
                    clean_event_type,
                    prev_event_sha256,
                    event_sha256,
                    details_json,
                ),
            )
            inserted = cursor.fetchone()

        if inserted is not None:
            result = self._row_to_audit_event(inserted)
            result["status"] = "appended"
            result["rls_scope_applied"] = True
            return result

        return {
            "status": "appended",
            "event_id": None,
            "tenant_id": clean_tenant,
            "record_id": clean_record,
            "sequence_num": sequence_num,
            "event_type": clean_event_type,
            "prev_event_sha256": prev_event_sha256,
            "event_sha256": event_sha256,
            "details": event_details,
            "created_at": None,
            "rls_scope_applied": True,
            **self._gate_flags(),
        }

    def list_audit_events(
        self,
        tenant_id: str,
        record_id: str | None = None,
        *,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be an integer >= 1")

        with self._tenant_transaction(clean_tenant) as cursor:
            if record_id is not None:
                clean_record = validate_non_empty_identifier(record_id, "record_id")
                cursor.execute(
                    LIST_AUDIT_EVENTS_BY_RECORD_SQL,
                    (clean_tenant, clean_record, limit),
                )
            else:
                cursor.execute(
                    LIST_AUDIT_EVENTS_ALL_SQL,
                    (clean_tenant, limit),
                )
            rows = cursor.fetchall()

        return [self._row_to_audit_event(row) for row in rows]

    def health_check(
        self,
        tenant_id: str | None = None,
    ) -> dict[str, Any]:
        if tenant_id is not None:
            clean_tenant = validate_non_empty_identifier(tenant_id, "tenant_id")
            with self._tenant_transaction(clean_tenant) as cursor:
                cursor.execute(HEALTH_CHECK_SQL)
                probe = cursor.fetchone()
            rls_scoped = True
        else:
            conn = self._connection_factory(self.config)
            cursor = conn.cursor()
            try:
                cursor.execute(HEALTH_CHECK_SQL)
                probe = cursor.fetchone()
                conn.commit()
            finally:
                close_cur = getattr(cursor, "close", None)
                if callable(close_cur):
                    close_cur()
                close_conn = getattr(conn, "close", None)
                if callable(close_conn):
                    close_conn()
            rls_scoped = False

        probe_ok = probe is not None and (
            probe == (1,) or probe == [1] or (isinstance(probe, dict) and 1 in probe.values())
        )
        return {
            "ok": bool(probe_ok),
            "adapter": "postgres_rls",
            "host": self.config.host,
            "port": self.config.port,
            "dbname": self.config.dbname,
            "sslmode": self.config.sslmode,
            "rls_tenant_scoped": rls_scoped,
            **self._gate_flags(),
        }


def load_rls_schema_sql(schema_path: Path | str | None = None) -> str:
    """Load the PostgreSQL 16 RLS schema DDL from disk."""
    target = DEFAULT_SCHEMA_PATH if schema_path is None else Path(schema_path)
    return target.read_text(encoding="utf-8")


def verify_rls_schema_invariants(sql_text: str) -> dict[str, Any]:
    """Statically verify required PostgreSQL 16 RLS and append-only DDL invariants."""
    if not isinstance(sql_text, str) or not sql_text.strip():
        raise ValueError("sql_text must be a non-empty string")

    checks: dict[str, bool] = {}

    for table in REQUIRED_SCHEMA_TABLES:
        checks[f"table:{table}"] = bool(
            re.search(
                rf"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?{re.escape(table)}\b",
                sql_text,
                re.IGNORECASE,
            )
        )
        checks[f"enable_rls:{table}"] = bool(
            re.search(
                rf"\bALTER\s+TABLE\s+{re.escape(table)}\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY\b",
                sql_text,
                re.IGNORECASE,
            )
        )
        checks[f"force_rls:{table}"] = bool(
            re.search(
                rf"\bALTER\s+TABLE\s+{re.escape(table)}\s+FORCE\s+ROW\s+LEVEL\s+SECURITY\b",
                sql_text,
                re.IGNORECASE,
            )
        )

    checks["enable_row_level_security"] = all(
        checks[f"enable_rls:{t}"] for t in REQUIRED_SCHEMA_TABLES
    )
    checks["force_row_level_security"] = all(
        checks[f"force_rls:{t}"] for t in REQUIRED_SCHEMA_TABLES
    )
    checks["tenant_setting_fail_closed"] = (
        "current_setting('app.tenant_id', true)" in sql_text
        and "NULLIF(current_setting('app.tenant_id', true), '')" in sql_text
    )
    checks["audit_forbid_mutation_trigger"] = bool(
        re.search(
            r"\bBEFORE\s+UPDATE\s+OR\s+DELETE\s+ON\s+aetherstack_audit_events\b",
            sql_text,
            re.IGNORECASE,
        )
    ) and bool(
        re.search(
            r"\bEXECUTE\s+FUNCTION\s+aetherstack_forbid_audit_mutation\s*\(\s*\)",
            sql_text,
            re.IGNORECASE,
        )
    )
    checks["claims_allowed_review_gate"] = bool(
        re.search(
            r"claims_allowed\s+BOOLEAN\s+NOT\s+NULL\s+DEFAULT\s+FALSE\s+"
            r"CHECK\s*\(\s*claims_allowed\s*=\s*FALSE\s+OR\s+reviewed_by\s+IS\s+NOT\s+NULL\s*\)",
            sql_text,
            re.IGNORECASE,
        )
    )

    missing = [name for name, passed in checks.items() if not passed]
    return {
        "ok": len(missing) == 0,
        "checks": checks,
        "missing": missing,
        "required_tables": list(REQUIRED_SCHEMA_TABLES),
    }

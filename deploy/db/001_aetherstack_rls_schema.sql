-- AetherStack Wave 5 Slice 2: Multi-Replica PostgreSQL 16 Row-Level Security (RLS) Schema
-- Enforces fail-closed tenant isolation, claims_allowed review gate, and append-only audit log.

BEGIN;

-- ============================================================================
-- 1. Core Multi-Tenant Tables
-- ============================================================================

CREATE TABLE IF NOT EXISTS aetherstack_decision_records (
    tenant_id TEXT NOT NULL CHECK (btrim(tenant_id) <> ''),
    record_id TEXT NOT NULL CHECK (btrim(record_id) <> ''),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    payload_jsonb JSONB NOT NULL,
    content_sha256 TEXT NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    evidence_status TEXT NOT NULL DEFAULT 'draft_awaiting_meaning_review'
        CHECK (btrim(evidence_status) <> ''),
    reviewed_by TEXT,
    claims_allowed BOOLEAN NOT NULL DEFAULT FALSE
        CHECK (claims_allowed = FALSE OR reviewed_by IS NOT NULL),
    PRIMARY KEY (tenant_id, record_id)
);

CREATE TABLE IF NOT EXISTS aetherstack_audit_events (
    event_id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL CHECK (btrim(tenant_id) <> ''),
    record_id TEXT NOT NULL CHECK (btrim(record_id) <> ''),
    sequence_num BIGINT NOT NULL CHECK (sequence_num >= 1),
    event_type TEXT NOT NULL CHECK (btrim(event_type) <> ''),
    prev_event_sha256 TEXT NOT NULL CHECK (prev_event_sha256 ~ '^[0-9a-f]{64}$'),
    event_sha256 TEXT NOT NULL CHECK (event_sha256 ~ '^[0-9a-f]{64}$'),
    details_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, record_id, sequence_num),
    UNIQUE (tenant_id, event_sha256)
);

CREATE TABLE IF NOT EXISTS aetherstack_private_evidence_meta (
    tenant_id TEXT NOT NULL CHECK (btrim(tenant_id) <> ''),
    evidence_id TEXT NOT NULL CHECK (btrim(evidence_id) <> ''),
    bundle_sha256 TEXT NOT NULL CHECK (bundle_sha256 ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ,
    PRIMARY KEY (tenant_id, evidence_id)
);

-- ============================================================================
-- 2. Composite Tenant-Scoped Indexes for Scalable Multi-Tenant Queries
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_aetherstack_decision_records_tenant_created
    ON aetherstack_decision_records (tenant_id, created_at DESC, record_id);

CREATE INDEX IF NOT EXISTS idx_aetherstack_decision_records_tenant_status
    ON aetherstack_decision_records (tenant_id, evidence_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_aetherstack_audit_events_tenant_record_seq
    ON aetherstack_audit_events (tenant_id, record_id, sequence_num ASC);

CREATE INDEX IF NOT EXISTS idx_aetherstack_audit_events_tenant_created
    ON aetherstack_audit_events (tenant_id, created_at DESC, event_id DESC);

CREATE INDEX IF NOT EXISTS idx_aetherstack_private_evidence_meta_tenant_created
    ON aetherstack_private_evidence_meta (tenant_id, created_at DESC, evidence_id);

CREATE INDEX IF NOT EXISTS idx_aetherstack_private_evidence_meta_tenant_active
    ON aetherstack_private_evidence_meta (tenant_id, evidence_id)
    WHERE deleted_at IS NULL;

-- ============================================================================
-- 3. Strict Fail-Closed Row-Level Security (ENABLE + FORCE RLS)
-- ============================================================================
-- Unset or empty app.tenant_id resolves to NULL via NULLIF(..., '').
-- Since tenant_id = NULL evaluates to UNKNOWN (falsy), reads return 0 rows
-- and writes fail closed with an RLS violation.

ALTER TABLE aetherstack_decision_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE aetherstack_decision_records FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_aetherstack_decision_records_tenant_isolation
    ON aetherstack_decision_records;
CREATE POLICY p_aetherstack_decision_records_tenant_isolation
    ON aetherstack_decision_records
    FOR ALL
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''));

ALTER TABLE aetherstack_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE aetherstack_audit_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_aetherstack_audit_events_tenant_isolation
    ON aetherstack_audit_events;
CREATE POLICY p_aetherstack_audit_events_tenant_isolation
    ON aetherstack_audit_events
    FOR ALL
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''));

ALTER TABLE aetherstack_private_evidence_meta ENABLE ROW LEVEL SECURITY;
ALTER TABLE aetherstack_private_evidence_meta FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_aetherstack_private_evidence_meta_tenant_isolation
    ON aetherstack_private_evidence_meta;
CREATE POLICY p_aetherstack_private_evidence_meta_tenant_isolation
    ON aetherstack_private_evidence_meta
    FOR ALL
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), ''));

-- ============================================================================
-- 4. Strict Append-Only Audit Event Trigger
-- ============================================================================

CREATE OR REPLACE FUNCTION aetherstack_forbid_audit_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'aetherstack_audit_events is append-only; % operations are forbidden', TG_OP
        USING ERRCODE = '55000';
END;
$$;

DROP TRIGGER IF EXISTS trg_aetherstack_audit_events_forbid_mutation
    ON aetherstack_audit_events;
CREATE TRIGGER trg_aetherstack_audit_events_forbid_mutation
    BEFORE UPDATE OR DELETE ON aetherstack_audit_events
    FOR EACH ROW
    EXECUTE FUNCTION aetherstack_forbid_audit_mutation();

DROP TRIGGER IF EXISTS trg_aetherstack_audit_events_forbid_truncate
    ON aetherstack_audit_events;
CREATE TRIGGER trg_aetherstack_audit_events_forbid_truncate
    BEFORE TRUNCATE ON aetherstack_audit_events
    FOR EACH STATEMENT
    EXECUTE FUNCTION aetherstack_forbid_audit_mutation();

COMMIT;

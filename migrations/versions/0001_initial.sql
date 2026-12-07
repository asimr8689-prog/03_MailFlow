-- MailFlow initial schema (PostgreSQL 14+). Statements are separated by "--;;".

CREATE TABLE emails (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    dedupe_key text NOT NULL UNIQUE,
    message_id text NOT NULL,
    thread_id text NOT NULL,
    sender text NOT NULL,
    sender_name text NOT NULL,
    recipients jsonb NOT NULL,
    subject text NOT NULL,
    body text NOT NULL,
    attachments jsonb NOT NULL,
    flags jsonb NOT NULL,
    sent_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL,
    source text NOT NULL,
    status text NOT NULL,
    queue text NOT NULL,
    needs_human boolean NOT NULL,
    human_reasons jsonb NOT NULL,
    escalated boolean NOT NULL,
    processing_ms double precision,
    CHECK (status IN ('received','processed','replied','failed'))
);
--;;
CREATE INDEX ix_emails_thread_id ON emails (thread_id);
--;;
CREATE INDEX ix_emails_status ON emails (status);
--;;
CREATE INDEX ix_emails_queue ON emails (queue);
--;;
CREATE INDEX ix_emails_received_at ON emails (received_at);
--;;
CREATE TABLE analyses (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    email_id text NOT NULL UNIQUE REFERENCES emails (id),
    category text NOT NULL,
    priority text NOT NULL,
    sentiment text NOT NULL,
    intent text NOT NULL,
    confidence double precision NOT NULL,
    summary text NOT NULL,
    entities jsonb NOT NULL,
    tasks jsonb NOT NULL,
    deadlines jsonb NOT NULL,
    meeting jsonb,
    provider text NOT NULL,
    model text NOT NULL,
    is_mock boolean NOT NULL,
    fallback_reason text NOT NULL
);
--;;
CREATE TABLE drafts (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    email_id text NOT NULL REFERENCES emails (id),
    to_address text NOT NULL,
    subject text NOT NULL,
    body text NOT NULL,
    tone text NOT NULL,
    status text NOT NULL,
    warnings jsonb NOT NULL,
    provider text NOT NULL,
    model text NOT NULL,
    is_mock boolean NOT NULL,
    edited boolean NOT NULL,
    approved_by text NOT NULL,
    approved_hash text NOT NULL,
    decided_at timestamptz,
    decision_note text NOT NULL,
    CHECK (status IN ('pending_approval','approved','rejected','cancelled','sending','sent','send_uncertain')),
    CHECK (status NOT IN ('approved','sending','sent') OR (approved_by <> '' AND approved_hash <> ''))
);
--;;
CREATE INDEX ix_drafts_email_id ON drafts (email_id);
--;;
CREATE INDEX ix_drafts_status ON drafts (status);
--;;
CREATE TABLE send_records (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    draft_id text NOT NULL UNIQUE REFERENCES drafts (id),
    email_id text NOT NULL UNIQUE REFERENCES emails (id),
    fingerprint text NOT NULL UNIQUE,
    status text NOT NULL,
    transport text NOT NULL,
    external_id text NOT NULL,
    error text NOT NULL,
    sent_at timestamptz,
    CHECK (status IN ('sending','sent','failed','uncertain'))
);
--;;
CREATE TABLE follow_ups (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    email_id text NOT NULL REFERENCES emails (id),
    dedupe_key text NOT NULL UNIQUE,
    kind text NOT NULL,
    title text NOT NULL,
    due_at timestamptz NOT NULL,
    status text NOT NULL,
    reminded_at timestamptz,
    completed_at timestamptz,
    CHECK (status IN ('pending','completed','cancelled'))
);
--;;
CREATE INDEX ix_follow_ups_email_id ON follow_ups (email_id);
--;;
CREATE INDEX ix_follow_ups_status ON follow_ups (status);
--;;
CREATE TABLE notifications (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    dedupe_key text NOT NULL UNIQUE,
    channel text NOT NULL,
    subject text NOT NULL,
    email_id text NOT NULL,
    status text NOT NULL
);
--;;
CREATE INDEX ix_notifications_email_id ON notifications (email_id);
--;;
CREATE TABLE audit_events (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    actor text NOT NULL,
    action text NOT NULL,
    entity_type text NOT NULL,
    entity_id text NOT NULL,
    details jsonb NOT NULL
);
--;;
CREATE INDEX ix_audit_events_entity_id ON audit_events (entity_id);
--;;
CREATE INDEX ix_audit_events_action ON audit_events (action);
--;;
CREATE TABLE ai_usage (
    id text PRIMARY KEY,
    created_at timestamptz NOT NULL,
    version integer NOT NULL,
    operation text NOT NULL,
    provider text NOT NULL,
    model text NOT NULL,
    is_mock boolean NOT NULL,
    input_tokens integer,
    output_tokens integer,
    estimated_cost_usd double precision,
    success boolean NOT NULL
);
--;;
CREATE FUNCTION mailflow_audit_is_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$ LANGUAGE plpgsql;
--;;
CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION mailflow_audit_is_append_only();

CREATE TABLE IF NOT EXISTS research (
    id uuid PRIMARY KEY,
    owner text NOT NULL,
    input jsonb NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    stage text NOT NULL DEFAULT 'queued',
    revision bigint NOT NULL DEFAULT 1,
    generation bigint NOT NULL DEFAULT 0,
    lease_until timestamptz,
    pending jsonb,
    command jsonb,
    progress jsonb NOT NULL DEFAULT '{}',
    outcome text,
    can_retry boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS owner_history ON research(owner, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS pending_work ON research(status, lease_until, created_at);

CREATE TABLE IF NOT EXISTS commands (
    owner text NOT NULL,
    key text NOT NULL,
    fingerprint text NOT NULL,
    run_id uuid NOT NULL REFERENCES research(id) ON DELETE CASCADE,
    PRIMARY KEY (owner,key)
);

CREATE TABLE IF NOT EXISTS budget (
    provider text PRIMARY KEY,
    remaining integer NOT NULL CHECK (remaining >= 0)
);
CREATE TABLE IF NOT EXISTS attempts (
    run_id uuid NOT NULL REFERENCES research(id),
    operation text NOT NULL,
    provider text NOT NULL,
    approval text NOT NULL,
    arguments jsonb NOT NULL,
    state text NOT NULL CHECK (state IN ('approved','dispatching','received','uncertain','failed','declined')),
    receipt jsonb,
    dispatched_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(run_id,operation),
    UNIQUE (run_id,approval)
);

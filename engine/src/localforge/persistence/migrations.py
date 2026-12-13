"""Ordered, transactional SQLite schema migrations."""

from __future__ import annotations

SCHEMA_VERSION = 3

PROJECT_STATES = "'draft','ready','running','verifying','pausing','paused','succeeded','failed','cancelled'"
TASK_STATES = "'pending','active','blocked','candidate','integrating','integrated','failed','cancelled'"
ATTEMPT_STATES = "'preparing','running','verifying','passed','failed','interrupted','cancelled'"
BILLING_STATES = "'reserved','settled','released','unknown'"

MIGRATION_1: tuple[str, ...] = (
    """
    CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY CHECK (version > 0),
        applied_at TEXT NOT NULL
    ) STRICT
    """,
    f"""
    CREATE TABLE projects (
        id TEXT PRIMARY KEY,
        objective TEXT NOT NULL,
        repo_root TEXT NOT NULL,
        profile TEXT NOT NULL,
        initial_sha TEXT NOT NULL,
        integration_ref TEXT NOT NULL,
        integration_tip TEXT NOT NULL,
        plan_json TEXT NOT NULL CHECK (json_valid(plan_json)),
        plan_version INTEGER NOT NULL CHECK (plan_version > 0),
        architecture_hash TEXT NOT NULL,
        policy_json TEXT NOT NULL CHECK (json_valid(policy_json)),
        supervisor_policy_json TEXT NOT NULL CHECK (json_valid(supervisor_policy_json)),
        status TEXT NOT NULL CHECK (status IN ({PROJECT_STATES})),
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) STRICT
    """,
    f"""
    CREATE TABLE tasks (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        parent_id TEXT,
        kind TEXT NOT NULL,
        description TEXT NOT NULL,
        priority INTEGER NOT NULL CHECK (priority >= 0),
        contract_json TEXT NOT NULL CHECK (json_valid(contract_json)),
        acceptance_json TEXT NOT NULL CHECK (json_valid(acceptance_json)),
        relevant_paths_json TEXT NOT NULL CHECK (json_valid(relevant_paths_json)),
        relevant_symbols_json TEXT NOT NULL CHECK (json_valid(relevant_symbols_json)),
        write_scope_json TEXT NOT NULL CHECK (json_valid(write_scope_json)),
        validation_policy_json TEXT NOT NULL CHECK (json_valid(validation_policy_json)),
        next_action TEXT,
        base_sha TEXT NOT NULL,
        candidate_sha TEXT,
        integrated_sha TEXT,
        active_attempt_id TEXT,
        status TEXT NOT NULL CHECK (status IN ({TASK_STATES})),
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (project_id, id),
        FOREIGN KEY (project_id, parent_id)
            REFERENCES tasks(project_id, id) DEFERRABLE INITIALLY DEFERRED,
        FOREIGN KEY (id, active_attempt_id)
            REFERENCES attempts(task_id, id) DEFERRABLE INITIALLY DEFERRED
    ) STRICT
    """,
    """
    CREATE TABLE task_dependencies (
        project_id TEXT NOT NULL,
        task_id TEXT NOT NULL,
        prerequisite_id TEXT NOT NULL,
        dependency_type TEXT NOT NULL CHECK (dependency_type IN ('completion','artifact')),
        position INTEGER NOT NULL CHECK (position >= 0),
        PRIMARY KEY (task_id, prerequisite_id),
        UNIQUE (task_id, position),
        FOREIGN KEY (project_id, task_id) REFERENCES tasks(project_id, id) ON DELETE CASCADE,
        FOREIGN KEY (project_id, prerequisite_id) REFERENCES tasks(project_id, id) ON DELETE RESTRICT,
        CHECK (task_id <> prerequisite_id)
    ) STRICT
    """,
    f"""
    CREATE TABLE attempts (
        id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK (ordinal > 0),
        kind TEXT NOT NULL,
        previous_attempt_id TEXT,
        base_sha TEXT NOT NULL,
        input_manifest_hash TEXT NOT NULL,
        workspace_path TEXT NOT NULL,
        session_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ({ATTEMPT_STATES})),
        failure_class TEXT,
        failure_fingerprint TEXT,
        checkpoint_ref TEXT,
        candidate_ref TEXT,
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT,
        UNIQUE (task_id, ordinal),
        UNIQUE (task_id, id),
        FOREIGN KEY (task_id, previous_attempt_id)
            REFERENCES attempts(task_id, id) DEFERRABLE INITIALLY DEFERRED,
        CHECK (previous_attempt_id IS NULL OR previous_attempt_id <> id)
    ) STRICT
    """,
    """
    CREATE UNIQUE INDEX one_live_attempt_per_task
    ON attempts(task_id)
    WHERE status IN ('preparing','running','verifying')
    """,
    "CREATE INDEX attempts_by_status ON attempts(status, task_id)",
    "CREATE INDEX tasks_by_status_priority ON tasks(project_id, status, priority DESC, id)",
    "CREATE INDEX dependencies_by_prerequisite ON task_dependencies(prerequisite_id, task_id)",
    """
    CREATE TABLE budget_reservations (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        task_id TEXT,
        request_key TEXT NOT NULL UNIQUE,
        reserved_input_tokens INTEGER NOT NULL CHECK (reserved_input_tokens >= 0),
        reserved_output_tokens INTEGER NOT NULL CHECK (reserved_output_tokens >= 0),
        reserved_cost_microusd INTEGER NOT NULL CHECK (reserved_cost_microusd >= 0),
        actual_cost_microusd INTEGER CHECK (actual_cost_microusd IS NULL OR actual_cost_microusd >= 0),
        state TEXT NOT NULL CHECK (state IN ('reserved','settled','released','unknown')),
        day_utc TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (project_id, id),
        CHECK (day_utc = substr(created_at, 1, 10)),
        FOREIGN KEY (project_id, task_id)
            REFERENCES tasks(project_id, id) ON DELETE RESTRICT
    ) STRICT
    """,
    "CREATE INDEX budget_by_project_state ON budget_reservations(project_id, state)",
    "CREATE INDEX budget_by_day_state ON budget_reservations(day_utc, state)",
    f"""
    CREATE TABLE model_calls (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        task_id TEXT,
        attempt_id TEXT,
        reservation_id TEXT,
        role TEXT NOT NULL,
        provider TEXT NOT NULL,
        model TEXT NOT NULL,
        request_key TEXT NOT NULL UNIQUE,
        provider_response_id TEXT,
        reserved_input_tokens INTEGER NOT NULL CHECK (reserved_input_tokens >= 0),
        reserved_output_tokens INTEGER NOT NULL CHECK (reserved_output_tokens >= 0),
        reserved_cost_microusd INTEGER NOT NULL CHECK (reserved_cost_microusd >= 0),
        usage_json TEXT CHECK (usage_json IS NULL OR json_valid(usage_json)),
        price_snapshot_json TEXT NOT NULL CHECK (json_valid(price_snapshot_json)),
        billing_state TEXT NOT NULL CHECK (billing_state IN ({BILLING_STATES})),
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (project_id, task_id)
            REFERENCES tasks(project_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (task_id, attempt_id)
            REFERENCES attempts(task_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (project_id, reservation_id)
            REFERENCES budget_reservations(project_id, id) ON DELETE RESTRICT,
        CHECK (attempt_id IS NULL OR task_id IS NOT NULL)
    ) STRICT
    """,
    "CREATE INDEX model_calls_by_billing ON model_calls(billing_state, project_id)",
    """
    CREATE TABLE agent_runs (
        id TEXT PRIMARY KEY,
        attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
        role TEXT NOT NULL,
        source_revision TEXT NOT NULL,
        prompt_version TEXT NOT NULL,
        context_artifact_sha TEXT NOT NULL,
        model_call_id TEXT NOT NULL REFERENCES model_calls(id) ON DELETE RESTRICT,
        result_artifact_sha TEXT,
        status TEXT NOT NULL,
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        finished_at TEXT
    ) STRICT
    """,
    """
    CREATE TABLE tool_calls (
        id TEXT PRIMARY KEY,
        agent_run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
        sequence INTEGER NOT NULL CHECK (sequence > 0),
        request_json TEXT NOT NULL CHECK (json_valid(request_json)),
        tool_name TEXT NOT NULL,
        replay_class TEXT NOT NULL,
        status TEXT NOT NULL,
        exit_code INTEGER,
        duration_ms INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
        output_artifacts_json TEXT NOT NULL CHECK (json_valid(output_artifacts_json)),
        truncation_json TEXT NOT NULL CHECK (json_valid(truncation_json)),
        UNIQUE (agent_run_id, sequence)
    ) STRICT
    """,
    """
    CREATE TABLE integrations (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        task_id TEXT NOT NULL,
        candidate_sha TEXT NOT NULL,
        expected_old_sha TEXT NOT NULL,
        trial_sha TEXT,
        published_sha TEXT,
        operation_key TEXT NOT NULL UNIQUE,
        state TEXT NOT NULL CHECK (state IN ('preparing','verifying','ready','published','rejected')),
        verification_ids_json TEXT NOT NULL CHECK (json_valid(verification_ids_json)),
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (project_id, task_id)
            REFERENCES tasks(project_id, id) ON DELETE CASCADE
    ) STRICT
    """,
    "CREATE INDEX integrations_by_state ON integrations(project_id, state)",
    """
    CREATE TABLE verification_runs (
        id TEXT PRIMARY KEY,
        attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
        integration_id TEXT REFERENCES integrations(id) ON DELETE CASCADE,
        tree_sha TEXT NOT NULL,
        policy_hash TEXT NOT NULL,
        environment_hash TEXT NOT NULL,
        status TEXT NOT NULL,
        command_summary_json TEXT NOT NULL CHECK (json_valid(command_summary_json)),
        output_artifacts_json TEXT NOT NULL CHECK (json_valid(output_artifacts_json)),
        created_at TEXT NOT NULL
    ) STRICT
    """,
    """
    CREATE TABLE escalations (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        task_id TEXT,
        trigger TEXT NOT NULL,
        packet_artifact_sha TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('proposed','reserved','in_flight','resolved','failed','unknown','denied')),
        response_id TEXT,
        decision_artifact_sha TEXT,
        version INTEGER NOT NULL CHECK (version >= 0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (project_id, task_id)
            REFERENCES tasks(project_id, id) ON DELETE RESTRICT
    ) STRICT
    """,
    """
    CREATE TABLE artifacts (
        sha256 TEXT PRIMARY KEY,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        kind TEXT NOT NULL,
        relative_path TEXT NOT NULL,
        byte_length INTEGER NOT NULL CHECK (byte_length >= 0),
        retention_status TEXT NOT NULL,
        redaction_json TEXT NOT NULL CHECK (json_valid(redaction_json)),
        UNIQUE (project_id, relative_path)
    ) STRICT
    """,
    """
    CREATE TABLE events (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL UNIQUE,
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
        task_id TEXT,
        attempt_id TEXT,
        entity_type TEXT NOT NULL,
        entity_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        entity_version INTEGER NOT NULL CHECK (entity_version >= 0),
        occurred_at TEXT NOT NULL,
        monotonic_duration_ms INTEGER CHECK (monotonic_duration_ms IS NULL OR monotonic_duration_ms >= 0),
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        redacted INTEGER NOT NULL CHECK (redacted IN (0, 1)),
        FOREIGN KEY (project_id, task_id)
            REFERENCES tasks(project_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (task_id, attempt_id)
            REFERENCES attempts(task_id, id) ON DELETE RESTRICT,
        CHECK (attempt_id IS NULL OR task_id IS NOT NULL)
    ) STRICT
    """,
    "CREATE INDEX events_by_project_sequence ON events(project_id, sequence)",
    "CREATE INDEX events_by_entity ON events(entity_type, entity_id, sequence)",
)

MIGRATION_2 = (
    """
    CREATE TABLE control_operations (
        id TEXT PRIMARY KEY,
        request_hash TEXT NOT NULL,
        command TEXT NOT NULL,
        project_id TEXT,
        session_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending','accepted','completed','failed')),
        response_json TEXT CHECK (response_json IS NULL OR json_valid(response_json)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    ) STRICT
    """,
    "CREATE INDEX control_operations_by_project ON control_operations(project_id, created_at)",
)

MIGRATION_3 = (
    """
    CREATE TABLE supervised_repairs (
        task_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        prior_attempt_id TEXT NOT NULL,
        escalation_id TEXT NOT NULL UNIQUE REFERENCES escalations(id) ON DELETE RESTRICT,
        request_key TEXT NOT NULL UNIQUE REFERENCES model_calls(request_key) ON DELETE RESTRICT,
        packet_path TEXT NOT NULL,
        packet_sha256 TEXT NOT NULL,
        decision_path TEXT NOT NULL,
        decision_sha256 TEXT NOT NULL,
        permission_sha256 TEXT NOT NULL,
        integration_tip TEXT NOT NULL,
        pending_version INTEGER NOT NULL CHECK (pending_version >= 0),
        claimed_attempt_id TEXT UNIQUE,
        created_at TEXT NOT NULL,
        FOREIGN KEY (project_id, task_id) REFERENCES tasks(project_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (task_id, prior_attempt_id) REFERENCES attempts(task_id, id) ON DELETE RESTRICT,
        FOREIGN KEY (task_id, claimed_attempt_id) REFERENCES attempts(task_id, id)
            DEFERRABLE INITIALLY DEFERRED
    ) STRICT
    """,
)

MIGRATIONS: dict[int, tuple[str, ...]] = {1: MIGRATION_1, 2: MIGRATION_2, 3: MIGRATION_3}

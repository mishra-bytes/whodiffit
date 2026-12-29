-- The tables in docs/ARCHITECTURE.md section 12. Times are seconds since 1970, in UTC.
-- All text is written with its secrets hidden. A missing value is NULL, and an explicit JSON null is
-- the text `null`.

CREATE TABLE cases (
    id INTEGER PRIMARY KEY,
    name TEXT,
    api TEXT,
    endpoint TEXT,
    failure_status INTEGER,
    failure_code TEXT,
    rules_json TEXT,
    mode TEXT CHECK (mode IN ('ai', 'no-ai')),
    state TEXT NOT NULL CHECK (state IN ('running', 'finished', 'stopped', 'refused')),
    stop_reason TEXT,
    started_at REAL NOT NULL,
    finished_at REAL
) STRICT;

CREATE TABLE setups (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    role TEXT NOT NULL CHECK (role IN ('working', 'failing')),
    target TEXT NOT NULL,
    content_json TEXT NOT NULL,
    UNIQUE (case_id, role)
) STRICT;

CREATE TABLE differences (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    path TEXT NOT NULL,
    working_value TEXT,
    failing_value TEXT,
    -- The two setups may need different steps, so each has its own type.
    change_type_in_working TEXT NOT NULL
        CHECK (change_type_in_working IN ('automatic', 'manual', 'not testable')),
    change_type_in_failing TEXT NOT NULL
        CHECK (change_type_in_failing IN ('automatic', 'manual', 'not testable')),
    changes_every_run INTEGER NOT NULL CHECK (changes_every_run IN (0, 1)),
    UNIQUE (case_id, path)
) STRICT;

CREATE TABLE change_sets (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    group_kind TEXT CHECK (group_kind IN ('confirmed', 'suggested'))
) STRICT;

CREATE TABLE change_set_members (
    change_set_id INTEGER NOT NULL REFERENCES change_sets (id),
    difference_id INTEGER NOT NULL REFERENCES differences (id),
    PRIMARY KEY (change_set_id, difference_id)
) STRICT;

CREATE TABLE causes (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    change_set_id INTEGER NOT NULL REFERENCES change_sets (id),
    suggested_by TEXT NOT NULL CHECK (suggested_by IN ('agent', 'search')),
    reason TEXT,
    suggested_fix TEXT,
    label TEXT CHECK (label IN ('Verified', 'Ruled out', 'Unconfirmed', 'Not testable')),
    label_reason TEXT,
    repair_test_id INTEGER REFERENCES tests (id),
    break_test_id INTEGER REFERENCES tests (id)
) STRICT;

CREATE TABLE evidence (
    id INTEGER PRIMARY KEY,
    cause_id INTEGER NOT NULL REFERENCES causes (id),
    source_file TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    -- Counted in characters of the saved copy: from the start of `start_line`, and of `end_line`.
    start_position INTEGER NOT NULL,
    end_position INTEGER NOT NULL,
    quote TEXT NOT NULL
) STRICT;

CREATE TABLE tests (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    setup_id INTEGER NOT NULL REFERENCES setups (id),
    change_set_id INTEGER REFERENCES change_sets (id),
    cause_id INTEGER REFERENCES causes (id),
    kind TEXT NOT NULL CHECK (kind IN ('start', 'repair', 'break', 'search')),
    round INTEGER CHECK (round IN (1, 2)),
    state TEXT NOT NULL CHECK (state IN ('running', 'finished', 'unfinished')),
    result TEXT CHECK (result IN ('pass', 'target failure', 'unclear')),
    valid INTEGER CHECK (valid IN (0, 1)),
    invalid_reason TEXT,
    finished_at REAL,
    CHECK ((kind IN ('repair', 'break')) = (round IS NOT NULL AND cause_id IS NOT NULL)),
    -- Each cause gets each round once, so nobody can keep trying until they like the answer.
    UNIQUE (cause_id, kind, round)
) STRICT;

CREATE TABLE changes (
    id INTEGER PRIMARY KEY,
    test_id INTEGER NOT NULL REFERENCES tests (id),
    setup_id INTEGER NOT NULL REFERENCES setups (id),
    difference_id INTEGER REFERENCES differences (id),
    kind TEXT NOT NULL CHECK (kind IN ('setting', 'created_item')),
    target TEXT NOT NULL,
    marker TEXT,
    -- The name of its last request, chosen before sending, for the status check of the API.
    operation TEXT,
    made_by TEXT NOT NULL CHECK (made_by IN ('engine', 'user')),
    state TEXT NOT NULL CHECK (state IN (
        'recorded', 'attempted', 'applied', 'unknown', 'undoing', 'restored', 'not_restored'
    )),
    original_value TEXT,
    undo_steps TEXT NOT NULL,
    settled_by TEXT,
    -- What undoing it can take. Nothing is changed unless this much is held back.
    reserve_requests INTEGER NOT NULL,
    reserve_seconds REAL NOT NULL,
    updated_at REAL NOT NULL,
    updated_clock REAL NOT NULL, -- at the same moment, but changing the date does not move it
    CHECK ((kind = 'setting') = (difference_id IS NOT NULL))
) STRICT;

-- One row is saved before each attempt, so a request counted just before a crash stays counted.
CREATE TABLE requests (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    test_id INTEGER REFERENCES tests (id),
    change_id INTEGER REFERENCES changes (id),
    sequence INTEGER NOT NULL,
    purpose TEXT NOT NULL CHECK (purpose IN (
        'before', 'read_original', 'apply', 'confirm_applied', 'test', 'undo',
        'confirm_restored', 'after', 'cleanup', 'confirm_cleanup'
    )),
    limit_used TEXT NOT NULL CHECK (limit_used IN ('normal', 'reserve', 'restore')),
    repeat_number INTEGER,
    sent_at REAL,
    result TEXT CHECK (result IN ('pass', 'target failure', 'unclear')),
    request_json TEXT,
    response_json TEXT,
    error TEXT,
    UNIQUE (case_id, sequence)
) STRICT;

CREATE TABLE approvals (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    test_id INTEGER REFERENCES tests (id),
    kind TEXT NOT NULL CHECK (kind IN ('access', 'target', 'ai_data', 'test', 'restore')),
    scope_json TEXT,
    decision TEXT NOT NULL CHECK (decision IN ('yes', 'no')),
    decided_at REAL NOT NULL
) STRICT;

CREATE TABLE steps (
    id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases (id),
    number INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('start', 'reply', 'result')),
    content_json TEXT,
    -- In millionths of a US dollar. Before the reply arrives, this is the highest possible cost.
    cost INTEGER CHECK (cost >= 0),
    instructions_file TEXT,
    UNIQUE (case_id, number)
) STRICT;

CREATE TABLE reports (
    case_id INTEGER PRIMARY KEY REFERENCES cases (id),
    content_json TEXT NOT NULL,
    markdown TEXT NOT NULL
) STRICT;

CREATE VIRTUAL TABLE source_text USING fts5 (
    case_id UNINDEXED, source_file UNINDEXED, start_line UNINDEXED, text
);

-- Core registry: sites, their doors and the carriers that serve them.

CREATE TABLE facilities (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    timezone TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE doors (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    code TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('dock', 'yard', 'gate')),
    trailer_limit_ft INTEGER NOT NULL CHECK (trailer_limit_ft BETWEEN 20 AND 60),
    hazmat_allowed INTEGER NOT NULL CHECK (hazmat_allowed IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('active', 'out_of_service')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (facility_id, code)
);

CREATE TABLE carriers (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    scac TEXT,
    contact_email TEXT,
    status TEXT NOT NULL CHECK (status IN ('active', 'inactive')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Free time and per-diem terms agreed with one carrier at one facility. The
-- effective range is half-open and may not overlap another contract for the
-- same carrier and facility; the domain layer enforces that.
CREATE TABLE contracts (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    code TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    free_minutes INTEGER NOT NULL CHECK (free_minutes >= 0),
    per_diem_rate_cents INTEGER NOT NULL CHECK (per_diem_rate_cents >= 0),
    per_diem_increment_minutes INTEGER NOT NULL CHECK (per_diem_increment_minutes > 0),
    max_per_diem_cents INTEGER,
    status TEXT NOT NULL CHECK (status IN ('draft', 'active', 'expired', 'void')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (facility_id, carrier_id, code),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);

CREATE TABLE contract_tiers (
    contract_id TEXT NOT NULL REFERENCES contracts (id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 1),
    after_minutes INTEGER NOT NULL CHECK (after_minutes > 0),
    rate_cents INTEGER NOT NULL CHECK (rate_cents >= 0),
    PRIMARY KEY (contract_id, position)
);

CREATE TABLE shipments (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    reference TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    trailer_number TEXT NOT NULL,
    seal_number TEXT,
    pieces INTEGER NOT NULL CHECK (pieces >= 0),
    weight_lb INTEGER NOT NULL CHECK (weight_lb >= 0),
    status TEXT NOT NULL CHECK (status IN ('planned', 'in_transit', 'at_dock', 'closed', 'cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (facility_id, reference)
);

CREATE TABLE appointments (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    door_id TEXT REFERENCES doors (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    shipment_id TEXT REFERENCES shipments (id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('drop', 'live', 'pickup')),
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('requested', 'confirmed', 'checked_in', 'at_door', 'completed', 'cancelled', 'no_show')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (window_end > window_start)
);

CREATE INDEX appointments_by_facility_window ON appointments (facility_id, window_start);
CREATE INDEX appointments_by_door_window ON appointments (door_id, window_start);
CREATE INDEX appointments_by_status ON appointments (status, window_start);

-- Gate events are the raw record of what physically happened; detention is
-- derived from them, never edited in place.
CREATE TABLE gate_events (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    appointment_id TEXT REFERENCES appointments (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    trailer_number TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('arrival', 'yard_in', 'yard_out', 'departure')),
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0)
);

CREATE INDEX gate_events_by_appointment ON gate_events (appointment_id, occurred_at);
CREATE INDEX gate_events_by_trailer ON gate_events (facility_id, trailer_number, occurred_at);

CREATE TABLE invoices (
    id TEXT PRIMARY KEY,
    facility_id TEXT NOT NULL REFERENCES facilities (id) ON DELETE RESTRICT,
    carrier_id TEXT NOT NULL REFERENCES carriers (id) ON DELETE RESTRICT,
    number TEXT NOT NULL UNIQUE,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'issued', 'paid', 'void')),
    issued_at TEXT,
    due_at TEXT,
    subtotal_cents INTEGER NOT NULL CHECK (subtotal_cents >= 0),
    tax_cents INTEGER NOT NULL CHECK (tax_cents >= 0),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (period_end > period_start)
);

CREATE TABLE invoice_lines (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE CASCADE,
    appointment_id TEXT REFERENCES appointments (id) ON DELETE RESTRICT,
    kind TEXT NOT NULL CHECK (kind IN ('detention', 'storage', 'handling', 'credit')),
    description TEXT NOT NULL,
    quantity_minutes INTEGER NOT NULL CHECK (quantity_minutes >= 0),
    unit_rate_cents INTEGER NOT NULL CHECK (unit_rate_cents >= 0),
    amount_cents INTEGER NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 1),
    UNIQUE (invoice_id, position)
);

CREATE TABLE disputes (
    id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices (id) ON DELETE RESTRICT,
    invoice_line_id TEXT REFERENCES invoice_lines (id) ON DELETE RESTRICT,
    opened_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'accepted', 'rejected', 'withdrawn')),
    resolved_at TEXT,
    credit_cents INTEGER CHECK (credit_cents IS NULL OR credit_cents >= 0),
    resolution_note TEXT
);

CREATE TABLE audit_log (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (length(trim(actor)) > 0),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    detail TEXT NOT NULL
);

CREATE INDEX audit_log_by_entity ON audit_log (entity_type, entity_id, sequence);

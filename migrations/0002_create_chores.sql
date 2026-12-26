CREATE TABLE settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cents_per_point INTEGER NOT NULL CHECK (cents_per_point > 0)
) STRICT;

INSERT INTO settings (id, cents_per_point) VALUES (1, 1);

CREATE TABLE chore_templates (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    points INTEGER NOT NULL CHECK (points > 0),
    every_days INTEGER NOT NULL CHECK (every_days > 0),
    starts_on TEXT NOT NULL CHECK (starts_on IS date(starts_on)),
    assignment_mode TEXT NOT NULL CHECK (assignment_mode IN ('fixed', 'rotate')),
    -- With 'rotate', the member who takes the first turn.
    assignee_id INTEGER NOT NULL REFERENCES users (id)
) STRICT;

CREATE TABLE chores (
    id INTEGER PRIMARY KEY,
    -- NULL marks a one-off chore, so the UNIQUE below never applies to it.
    template_id INTEGER REFERENCES chore_templates (id),
    title TEXT NOT NULL,
    points INTEGER NOT NULL CHECK (points > 0),
    assignee_id INTEGER NOT NULL REFERENCES users (id),
    due_on TEXT NOT NULL CHECK (due_on IS date(due_on)),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'submitted', 'approved', 'rejected')
    ),
    UNIQUE (template_id, due_on)
) STRICT;

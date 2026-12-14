"""Initial MrScholar schema (frozen DDL; never edit after release, add a new migration)."""

VERSION = 2

STATEMENTS = [
    """CREATE TABLE interest_profiles (
    id INTEGER NOT NULL,
    name TEXT NOT NULL,
    opportunity_types JSON DEFAULT '[]' NOT NULL,
    fields JSON DEFAULT '[]' NOT NULL,
    topics JSON DEFAULT '[]' NOT NULL,
    funding_need TEXT DEFAULT 'partial_ok' NOT NULL,
    free_only BOOLEAN DEFAULT 0 NOT NULL,
    countries JSON DEFAULT '[]' NOT NULL,
    tiers JSON DEFAULT '[]' NOT NULL,
    active BOOLEAN DEFAULT 1 NOT NULL,
    PRIMARY KEY (id)
)""",
    """CREATE TABLE paper_collections (
    id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id)
)""",
    """CREATE TABLE papers (
    id INTEGER NOT NULL,
    doi TEXT,
    openalex_id TEXT,
    arxiv_id TEXT,
    title TEXT NOT NULL,
    abstract TEXT,
    year INTEGER,
    venue TEXT,
    authors JSON DEFAULT '[]' NOT NULL,
    citations INTEGER,
    oa_url TEXT,
    PRIMARY KEY (id),
    UNIQUE (doi),
    UNIQUE (openalex_id),
    UNIQUE (arxiv_id)
)""",
    """CREATE INDEX ix_papers_year
    ON papers (year)""",
    """CREATE TABLE profile (
    id INTEGER NOT NULL,
    degree TEXT,
    cgpa FLOAT,
    cgpa_scale FLOAT,
    tests JSON DEFAULT '{}' NOT NULL,
    nationality TEXT,
    experience_years FLOAT,
    experience_notes TEXT,
    start_year INTEGER,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_profile_single_row CHECK (id = 1)
)""",
    """CREATE TABLE run_log (
    id INTEGER NOT NULL,
    started DATETIME NOT NULL,
    finished DATETIME,
    sources_checked INTEGER DEFAULT 0 NOT NULL,
    new_count INTEGER DEFAULT 0 NOT NULL,
    changed_count INTEGER DEFAULT 0 NOT NULL,
    failed_count INTEGER DEFAULT 0 NOT NULL,
    details JSON DEFAULT '{}' NOT NULL,
    PRIMARY KEY (id)
)""",
    """CREATE INDEX ix_run_log_started
    ON run_log (started)""",
    """CREATE TABLE saved_searches (
    id INTEGER NOT NULL,
    name TEXT NOT NULL,
    "query" JSON DEFAULT '{}' NOT NULL,
    notify BOOLEAN DEFAULT 0 NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id)
)""",
    """CREATE TABLE settings (
    "key" TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY ("key")
)""",
    """CREATE TABLE templates (
    id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    subject TEXT,
    body TEXT NOT NULL,
    built_in BOOLEAN DEFAULT 0 NOT NULL,
    PRIMARY KEY (id)
)""",
    """CREATE INDEX ix_templates_kind
    ON templates (kind)""",
    """CREATE TABLE universities (
    id INTEGER NOT NULL,
    ror_id TEXT,
    name TEXT NOT NULL,
    aliases JSON DEFAULT '[]' NOT NULL,
    country TEXT,
    city TEXT,
    website TEXT,
    tier_overall TEXT,
    tiers JSON DEFAULT '{}' NOT NULL,
    enabled BOOLEAN DEFAULT 1 NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (ror_id)
)""",
    """CREATE INDEX ix_universities_country
    ON universities (country)""",
    """CREATE INDEX ix_universities_name
    ON universities (name)""",
    """CREATE INDEX ix_universities_tier_overall
    ON universities (tier_overall)""",
    """CREATE TABLE collection_papers (
    collection_id INTEGER NOT NULL,
    paper_id INTEGER NOT NULL,
    notes TEXT,
    tags JSON DEFAULT '[]' NOT NULL,
    added_at DATETIME NOT NULL,
    PRIMARY KEY (collection_id, paper_id),
    FOREIGN KEY(collection_id) REFERENCES paper_collections (id) ON DELETE CASCADE,
    FOREIGN KEY(paper_id) REFERENCES papers (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_collection_papers_paper_id
    ON collection_papers (paper_id)""",
    """CREATE TABLE opportunities (
    id INTEGER NOT NULL,
    title TEXT NOT NULL,
    type TEXT NOT NULL,
    university_id INTEGER,
    country TEXT,
    description TEXT,
    fields JSON DEFAULT '[]' NOT NULL,
    degree_levels JSON DEFAULT '[]' NOT NULL,
    funding_type TEXT DEFAULT 'unknown' NOT NULL,
    amount_text TEXT,
    amount_value FLOAT,
    amount_currency TEXT,
    intake TEXT,
    eligibility JSON DEFAULT '{}' NOT NULL,
    english_tests JSON DEFAULT '{}' NOT NULL,
    documents JSON DEFAULT '[]' NOT NULL,
    app_fee_amount FLOAT,
    app_fee_currency TEXT,
    fee_waiver BOOLEAN DEFAULT 0 NOT NULL,
    fee_waiver_text TEXT,
    official_url TEXT,
    status TEXT DEFAULT 'active' NOT NULL,
    verification TEXT DEFAULT 'auto' NOT NULL,
    first_seen DATETIME NOT NULL,
    last_checked DATETIME,
    extracted_evidence JSON DEFAULT '{}' NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(university_id) REFERENCES universities (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_opportunities_country
    ON opportunities (country)""",
    """CREATE INDEX ix_opportunities_country_type_status
    ON opportunities (country, type, status)""",
    """CREATE INDEX ix_opportunities_first_seen
    ON opportunities (first_seen)""",
    """CREATE INDEX ix_opportunities_funding_type
    ON opportunities (funding_type)""",
    """CREATE INDEX ix_opportunities_status
    ON opportunities (status)""",
    """CREATE INDEX ix_opportunities_type
    ON opportunities (type)""",
    """CREATE INDEX ix_opportunities_university_id
    ON opportunities (university_id)""",
    """CREATE INDEX ix_opportunities_verification
    ON opportunities (verification)""",
    """CREATE TABLE professors (
    id INTEGER NOT NULL,
    name TEXT NOT NULL,
    position TEXT,
    department TEXT,
    university_id INTEGER,
    lab_name TEXT,
    lab_url TEXT,
    email TEXT,
    openalex_id TEXT,
    orcid TEXT,
    scholar_id TEXT,
    topics JSON DEFAULT '[]' NOT NULL,
    h_index INTEGER,
    citations INTEGER,
    accepting_status TEXT DEFAULT 'unknown' NOT NULL,
    last_refreshed DATETIME,
    PRIMARY KEY (id),
    FOREIGN KEY(university_id) REFERENCES universities (id) ON DELETE SET NULL,
    UNIQUE (openalex_id),
    UNIQUE (orcid)
)""",
    """CREATE INDEX ix_professors_accepting_status
    ON professors (accepting_status)""",
    """CREATE INDEX ix_professors_name
    ON professors (name)""",
    """CREATE INDEX ix_professors_university_id
    ON professors (university_id)""",
    """CREATE TABLE sources (
    id INTEGER NOT NULL,
    name TEXT,
    url TEXT NOT NULL,
    kind TEXT NOT NULL,
    country TEXT,
    university_id INTEGER,
    parser_key TEXT,
    check_interval_minutes INTEGER DEFAULT 1440 NOT NULL,
    enabled BOOLEAN DEFAULT 1 NOT NULL,
    last_checked DATETIME,
    last_success DATETIME,
    fail_count INTEGER DEFAULT 0 NOT NULL,
    content_hash TEXT,
    is_default BOOLEAN DEFAULT 0 NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (url),
    FOREIGN KEY(university_id) REFERENCES universities (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_sources_country
    ON sources (country)""",
    """CREATE INDEX ix_sources_university_id
    ON sources (university_id)""",
    """CREATE TABLE applications (
    id INTEGER NOT NULL,
    opportunity_id INTEGER NOT NULL,
    stage TEXT DEFAULT 'interested' NOT NULL,
    notes TEXT,
    steps JSON DEFAULT '[]' NOT NULL,
    documents JSON DEFAULT '[]' NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (opportunity_id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_applications_stage
    ON applications (stage)""",
    """CREATE TABLE change_log (
    id INTEGER NOT NULL,
    opportunity_id INTEGER NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_change_log_opportunity_id
    ON change_log (opportunity_id)""",
    """CREATE TABLE opportunity_deadlines (
    id INTEGER NOT NULL,
    opportunity_id INTEGER NOT NULL,
    date DATE,
    round TEXT,
    is_rolling BOOLEAN DEFAULT 0 NOT NULL,
    note TEXT,
    PRIMARY KEY (id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_opportunity_deadlines_date
    ON opportunity_deadlines (date)""",
    """CREATE INDEX ix_opportunity_deadlines_opportunity_id
    ON opportunity_deadlines (opportunity_id)""",
    """CREATE TABLE opportunity_sources (
    opportunity_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    found_url TEXT,
    PRIMARY KEY (opportunity_id, source_id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities (id) ON DELETE CASCADE,
    FOREIGN KEY(source_id) REFERENCES sources (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_opportunity_sources_source_id
    ON opportunity_sources (source_id)""",
    """CREATE TABLE outreach_emails (
    id INTEGER NOT NULL,
    professor_id INTEGER NOT NULL,
    template_id INTEGER,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT DEFAULT 'draft' NOT NULL,
    sent_at DATETIME,
    follow_up_at DATETIME,
    notes TEXT,
    PRIMARY KEY (id),
    FOREIGN KEY(professor_id) REFERENCES professors (id) ON DELETE CASCADE,
    FOREIGN KEY(template_id) REFERENCES templates (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_outreach_emails_follow_up_at
    ON outreach_emails (follow_up_at)""",
    """CREATE INDEX ix_outreach_emails_professor_id
    ON outreach_emails (professor_id)""",
    """CREATE INDEX ix_outreach_emails_status
    ON outreach_emails (status)""",
    """CREATE INDEX ix_outreach_emails_template_id
    ON outreach_emails (template_id)""",
    """CREATE TABLE professor_papers (
    professor_id INTEGER NOT NULL,
    paper_id INTEGER NOT NULL,
    PRIMARY KEY (professor_id, paper_id),
    FOREIGN KEY(professor_id) REFERENCES professors (id) ON DELETE CASCADE,
    FOREIGN KEY(paper_id) REFERENCES papers (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_professor_papers_paper_id
    ON professor_papers (paper_id)""",
    """CREATE TABLE professor_signals (
    id INTEGER NOT NULL,
    professor_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    source_url TEXT,
    observed_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(professor_id) REFERENCES professors (id) ON DELETE CASCADE
)""",
    """CREATE INDEX ix_professor_signals_professor_id
    ON professor_signals (professor_id)""",
    """CREATE TABLE webinars (
    id INTEGER NOT NULL,
    opportunity_id INTEGER,
    university_id INTEGER,
    title TEXT NOT NULL,
    starts_at DATETIME NOT NULL,
    tz TEXT,
    join_url TEXT,
    registration_url TEXT,
    code TEXT,
    recording_url TEXT,
    PRIMARY KEY (id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities (id) ON DELETE SET NULL,
    FOREIGN KEY(university_id) REFERENCES universities (id) ON DELETE SET NULL
)""",
    """CREATE INDEX ix_webinars_opportunity_id
    ON webinars (opportunity_id)""",
    """CREATE INDEX ix_webinars_starts_at
    ON webinars (starts_at)""",
    """CREATE INDEX ix_webinars_university_id
    ON webinars (university_id)""",
    """CREATE VIRTUAL TABLE opportunities_fts USING fts5(
    title, description, country, fields,
    tokenize = 'unicode61 remove_diacritics 2'
)""",
    """CREATE TRIGGER opportunities_fts_ai AFTER INSERT ON opportunities BEGIN
    INSERT INTO opportunities_fts(
        rowid, title, description, country, fields
    ) VALUES (
        new.id,
        coalesce(new.title, ''),
        coalesce(new.description, ''),
        coalesce(new.country, ''),
        coalesce(new.fields, '')
    );
END""",
    """CREATE TRIGGER opportunities_fts_ad AFTER DELETE ON opportunities BEGIN
    DELETE FROM opportunities_fts WHERE rowid = old.id;
END""",
    """CREATE TRIGGER opportunities_fts_au AFTER UPDATE ON opportunities BEGIN
    DELETE FROM opportunities_fts WHERE rowid = old.id;
    INSERT INTO opportunities_fts(
        rowid, title, description, country, fields
    ) VALUES (
        new.id,
        coalesce(new.title, ''),
        coalesce(new.description, ''),
        coalesce(new.country, ''),
        coalesce(new.fields, '')
    );
END""",
    """CREATE VIRTUAL TABLE professors_fts USING fts5(
    name, position, department, lab_name, topics,
    tokenize = 'unicode61 remove_diacritics 2'
)""",
    """CREATE TRIGGER professors_fts_ai AFTER INSERT ON professors BEGIN
    INSERT INTO professors_fts(
        rowid, name, position, department, lab_name, topics
    ) VALUES (
        new.id,
        coalesce(new.name, ''),
        coalesce(new.position, ''),
        coalesce(new.department, ''),
        coalesce(new.lab_name, ''),
        coalesce(new.topics, '')
    );
END""",
    """CREATE TRIGGER professors_fts_ad AFTER DELETE ON professors BEGIN
    DELETE FROM professors_fts WHERE rowid = old.id;
END""",
    """CREATE TRIGGER professors_fts_au AFTER UPDATE ON professors BEGIN
    DELETE FROM professors_fts WHERE rowid = old.id;
    INSERT INTO professors_fts(
        rowid, name, position, department, lab_name, topics
    ) VALUES (
        new.id,
        coalesce(new.name, ''),
        coalesce(new.position, ''),
        coalesce(new.department, ''),
        coalesce(new.lab_name, ''),
        coalesce(new.topics, '')
    );
END""",
    """CREATE VIRTUAL TABLE papers_fts USING fts5(
    title, abstract, authors, venue,
    tokenize = 'unicode61 remove_diacritics 2'
)""",
    """CREATE TRIGGER papers_fts_ai AFTER INSERT ON papers BEGIN
    INSERT INTO papers_fts(
        rowid, title, abstract, authors, venue
    ) VALUES (
        new.id,
        coalesce(new.title, ''),
        coalesce(new.abstract, ''),
        coalesce(new.authors, ''),
        coalesce(new.venue, '')
    );
END""",
    """CREATE TRIGGER papers_fts_ad AFTER DELETE ON papers BEGIN
    DELETE FROM papers_fts WHERE rowid = old.id;
END""",
    """CREATE TRIGGER papers_fts_au AFTER UPDATE ON papers BEGIN
    DELETE FROM papers_fts WHERE rowid = old.id;
    INSERT INTO papers_fts(
        rowid, title, abstract, authors, venue
    ) VALUES (
        new.id,
        coalesce(new.title, ''),
        coalesce(new.abstract, ''),
        coalesce(new.authors, ''),
        coalesce(new.venue, '')
    );
END""",
    "INSERT INTO profile (id, tests, updated_at) VALUES (1, '{}', CURRENT_TIMESTAMP)",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)

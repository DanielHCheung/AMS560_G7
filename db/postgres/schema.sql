-- ============================================================
-- PostgreSQL Schema - Context-Aware Retraction Ancestry Tracker
-- AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
-- Updated for large_sample_v1_1000 (1M+ papers, 2.35M edges)
-- ============================================================
--
-- TABLE: papers
--   doi                 - primary key, lowercase DOI
--   paper_id            - Semantic Scholar internal ID
--   corpusid            - Semantic Scholar Corpus ID (from v1 dataset)
--   title               - paper title
--   is_retracted        - true if in Retraction Watch top_n_papers
--   retraction_date     - date of retraction notice
--   retraction_reason   - raw reason string from Retraction Watch
--   retraction_severity - HIGH / MEDIUM / LOW / UNKNOWN
--   journal             - journal name
--   subject             - subject area from Retraction Watch
--
-- TABLE: citation_edges
--   id                  - surrogate PK
--   source_doi          - paper that contains the citation (FK → papers)
--   cited_doi           - paper being cited (FK → papers)
--   hop                 - 1 (direct) or 2 (indirect)
--   is_influential      - from Semantic Scholar
--   raw_intent          - Semantic Scholar labels: background / methodology / result
--   classified_intent   - NLP classifier output: Reliance / Mention / Critique (NULL until populated)
--   risk_score          - computed risk score (NULL until populated)
--   citation_id         - Semantic Scholar citation row identifier
--   source_corpusid     - S2 Corpus ID of the citing paper
--   cited_corpusid      - S2 Corpus ID of the cited paper
--
-- TABLE: citation_contexts
--   id                  - surrogate PK
--   source_doi          - citing paper DOI
--   cited_doi           - cited paper DOI
--   context_sentence    - one sentence from the citing paper's text
--   citation_id         - Semantic Scholar citation row identifier (soft link to edges)
-- ============================================================

-- Drop and recreate for clean slate on re-import
DROP TABLE IF EXISTS citation_contexts CASCADE;
DROP TABLE IF EXISTS citation_edges    CASCADE;
DROP TABLE IF EXISTS papers            CASCADE;

-- ── papers ────────────────────────────────────────────────────────────────────
CREATE TABLE papers (
    doi                  TEXT        PRIMARY KEY,
    paper_id             TEXT,
    corpusid             BIGINT,
    title                TEXT        NOT NULL DEFAULT '',
    is_retracted         BOOLEAN     NOT NULL DEFAULT FALSE,
    retraction_date      TEXT,
    retraction_reason    TEXT,
    retraction_severity  TEXT        CHECK (retraction_severity IN ('HIGH','MEDIUM','LOW','UNKNOWN')),
    journal              TEXT,
    subject              TEXT
);

-- ── citation_edges ────────────────────────────────────────────────────────────
CREATE TABLE citation_edges (
    id                   SERIAL      PRIMARY KEY,
    source_doi           TEXT        NOT NULL REFERENCES papers(doi),
    cited_doi            TEXT        NOT NULL REFERENCES papers(doi),
    hop                  SMALLINT    NOT NULL CHECK (hop IN (1, 2)),
    is_influential       BOOLEAN     NOT NULL DEFAULT FALSE,
    raw_intent           TEXT,
    classified_intent    TEXT        CHECK (classified_intent IN ('Reliance','Mention','Critique') OR classified_intent IS NULL),
    risk_score           NUMERIC(5,4),
    citation_id          BIGINT,
    source_corpusid      BIGINT,
    cited_corpusid       BIGINT,
    UNIQUE (source_doi, cited_doi)
);

-- ── citation_contexts ─────────────────────────────────────────────────────────
-- No FK enforced here - context rows are a bulk text store.
-- citation_id soft-links back to citation_edges.citation_id.
CREATE TABLE citation_contexts (
    id               SERIAL  PRIMARY KEY,
    source_doi       TEXT    NOT NULL,
    cited_doi        TEXT    NOT NULL,
    context_sentence TEXT    NOT NULL,
    citation_id      BIGINT
);

-- ============================================================
-- Indexes - Phase 1 (applied at import time)
-- These are the baseline indexes. Additional indexes are added
-- during optimization weeks in optimize.sql.
-- ============================================================

-- Core traversal: look up all edges leaving a source paper
CREATE INDEX idx_edges_source ON citation_edges(source_doi);

-- Core traversal: look up all edges arriving at a cited paper
CREATE INDEX idx_edges_cited  ON citation_edges(cited_doi);

-- Retraction filter - used in WHERE clause of both query modes
CREATE INDEX idx_papers_retracted ON papers(is_retracted) WHERE is_retracted = TRUE;

-- Severity ranking in results
CREATE INDEX idx_papers_severity ON papers(retraction_severity);

-- S2 Corpus ID lookups (for joining with NLP classifier output)
CREATE INDEX idx_papers_corpusid ON papers(corpusid);

-- Citation row identifier (for intent update joins)
CREATE INDEX idx_edges_citation_id ON citation_edges(citation_id);

-- Context lookup by edge
CREATE INDEX idx_ctx_edge ON citation_contexts(source_doi, cited_doi);

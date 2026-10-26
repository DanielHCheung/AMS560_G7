// ============================================================
// Neo4j Schema - Context-Aware Retraction Ancestry Tracker
// AMS 560 Group 7 - Meet Brahmbhatt (DB + Optimization)
// Updated for large_sample_v1_1000
// ============================================================
//
// NODE: Paper
//   doi               - primary identifier (unique)
//   paper_id          - Semantic Scholar internal ID
//   corpusid          - Semantic Scholar Corpus ID (added v1)
//   title             - paper title
//   is_retracted      - true if in Retraction Watch top_n_papers
//   retraction_date   - date of retraction notice
//   retraction_reason - raw reason string from Retraction Watch
//   retraction_severity - HIGH / MEDIUM / LOW / UNKNOWN
//     HIGH   : Fabrication, Falsification, Paper Mill, Compromised Peer Review
//     MEDIUM : Plagiarism, Duplication, Concerns about Data/Results
//     LOW    : Honest error (Error in Data / Image / Text)
//   journal           - journal name
//   subject           - subject area from Retraction Watch
//
// RELATIONSHIP: (:Paper)-[:CITES]->(:Paper)
//   hop               - 1 (direct) or 2 (indirect)
//   is_influential    - from Semantic Scholar
//   raw_intent        - Semantic Scholar labels: background / methodology / result
//   classified_intent - NLP classifier output: Reliance / Mention / Critique (nullable)
//   context_sentences - array of citation context sentences (populated separately)
//   risk_score        - computed risk score (nullable until populated)
//   citation_id       - Semantic Scholar citation row identifier (added v1)
//   source_corpusid   - S2 Corpus ID of citing paper (added v1)
//   cited_corpusid    - S2 Corpus ID of cited paper (added v1)
// ============================================================

// Unique constraint on Paper.doi (also creates an index automatically)
CREATE CONSTRAINT paper_doi_unique IF NOT EXISTS
FOR (p:Paper) REQUIRE p.doi IS UNIQUE;

// Index for fast retraction lookups (core filter in both query modes)
CREATE INDEX paper_is_retracted IF NOT EXISTS
FOR (p:Paper) ON (p.is_retracted);

// Index for severity-based ranking in results
CREATE INDEX paper_severity IF NOT EXISTS
FOR (p:Paper) ON (p.retraction_severity);

// Index for intent-based filtering (Mode 2 query - populated by NLP classifier)
CREATE INDEX cites_classified_intent IF NOT EXISTS
FOR ()-[r:CITES]-() ON (r.classified_intent);

// Index for hop-distance filtering
CREATE INDEX cites_hop IF NOT EXISTS
FOR ()-[r:CITES]-() ON (r.hop);

// Index on Corpus ID - used when intent updates are delivered keyed by corpusid
CREATE INDEX paper_corpusid IF NOT EXISTS
FOR (p:Paper) ON (p.corpusid);

// Index on citation_id - used for intent + score update joins
CREATE INDEX cites_citation_id IF NOT EXISTS
FOR ()-[r:CITES]-() ON (r.citation_id);

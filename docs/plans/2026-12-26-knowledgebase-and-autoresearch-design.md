# Nirvana Knowledgebase, Theme Tracking & Autoresearch — Design Plan

**Date:** 2026-12-26 *(Revised: 2026-12-27)*
**Status:** Design proposal (awaiting approval before implementation)
**Goal:** Evolve Nirvana from a session-by-session investment research harness into a compounding, local-first research intelligence system capable of executing the full autonomous research loop:

> **Ingest primary source (earnings transcript / filing) -> Extract claims & discover broader theme -> Connect across existing knowledgebase & holdings -> Track as a living thesis -> Autoresearch follow-up hypotheses within strict cost/quality guardrails.**

---

## 1. Executive Summary & Prior Art Synthesis

Deep research across 2025–2026 agentic memory and autonomous financial research architectures converges on six design principles that fit Nirvana's local-first stack (`SQLite + DuckDB + ~/.nirvana/ + FastAPI + LiteLLM + APScheduler`) without introducing Neo4j, Kafka, or an external vector database:

| Reference System | Core Idea We Adopt | What We Deliberately Skip |
|---|---|---|
| **Karpathy `llm-wiki` & `autoresearch` (2026)** | **3-layer compiled memory** (immutable raw sources -> compiled markdown/JSON wiki -> operational schema + scheduled lint pass). Pay the LLM cost to digest a 15k-word transcript *once* so future turns compound instead of re-reading raw chunks. | Unbounded overnight loops without a dollar cap. |
| **Graphiti (Zep)** | **Bi-temporal knowledge graph edges** (`valid_from`, `valid_until`). When Q3 earnings contradict a Q1 claim, we *invalidate* the old edge and link the new one instead of overwriting — preserving an institutional audit trail of how a thesis evolved. | Neo4j / FalkorDB server requirement (we use plain SQLite edge tables). |
| **Omnigraph (`ModernRelay/omnigraph`)** | **Git-style staged writes (`proposed` -> `active` / `rejected`)** so autonomous research runs cannot silently pollute the curated graph before review, plus **strict typed ontologies** (Enum-validated node/relation schemas) and a swappable `KnowledgeStore` Protocol. | Pre-1.0 Rust + Lance graph server/sidecar dependency (breaks dual-mode SQLite/Postgres SQLAlchemy joins and adds Tauri bundling risk). |
| **HippoRAG & LightRAG** | **Dual-level retrieval (entity + theme)** + **Personalized PageRank (PPR)** over the local edge graph. A ~25-line NumPy/SciPy PPR pass on top of SQLite FTS5 surfaces 2nd-order connections (*ETN call -> grid transformer bottleneck -> VRT, GEV, MSFT capex note*) that pure keyword or vector search misses. | Heavy Microsoft GraphRAG community-summarization indexing costs. |
| **SQLite FTS5 + `sqlite-vec` + RRF** | Single-file local hybrid search: **FTS5 (BM25)** for exact tickers, metrics, and phrases, optionally fused via **Reciprocal Rank Fusion (RRF)** with `sqlite-vec` embeddings — zero infrastructure, works offline in the Tauri desktop app. | Hosted vector DBs (Pinecone, Qdrant, Weaviate). |
| **FinRobot / Dexter / TradingAgents** | **Strict separation of extraction, deterministic math, and adversarial critique:** cheap model extracts structured Pydantic JSON (quotes + falsification signals), `execute_python` persistent kernel computes every financial metric, and an adversarial Bear/Falsification check gates theme promotion. | Multi-framework orchestration bloat (AutoGen/LangGraph) — Nirvana's own harness + `delegate_task` already covers this. |

---

## 2. Free & Open Financial Data Pipelines (Zero-Paywall Stack)

A systematic autoresearch engine fails if it depends on paywalled transcript scraping. Below is the verified **free / open-access primary data stack** ranked by reliability and fit with Nirvana's existing DuckDB + Python stack.

### 2.1 Earnings Call Transcripts (Revised Free / Official Cascade)

> **Why API Ninjas was removed:** `/v1/earningstranscript` is **Premium only** (paid Developer+ plans), and API Ninjas' free tier on other endpoints explicitly prohibits caching/storing data locally—incompatible with a local-first knowledgebase.

| Priority | Source | Cost & Limits | What You Get | Nirvana Integration |
|---|---|---|---|---|
| **1 (Primary Historical & Bulk)** | **DefeatBeta Hugging Face Parquet** (`defeatbeta/yahoo-finance-data`, sourced from Yahoo Finance `/earnings-calls/`) | 100% Free, open Parquet on Hugging Face | Structured US earnings call transcripts (`symbol`, `fiscal_year`, `fiscal_quarter`, `transcript`, speakers) | Queried **directly via Nirvana's existing DuckDB** (`httpfs`, without installing `defeatbeta-api`) and cached locally into `~/.nirvana/sources/` |
| **2 (Fresh / Current-Quarter Gap)** | **Alpha Vantage** (`EARNINGS_CALL_TRANSCRIPT`) + **Optional Local Yahoo `/earnings-calls/` Fetcher** *(opt-in)* | AV: Free key (25 req/day, 5 req/min; ~15y history). Yahoo fetcher: opt-in only (subject to ToS & `429` throttling) | AV: Turn-by-turn transcript with speaker & sentiment. Yahoo opt-in: parses SvelteKit embedded JSON from `finance.yahoo.com/quote/{symbol}/earnings-calls/`, strictly write-once cached locally | Fallback chain in `providers/transcripts.py`; Yahoo fetcher disabled by default and degrades gracefully on layout change or rate limit |
| **3 / Option 4 (Always-Available Official Floor)** | **4A:** SEC EDGAR 8-K Item 2.02 + Exhibit 99.1 (`efts.sec.gov` / `data.sec.gov`) · **4B:** Local User Drop-In (PDF/MD/TXT) · **4C:** External MCP Server | 100% Free, no key, <=8 req/sec (`User-Agent` header only); zero scraping fragility | **4A:** Official day-0 earnings release, guidance tables & CFO commentary · **4B:** Any IR transcript PDF, copy-paste, or broker note · **4C:** User-connected Quartr/FMP/broker MCP transcripts | Extend `providers/sec_edgar.py` + `~/.nirvana/sources/inbox/` + existing `mcp` client |

#### Option 4 Pipeline Detail (3 Unbreakable Official Paths)
1. **Path 4A — SEC EDGAR 8-K Item 2.02 + Exhibit 99.1 (Automatic, Day-0):** Query `data.sec.gov/submissions/CIK{cik}.json` (or `efts.sec.gov`) for `8-K` filings containing Item `2.02` (*Results of Operations*) -> read the filing's `index.json` to locate `EX-99.1` (and `EX-99.2` if present) -> strip HTML via `_FilingHTMLStripper` already in `backend/app/lib/providers/sec_edgar.py` -> SHA-256 hash & archive to `~/.nirvana/sources/filings/` -> chunk into FTS5 -> extract structured claims/guidance. *(Note: Ex-99.1 provides official numbers, guidance, and prepared quotes, not analyst Q&A—making it the guaranteed floor rather than a full Q&A replacement.)*
2. **Path 4B — Local User Drop-In (`~/.nirvana/sources/inbox/` or `POST /api/knowledge/ingest`):** Drop any `.pdf`, `.md`, or `.txt` file -> extract plain text (using pure-Python `pypdf` / `pdfminer.six`, never `pymupdf`) -> split Prepared Remarks vs Q&A -> SHA-256 deduplicate -> archive & extract.
3. **Path 4C — External MCP Server Hook:** Uses Nirvana's existing `mcp` client so users with a commercial or broker transcript MCP (e.g., Quartr/FMP) can route transcripts into the exact same archive -> FTS5 -> extraction pipeline without Nirvana shipping keys or scrapers.

### 2.2 Cross-Company Theme Discovery & Ground-Truth Validation (100% Free)

This is what turns *"I read one transcript"* into *"I scanned the whole market for the broader theme"*:

| Domain | Free Source | Access / Rate Limit | Killer Autoresearch Use Case |
|---|---|---|---|
| **Market-Wide Filing Full-Text Search** | **SEC EDGAR EFTS API** (`https://efts.sec.gov/LATEST/search-index`) | Free, no key, 10 req/s | **Theme fan-out:** When ETN mentions `"transformer lead times"` or `"liquid cooling"`, run ONE EFTS boolean query across all 10-K/10-Q/8-K/Ex-99.1 filings from the last 90 days to instantly discover every other public company discussing that exact bottleneck. |
| **Institutional Positioning & Financials** | **SEC EDGAR 13F-HR / XBRL / Form 4** (`edgartools` / existing `sec_edgar.py`) | Free, no key, 10 req/s | Check whether top institutional funds (13F) or insiders (Form 4) are accumulating or exiting a newly discovered theme basket. |
| **Macro & Commodity Fundamentals** | **FRED** (already integrated), **EIA API v2**, **BLS API v2**, **Fed Beige Book & FOMC RSS** | Free (free API keys for FRED/EIA/BLS; RSS keyless) | Ground macro/energy/rate themes in hard inventory, labor, yield-curve, and regional Fed commentary instead of headlines. |
| **Global Event & Tone Velocity** | **GDELT Doc 2.0 API** (`api.gdeltproject.org/api/v2/doc/doc`) | Free, no key | Measure global news volume and sentiment shift across 100+ languages for supply-chain, tariff, or geopolitical themes. |
| **Domain-Specific Leading Indicators** | **ClinicalTrials.gov API v2**, **USPTO PatentsView API**, **arXiv API**, **OpenFIGI** | Free, no key | Track Phase 2/3 biotech catalysts, corporate patent velocity in hardware/semis, early AI research shifts, and universal identifier mapping. |

---

## 3. Target System Architecture (3-Layer Local-First Design)

```
┌─────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: IMMUTABLE RAW SOURCES (~/.nirvana/sources/)                    │
│  Transcripts (DefeatBeta/AV/Opt-in YF/Drop-in/MCP) · SEC 8-K/10-K/EFTS │
│  Fed Beige Book · RSS News · User PDFs/Notes                            │
│  -> Content-hashed (sha256), section-chunked (Prepared vs Q&A),         │
│     never edited by the agent, always citable by (doc_id, chunk_id).    │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Tool-Less Structured Extract (cheap LLM + Pydantic)
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ LAYER 2: COMPILED KNOWLEDGEBASE (SQLite FTS5 + Bi-Temporal Graph + MD)  │
│  1. kb_documents & kb_chunks (SQLite FTS5 BM25 + optional sqlite-vec)   │
│  2. kb_nodes: company | theme | claim | catalyst | risk | source        │
│     (strict typed ontology + review_status: proposed|active|rejected)   │
│  3. kb_links: typed, bi-temporal directed edges                         │
│     (valid_from, valid_until, review_status, evidence_quote, confidence)│
│  4. Compiled Living Pages (~/.nirvana/views/theme-*.json & company)     │
│     - Uses existing View schema + Track B1 live `compute` basket blocks │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ Hybrid Retrieval (FTS5 + RRF + 2-hop PPR)
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ LAYER 3: AUTONOMOUS RESEARCH & TRACKING LOOP (APScheduler + Harness)    │
│  Triggers: Post-earnings · New transcript/8-K · Signal convergence ·    │
│            User "Promote Theme" · Nightly budgeted queue drain          │
│  Worker:   research_queue -> budget-capped InvestmentAgent turn         │
│            (delegate_task + execute_python kernel + edgar_efts + kb)    │
│  Guards:   Hard $/token cap · Max depth=2 · Bear/falsification check ·  │
│            Weekly KB Lint · Signal/Theme outcome scoring (outcomes.py)  │
│  Surface:  Companion Inbox Discovery Cards + Living Theme Views         │
└─────────────────────────────────────────────────────────────────────────┘
```

### How SQLite Acts as Our Knowledge Graph (and Why Not a Separate Graph DB)
A knowledge graph is nodes (`kb_nodes`) plus typed, directed edges (`kb_links`). For a personal/small-team investment research KB (~1k–50k nodes, ~5k–200k edges), SQLite delivers graph capabilities in-process without running Neo4j or a Rust graph sidecar:
- **1-hop / k-hop traversal:** Indexed B-tree joins on `(source_node_id, relation)` and `(target_node_id, relation)` plus standard SQLite `WITH RECURSIVE` CTEs run in sub-millisecond time.
- **Lexical entry + multi-hop discovery:** Built-in SQLite **FTS5** locates seed chunks/nodes via BM25; a ~25-line **NumPy/SciPy sparse Personalized PageRank (PPR)** pass over active edges (`WHERE valid_until IS NULL AND review_status = 'active'`) surfaces 2nd-order connections in `<10 ms` and `<10 MB` RAM.
- **Unified ACID transactions:** Graph rows join cleanly with existing SQLAlchemy tables (`watchlists`, `signals`, `conversations`, `inbox_items`) in both SQLite and Postgres modes.
- **Future escape hatch:** All KB reads/writes sit behind a clean `KnowledgeStore` Python `Protocol`, so an external graph engine (e.g., `ModernRelay/omnigraph`) can be plugged in later if multi-agent scale ever exceeds ~500k active edges.

### Why This Fits Nirvana's Existing Contracts
- **Dual-mode DB (`settings.is_sqlite`):** Core relational tables (`kb_documents`, `kb_chunks`, `kb_nodes`, `kb_links`, `research_tasks`) live in SQLAlchemy + Alembic migration (works in SQLite and Postgres). FTS5 virtual table triggers gate on `settings.is_sqlite` (Postgres uses `ILIKE`/`tsvector` fallback).
- **Single-point envelopes:** New `transcript` and `edgar_efts` providers live under `backend/app/lib/providers/` and wrap once in `backend/app/lib/market_data.py`.
- **Reuses shipped Track B + Companion primitives:**
  - Persistent Python kernel (`kernel_session.py`) runs quant verification on candidate theme baskets.
  - Script-backed `compute` blocks (`ComputeBlock.jsx`) render live theme basket relative strength vs SPY inside Theme Views.
  - Locked-down headless runner (`briefing/runner.py` pattern) executes budgeted autoresearch turns.
  - Companion Inbox (`InboxItem`) surfaces discoveries asynchronously without cluttering active chat.
  - `outcomes.py` scores theme/signal performance over 30/90 days against realized prices.

---

## 4. Core Data Schemas

### 4.1 Knowledgebase Tables (`backend/app/models/knowledge.py`)

1. **`kb_documents`** — Immutable source registry
   - `id`, `user_id`, `doc_hash` (SHA-256 unique per user — idempotent ingestion), `source_kind` (`transcript` | `sec_filing` | `press_release` | `macro_release` | `user_note` | `view`), `symbol` (nullable), `title`, `period` (e.g. `2026Q4`), `published_at`, `source_url`, `file_path` (under `~/.nirvana/sources/`), `ingested_at`, `extracted_at`.
2. **`kb_chunks`** — Section-aware chunks (FTS5-indexed via `kb_chunks_fts`)
   - `id`, `document_id` (FK), `chunk_index`, `section` (`prepared_remarks` | `qa` | `risk_factors` | `mdna` | `body`), `speaker` (nullable), `content` (Text).
3. **`kb_nodes`** — Canonical entities & living concepts (strictly Enum-validated)
   - `id`, `user_id`, `node_key` (unique per user, e.g. `company:NVDA`, `theme:grid-power-bottleneck`, `claim:<short-hash>`), `node_type` (`company` | `theme` | `claim` | `catalyst` | `risk`), `label`, `summary`, `status` (`candidate` | `active` | `falsified` | `archived`), `review_status` (`proposed` | `active` | `rejected` — Omnigraph-inspired staging so autonomous runs cannot silently mutate curated KB state), `research_task_id` (nullable FK to `research_tasks`), `metadata_json` (for themes: `keywords[]`, `falsification_criteria[]`, `view_slug`, `watchlist_id`, `conviction`), `created_at`, `updated_at`.
4. **`kb_links`** — Bi-temporal typed knowledge graph edges (strictly Enum-validated)
   - `id`, `user_id`, `source_node_id` (FK), `target_node_id` (FK), `relation` (`mentions` | `supports` | `contradicts` | `exposed_to` | `supplier_of` | `customer_of` | `competitor_of` | `derived_from`), `evidence_quote` (verbatim excerpt), `document_id` (FK, provenance), `confidence` (`0.0–1.0`), `review_status` (`proposed` | `active` | `rejected`), `research_task_id` (nullable FK to `research_tasks`), `valid_from` (event date), `valid_until` (nullable — stamped when contradicted/superseded), `created_at`.
5. **`research_tasks`** — Persistent, budgeted autoresearch queue
   - `id`, `user_id`, `task_type` (`ingest_extract` | `theme_fanout` | `hypothesis_test` | `falsification_check` | `kb_lint`), `title`, `prompt`, `theme_node_id` (nullable FK), `trigger_source` (`earnings_event` | `transcript_ingest` | `signal_convergence` | `user` | `followup`), `priority` (`1–100`), `depth` (`0..2`, hard cap prevents infinite spawning), `status` (`queued` | `running` | `completed` | `failed` | `budget_capped` | `dismissed`), `budget_usd` (default `0.25`), `actual_cost_usd`, `conversation_id` (FK to `conversations` so every autonomous run is inspectable in `/logs`), `result_summary`, `created_at`, `completed_at`.

### 4.2 Structured Transcript Extraction Schema (Pydantic)

Every ingested transcript runs a **two-pass split** (Prepared Remarks + Q&A separately, because management admits bottlenecks and margin pressure under analyst Q&A pushback):

```json
{
  "symbol": "ETN",
  "period": "2026Q4",
  "guidance_deltas": [
    {"metric": "Electrical Americas Organic Growth", "direction": "raised", "detail": "Raised to 12-14% from 10-12%", "verbatim_quote": "..."}
  ],
  "candidate_themes": [
    {
      "theme_slug": "grid-transformer-bottleneck",
      "label": "Grid & Datacenter Transformer Bottleneck",
      "sentiment": "bullish",
      "novelty": "high",
      "mechanism": "AI datacenter interconnects extending utility transformer lead times past 120 weeks",
      "related_tickers": ["GEV", "VRT", "PWR", "MSFT", "NVDA"],
      "keywords": ["transformer lead times", "grid interconnect", "switchgear backlog"],
      "verbatim_quote": "..."
    }
  ],
  "entity_relations": [
    {"source": "ETN", "relation": "supplier_of", "target": "MSFT", "evidence_quote": "..."}
  ],
  "falsification_signals": [
    {
      "theme_slug": "grid-transformer-bottleneck",
      "category": "Supply Bottleneck Easing",
      "severity": "low",
      "management_statement": "...",
      "analyst_pushback": "..."
    }
  ]
}
```

---

## 5. End-to-End Walkthrough: What Happens Automatically

Imagine you hold `NVDA` and watch `VRT`. One evening, **Eaton (`ETN`)** reports Q4 earnings:

1. **Ingest (K2):** Post-earnings job pulls `ETN` Q4 transcript (via DefeatBeta Parquet -> Alpha Vantage / opt-in Yahoo `/earnings-calls/` -> SEC 8-K Ex-99.1 official floor), saves raw text immutably under `~/.nirvana/sources/transcripts/ETN_2026Q4.md`, splits Prepared Remarks vs Q&A, and indexes chunks into SQLite FTS5.
2. **Extract & Connect (K1 + K2):** A **tool-less** structured extract pass identifies *"datacenter switchgear & transformer backlog up 29% YoY, lead times >120 weeks"* and extracts candidate theme `grid-transformer-bottleneck`.
   - Hybrid KB search (FTS5 + 2-hop PPR over `kb_links`) **immediately discovers** that your existing `NVDA` research note and a `MSFT` capex signal from 3 weeks ago already reference datacenter power constraints, and `VRT` is in your watchlist!
   - System writes **staged (`review_status="proposed"`)** bi-temporal edges: `ETN --supports--> theme:grid-transformer-bottleneck` and `theme:grid-transformer-bottleneck --exposed_to--> VRT, NVDA`.
3. **Autoresearch Fan-Out (K4):** Because the new theme connects to 2+ tracked names with high novelty, the system enqueues a bounded `theme_fanout` task (`depth=1`, `budget_usd=0.25`):
   - Headless agent runs **SEC EFTS full-text search** across all 10-Q/8-K filings from the last 90 days for `"transformer lead times" OR "switchgear backlog" OR "grid interconnect"` — discovering `GEV`, `PWR`, and `HUBB` as peer beneficiaries!
   - Uses `execute_python` persistent kernel + DuckDB to compute a 6M relative-strength & margin-expansion table for the basket `[ETN, GEV, VRT, PWR, HUBB]` vs `SPY`.
   - Runs a mandatory **Bear / Falsification check** (*"What breaks this thesis? Utility capex pushouts, hyperscaler datacenter delays, or Chinese/Korean transformer capacity additions"*).
4. **Promote & Track (K3):** Agent drafts a Living Theme View (`~/.nirvana/views/theme-grid-transformer-bottleneck.json`) containing:
   - Thesis + dated evidence timeline (with verbatim transcript quotes & filing links)
   - Explicit falsification criteria
   - Live `compute` widget tracking the theme basket's relative performance vs SPY
   - Keyword list wired into `news_match.py` so future RSS headlines automatically match the theme!
5. **Surface & Commit (Companion Inbox):** Next morning, your Companion Inbox shows one crisp card (all autonomous graph writes remain isolated as `proposed` until you approve):
   > **Theme Discovered: Grid & Datacenter Transformer Bottleneck**
   > Triggered by ETN Q4 Q&A · Connected to your NVDA & VRT notes · Verified across 5 SEC filings (GEV, PWR, HUBB).
   > `[Approve & Promote Theme]` · `[Create Basket Watchlist]` · `[Queue Deep Dive]` · `[Dismiss]`

---

## 6. Guardrails Against Runaway Cost, Noise & Echo Chambers

Autonomous research fails in production in three predictable ways. Each has a concrete mechanical guardrail in this design:

1. **Hard Cost & Depth Ceilings (No Runaway Overnight Spend):**
   - Config keys (`~/.nirvana/config.json`): `autoresearch.enabled` (default `false` — opt-in!), `autoresearch.daily_budget_usd` (default `$1.50`), `autoresearch.per_task_budget_usd` (default `$0.30`), `autoresearch.max_depth` (`2`).
   - Uses a cheap/fast model for Pass 1 extraction (e.g., Haiku / Gemini Flash via OpenRouter) and reserves the frontier model only for high-novelty synthesis.
   - Before starting any queued task, the worker checks today's cumulative `actual_cost_usd` from `research_tasks` + `TurnLogger`; if over budget, marks remaining tasks `budget_capped` until tomorrow.
2. **Anti-Echo-Chamber & Falsification Discipline:**
   - Every promoted theme **must** carry at least 2 concrete `falsification_criteria`.
   - Every autoresearch turn is prompted to search explicitly for **contradicting evidence** (`relation="contradicts"`), and bi-temporal edges invalidate superseded claims instead of accumulating one-sided confirmation bias.
3. **Provenance & Outcome Grounding:**
   - Every claim in `kb_links` requires a `document_id` + `evidence_quote` (or computed script output) — zero ungrounded assertions.
   - Weekly **KB Lint** job flags: (a) active themes with no new evidence in >45 days (stale), (b) themes with unreviewed `contradicts` edges, and (c) 30/90-day realized basket return vs SPY (extending `outcomes.py`) so the system learns which theme signals actually produce alpha.

---

## 7. Security & Supply-Chain Hardening

Because an autonomous research loop ingests untrusted third-party documents and holds live LLM API keys, supply-chain and data-boundary hygiene are first-class requirements—not post-launch polish:

| Component | Risk / Known CVEs | Concrete Mitigation in Nirvana |
|---|---|---|
| **`litellm`** (`==1.89.0` pinned) | High-value target with two 2026 PyPI breaches (`1.82.7`/`1.82.8` malicious `.pth` stealer; `1.107.0` credential stealer + RAT). | Keep exact pin + drift-guard test (`docs/contributing/dependencies.md`); observe a 72h+ cooldown before upgrading; verify wheel hashes. |
| **`apscheduler`** (currently `>=3.10.0`) | **CVE-2026-149782** (`pickle.loads` RCE on persistent job stores) and **CVE-2026-31072** (serializer RCE). | **Use in-memory job store only** (never persist pickled APScheduler jobs in SQLite); store autoresearch state in plain-SQL `research_tasks` rows; pin a patched version. |
| **`duckdb`** (currently `>=1.0.0`) | **CVE-2026-58139** (extension policy bypass leaking cloud credentials via SQL); remote `httpfs` reads untrusted Parquet. | Isolate ingestion DuckDB connections from `execute_python` kernels; set `allow_unsigned_extensions = false`; never expose host AWS/API secrets inside DuckDB sessions. |
| **External transcripts & filings** (`defeatbeta`, Yahoo, PDFs) | **Indirect prompt injection** into the autonomous research loop; dataset bus-factor / DMCA risk. | Query DefeatBeta Parquet directly via DuckDB (skip adding `defeatbeta-api` dependency). **Run Pass 1 extraction with zero tools enabled** (strict Pydantic JSON output only), and stage autonomous graph mutations as `review_status="proposed"` until user approval. |
| **`curl_cffi`** (direct or via `yfinance`) | **CVE-2026-33752** & bypass **CVE-2026-144579** (SSRF via unvalidated redirects to internal IPs / metadata endpoints). | Pin patched `curl_cffi` (`>=0.15.x` with bypass fix), set `allow_redirects=False`, and strictly allowlist `finance.yahoo.com` if opt-in Yahoo fetcher is enabled. |
| **HTML parsing** (`beautifulsoup4`/`soupsieve`) | **CVE-2026-126190 / 126189 / 86000 / 49477** (ReDoS / polynomial-time CPU DoS on crafted HTML/CSS selectors). | Use Python stdlib `html.parser` (`_FilingHTMLStripper` in `sec_edgar.py`) + `json.loads()` on embedded JSON; avoid CSS selectors on untrusted HTML; enforce size/timeout caps. |
| **PDF parsing** (Option 4B drop-in) | **`pymupdf` CVE-2026-82035** (path traversal arbitrary file write via crafted `BaseFont` names) + C/C++ surface + **AGPLv3** license conflict. | **Do not use `pymupdf`.** Use pure-Python **`pypdf`** (BSD-3) or **`pdfminer.six`** (MIT) for text-only extraction with page/size caps; never extract embedded files/fonts to disk. |
| **`sqlite-vec`** (K1.5 optional) | Pre-1.0 native C extension loaded via `load_extension()` + macOS/Tauri code-signing friction. | Defer to K1.5; start K1 with built-in SQLite FTS5 + NumPy/SciPy PPR (zero new native binaries). |
| **Repo-wide `requirements.txt`** | Almost every package besides `litellm` uses unbounded `>=` ranges, exposing fresh installs/CI to instant PyPI compromises. | Add hash-locked requirements (`uv pip compile --generate-hashes` / `pip-compile --generate-hashes`) for CI, Docker, and Tauri sidecar builds + run `pip-audit` in CI. |

---

## 8. Phased Implementation Plan (4 Clean TDD Milestones)

Each milestone is independently useful, dual-mode (SQLite + Postgres), and tested with TDD before merging.

### Milestone K1 — Knowledgebase Substrate & Graph Retrieval (~2–3 sessions)
- **Backend:**
  - `backend/app/models/knowledge.py` (`KBDocument`, `KBChunk`, `KBNode`, `KBLink` with `review_status` staging + strict Enum types) + Alembic migration + SQLite FTS5 virtual table + sync triggers (`settings.is_sqlite`).
  - `backend/app/lib/knowledge/store.py` — `KnowledgeStore` Python `Protocol` + SQLAlchemy implementation: idempotent document/chunk ingestion, strict ontology node/link upsert, bi-temporal invalidation (`valid_until`), and `proposed` -> `active` / `rejected` commit workflow.
  - `backend/app/lib/knowledge/retrieval.py` — FTS5 BM25 search + optional `sqlite-vec` RRF hook + ~25-line NumPy/SciPy Personalized PageRank (PPR) multi-hop graph expansion.
  - `backend/app/lib/agent/builtin_tools/knowledge.py` — `kb` composite tool (`search`, `graph`, `upsert_node`, `link`, `invalidate`, `ingest_note`) with strict Pydantic `KBResult` + `Allow` on reads / `Ask` (or staged `proposed` writes in headless runs) on writes.
  - Backfill indexer: auto-index existing `~/.nirvana/views/*.json` and `Signal` rows into `kb_documents`/`kb_nodes` so day-1 search works immediately on your existing research!
- **Acceptance criteria:** Searching `"power bottleneck"` returns matching chunks inside note bodies *and* 2-hop graph-connected symbols/themes via PPR; contradicting a claim sets `valid_until` on the old edge without deleting history; headless writes land as `proposed` without mutating `active` nodes until approved.

### Milestone K2 — Primary Source & Transcript Ingestion Pipeline (~2 sessions)
- **Backend:**
  - `backend/app/lib/providers/edgar_efts.py` — free SEC EFTS full-text search client (`efts.sec.gov/LATEST/search-index`, rate-limited <=8 req/s, mandatory User-Agent, 8-K Item 2.02 + Exhibit 99.1 resolver).
  - `backend/app/lib/providers/transcripts.py` — revised free/official cascade: DefeatBeta Hugging Face Parquet (direct DuckDB, isolated connection) -> Alpha Vantage (if key configured) / opt-in Yahoo `/earnings-calls/` fetcher (strict domain allowlist, `allow_redirects=False`, write-once cache) -> SEC 8-K Exhibit 99.1 official floor + MCP hook. Wrapped once in `market_data.py`.
  - `backend/app/lib/knowledge/ingest.py` — section splitter (Prepared Remarks vs Q&A), pure-Python PDF/MD/TXT text extractor (`pypdf`/`pdfminer.six`), raw archival under `~/.nirvana/sources/`, **tool-less** structured Pydantic extraction pass (themes, guidance deltas, entity relations, falsification signals), and staged graph linking against existing `kb_nodes`.
  - `POST /api/knowledge/ingest` — supports both ticker/quarter fetch and local text/markdown/PDF drop-in (`~/.nirvana/sources/inbox/`).
  - Expose `filings(op="search_all", query=...)` (SEC EFTS) and `stocks(op="transcript", symbol=..., quarter=...)` to the agent.
- **Acceptance criteria:** Ingesting one transcript or 8-K Ex-99.1 (fixture or live) writes an immutable source file, populates FTS5 chunks split by Prepared Remarks / Q&A, runs a zero-tool extraction pass, and stages discovered themes against existing KB entities.

### Milestone K3 — First-Class Tracked Themes & Knowledge UI (~2 sessions)
- **Backend:**
  - Theme promotion service (`promote_theme(slug)`): commits staged `proposed` theme nodes/edges to `active`, creates/updates `~/.nirvana/views/theme-<slug>.json` (thesis, dated evidence timeline, falsification criteria, live `compute` basket performance widget), and registers theme keywords.
  - Extend `backend/app/lib/briefing/news_match.py` with **theme keyword matching** (`news_theme_links` or `kb_links`) so RSS headlines and breaking news surface on tracked themes, not just ticker symbols.
  - `GET /api/knowledge/graph`, `GET /api/knowledge/themes`, `POST /api/knowledge/themes/{slug}/promote`.
- **Frontend (Obsidian Terminal):**
  - Enhance `/research` (`ResearchIndex.jsx` + `ResearchViewer.jsx`) with a **Themes & Connections** tab showing active and proposed themes, linked symbols, `supports` vs `contradicts` evidence counts, falsification status, and a clean interactive connection list / mini-graph.
  - Optional: wire Track C1 (Agent-Editable Market Radar) so a promoted theme can pin its basket heatmap directly onto `/radar`.

### Milestone K4 — Budgeted Autoresearch Worker & KB Lint (~2 sessions)
- **Backend:**
  - `ResearchTask` model + Alembic migration + queue manager (`backend/app/lib/knowledge/autoresearch.py`).
  - Budget-capped headless runner (reusing `briefing/runner.py` locked-down pattern + `delegate_task` + `execute_python` + `kb` + `edgar_efts`) enforcing `per_task_budget_usd`, `daily_budget_usd`, `max_depth=2`, and `proposed`-only graph writes.
  - Event hooks: post-earnings job (`scheduler.py`, strictly in-memory APScheduler job store) and transcript ingestion automatically enqueue `ingest_extract` -> `theme_fanout` tasks when novelty & holdings-relevance thresholds pass.
  - Weekly **KB Lint** job: flags stale themes, unreviewed contradictions, and evaluates 30/90-day basket performance via `outcomes.py`.
  - Posts structured discovery/contradiction cards to **Companion Inbox** (`InboxItem`).
- **Frontend:**
  - Autoresearch queue & budget controls in Settings + Companion Inbox quick actions (`[Approve & Promote]`, `[Queue Deep Dive]`, `[Dismiss]`).

---

## 9. Open Decisions to Lock Before Starting K1

1. **Embeddings in K1 vs K1.5:** Start K1 with **SQLite FTS5 + NumPy/SciPy PPR** (zero new binary dependencies, works out of the box in Tauri bundling) and defer `sqlite-vec` + embeddings to K1.5? *(Recommended: Yes — avoids pre-1.0 native C extension bundling risk.)*
2. **Opt-in Yahoo `/earnings-calls/` fetcher in K2:** Include the opt-in Yahoo Finance SvelteKit JSON fetcher behind a config flag (`transcripts.yahoo_live_enabled = false` by default) alongside DefeatBeta Parquet -> Alpha Vantage -> SEC 8-K Ex-99.1, or skip live Yahoo scraping completely?
3. **Supply-chain lockfile PR:** Generate a hash-locked `requirements.lock` + `pip-audit` CI check as a small prerequisite PR before K1 (especially to pin `apscheduler`, `duckdb`, and `curl_cffi`), or fold it into K1?
4. **Build order vs Track C1 (Agent-Editable Radar):** Build **K1 -> K2 -> K3 -> K4** first, or weave **Track C1** in right after K3 so promoted themes can pin themselves onto Market Radar automatically?

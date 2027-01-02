# Primary-Source Legal Review Queue (`review-queue/`)

This directory is the **human-verified staging queue** fed by the deterministic Primary-Source Legal Farmers (`farmers/`).

## Hard Legal-Hygiene Policy

1. **Zero auto-publishing to `main`:** Farmers write **only** to `review-queue/candidates/<jurisdiction>/<slug>.{md,json}`, `review-queue/seen-index.json`, and `review-queue/PR_SUMMARY.md` on a staging branch (`farmers/weekly-review-queue`) via a **Draft Pull Request**.
2. **Official primary sources only:** Connectors query official government, court, and legislative APIs (UK National Archives Find Case Law, UK Legislation / Parliament Bills API, ECHR HUDOC, EUR-Lex CELLAR SPARQL, CourtListener v4, LegiScan, OpenStates v3, CanLII v1, compliant RSS feeds, and curated Helm CourtListener legal bundles hydrated via free CourtListener bulk CSVs, CourtListener REST API v4, or allowlisted `txcourts.gov` / `search.txcourts.gov` appellate links). CAPTCHAs, Proof-of-Work gates (e.g., BAILII Anubis), and `robots.txt` disallows (e.g., JUPORTAL `Disallow: /`) are **never** bypassed.
3. **Zero LLM synthesis & zero metadata-only fallback:** Every `primary_excerpt` is verbatim raw text extracted directly from the official API response or primary court opinion. If no verbatim primary opinion text can be retrieved from any hydration tier, the row is skipped (`missing_primary_text:<cluster_id>`) rather than synthesizing an excerpt from case metadata.
4. **Zero judge-level analytics ingestion or export (hard legal guardrail):** `farmers/sources/helm_bundle.py` hard-refuses `judges.csv` and any judge/magistrate analytics files or columns. This enforces both **France's criminal ban on judge-level analytics** (Art. 33 of *Loi n° 2019-222 du 23 mars 2019*; COJ Art. L. 111-13; CJA Art. L. 10-1; *Code pénal* Arts. 226-18, 226-24, 226-31) AND our policy keeping all US judge records and graphs strictly internal on Helm pending legal review.
5. **Hard validation gate:** `farmers/validator.py` rejects any candidate with placeholder text (`"to be confirmed"`, `"TBD"`, `"TBA"`, etc.), missing or invalid ISO `YYYY-MM-DD` dates, portal-root-only URLs, or empty official citations / docket identifiers.

## Directory Structure

```text
review-queue/
├── README.md                              # This policy & reviewer guide
├── PR_SUMMARY.md                          # Auto-generated Draft PR body for latest run
├── seen-index.json                        # Deterministic deduplication index (citations, cluster IDs, dockets, URLs, SHA-256)
└── candidates/
    └── <jurisdiction>/
        ├── <slug>.md                      # Human review card + mandatory verification checklist
        └── <slug>.json                    # Strict LegalCandidate JSON sidecar
```

## Human Reviewer Promotion Workflow

When a scheduled Draft PR (`farmers/weekly-review-queue`) arrives:

1. **Inspect `review-queue/PR_SUMMARY.md`** to review source health (`ok`, `missing_api_key`, `missing_config`, `compliance_blocked`, `robots_disallowed`, `upstream_unavailable`) and newly staged candidates.
2. **Verify each candidate card** under `review-queue/candidates/<jurisdiction>/`:
   - Confirm the `primary_url` resolves with HTTP 200 to the exact official judgment, statute, or bill (never a portal root).
   - Confirm exact decision/action date, court/bench or legislative chamber, and party alignment / procedural posture.
   - Verify verbatim pinpoint paragraphs directly in the official primary document.
   - Confirm zero PAS-label overclaim (distinguish court-found alienating behaviour / contact obstruction / statutory text from unvalidated syndrome labels).
3. **Promote or reject:**
   - **Promote:** Author the vetted entry in the canonical flat directory (`case-law/`, `case-studies/`, or `statutes/`), keep the entry recorded in `review-queue/seen-index.json`, and remove the staged candidate card once promoted.
   - **Reject / Out-of-scope:** Delete the candidate `.md`/`.json` files while keeping its identifier in `review-queue/seen-index.json` so it is not re-queued on future runs.
4. **Validate before merge:**
   ```bash
   python3 -m farmers.validator review-queue
   # Run repository preflight when present:
   [ -x bin/aa-preflight ] && bin/aa-preflight
   ```

## Helm Bundle Ingestion (`helm_bundle`)

The `helm_bundle` connector ingests curated CourtListener case manifests (`manifest.json` + `cases.csv`) via environment variables (never hardcoded paths or private IPs):

- `HELM_BUNDLE_DIR` or `HELM_BUNDLE_URL` — local synced bundle directory or HTTP(S) base URL (when neither is set, `helm_bundle` skips cleanly with `status="missing_config"`).
- `COURTLISTENER_BULK_OPINIONS_PATH` — optional local Free Law Project CourtListener bulk `opinions-*.csv` / `.csv.bz2` / `.csv.gz` file for **Tier 1** zero-token, single-pass streaming verbatim text hydration (alongside optional pre-hydrated `<HELM_BUNDLE_DIR>/opinions/<cluster_id>.txt` or `.jsonl` files).
- `COURTLISTENER_API_TOKEN` — optional CourtListener REST API v4 token for **Tier 2** lazy hydration when Tier 1 misses (never logged or leaked).
- **Tier 3** falls back to allowlisted official Texas judicial links (`txcourts.gov` / `*.txcourts.gov`) via `farmers/http_client.py` respecting `robots.txt` and anti-bot refusal rules.
- **Deduplication:** `review-queue/seen-index.json` tracks `courtlistener_cluster_ids` (extracted from CourtListener opinion URLs, YAML frontmatter `courtlistener_cluster_id`, `CourtListener Cluster <id>` citations, and `cl-<id>` candidate IDs). Passing `--dedup` (enabled by default) skips already-seen clusters before text hydration.

## Local CLI Commands

```bash
# Dry-run all zero-key official sources (writes nothing)
python3 -m farmers run --sources free --dry-run --since-days 30 --max-per-source 10

# Run all 11 sources (key-gated and unconfigured bundle connectors skip cleanly)
python3 -m farmers run --sources all --dry-run --since-days 30 --max-per-source 10

# Run Helm bundle connector with local bulk CSV hydration and pre-hydration dedup
HELM_BUNDLE_DIR=/path/to/helm-bundle \
COURTLISTENER_BULK_OPINIONS_PATH=/path/to/opinions-bulk.csv.bz2 \
python3 -m farmers run --sources helm_bundle --since-days 0 --max-per-source 25 --dedup --dry-run

# Validate all JSON sidecars currently staged in review-queue/
python3 -m farmers validate --queue-dir review-queue
```

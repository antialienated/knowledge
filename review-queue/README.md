# Primary-Source Legal Review Queue (`review-queue/`)

This directory is the **human-verified staging queue** fed by the deterministic Primary-Source Legal Farmers (`farmers/`).

## Hard Legal-Hygiene Policy

1. **Zero auto-publishing to `main`:** Farmers write **only** to `review-queue/candidates/<jurisdiction>/<slug>.{md,json}`, `review-queue/seen-index.json`, and `review-queue/PR_SUMMARY.md` on a staging branch (`farmers/weekly-review-queue`) via a **Draft Pull Request**.
2. **Official primary sources only:** Connectors query official government, court, and legislative APIs (UK National Archives Find Case Law, UK Legislation / Parliament Bills API, ECHR HUDOC, EUR-Lex CELLAR SPARQL, CourtListener v4, LegiScan, OpenStates v3, CanLII v1, and compliant RSS feeds). CAPTCHAs, Proof-of-Work gates (e.g., BAILII Anubis), and `robots.txt` disallows (e.g., JUPORTAL `Disallow: /`) are **never** bypassed.
3. **Zero LLM synthesis in staging cards:** Every `primary_excerpt` is verbatim raw text extracted directly from the official API response.
4. **Hard validation gate:** `farmers/validator.py` rejects any candidate with placeholder text (`"to be confirmed"`, `"TBD"`, `"TBA"`, etc.), missing or invalid ISO `YYYY-MM-DD` dates, portal-root-only URLs, or empty official citations / docket identifiers.

## Directory Structure

```text
review-queue/
├── README.md                              # This policy & reviewer guide
├── PR_SUMMARY.md                          # Auto-generated Draft PR body for latest run
├── seen-index.json                        # Deterministic deduplication index (citations, dockets, URLs, SHA-256)
└── candidates/
    └── <jurisdiction>/
        ├── <slug>.md                      # Human review card + mandatory verification checklist
        └── <slug>.json                    # Strict LegalCandidate JSON sidecar
```

## Human Reviewer Promotion Workflow

When a scheduled Draft PR (`farmers/weekly-review-queue`) arrives:

1. **Inspect `review-queue/PR_SUMMARY.md`** to review source health (`ok`, `missing_api_key`, `robots_disallowed`, `upstream_unavailable`) and newly staged candidates.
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

## Local CLI Commands

```bash
# Dry-run all zero-key official sources (writes nothing)
python3 -m farmers run --sources free --dry-run --since-days 30 --max-per-source 10

# Run all 10 sources (key-gated connectors skip cleanly with "missing_api_key" if env vars are unset)
python3 -m farmers run --sources all --dry-run --since-days 30 --max-per-source 10

# Validate all JSON sidecars currently staged in review-queue/
python3 -m farmers validate --queue-dir review-queue
```

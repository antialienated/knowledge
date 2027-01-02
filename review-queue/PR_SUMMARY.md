# Primary-Source Legal Farmers — Human Review Queue Summary

- **Generated (UTC):** `2027-01-02T00:35:31Z`
- **Lookback Window:** last `90` day(s)
- **Newly Queued Candidates:** `9`
- **Duplicates Skipped:** `0`
- **Rejected by Legal-Hygiene Validator:** `0`

> **Policy:** This Draft PR ONLY stages primary-source candidates under `review-queue/candidates/`.
> Zero entries are auto-published to `case-law/`, `case-studies/`, or `statutes/`. Every promoted entry requires human legal verification.

## Official Source Run Status

| Source | Status | HTTP | Candidates Fetched | Notes |
| --- | --- | --- | ---: | --- |
| `uk_tna` (UK National Archives Find Case Law) | `ok` | 200 | 3 | Fetched 3 UK TNA case law candidate(s) |
| `uk_leg` (UK Legislation & Parliament Bills) | `ok` | 200 | 0 | Fetched 0 UK legislation/bill candidate(s) (with 2 upstream warning(s); e.g. legislation.gov.uk maintenance) |
| `hudoc` (ECHR HUDOC Official Query API) | `ok` | 200 | 5 | Fetched 5 HUDOC Article 8 judgment(s) within 90d window (query total: 621) |
| `eurlex` (EUR-Lex CELLAR SPARQL (CJEU / Brussels II-ter)) | `ok` | 200 | 1 | Fetched 1 EUR-Lex/CJEU Brussels II candidate(s) within 90d window |
| `juportal` (Belgium JUPORTAL (FPS Justice)) | `robots_disallowed` | 200 | 0 | Skipped compliantly: disallowed by https://juportal.be/robots.txt for User-Agent AntiAlienate-LegalFarmers/0.1 (+https://github.com/antialienated/knowledge; primary-source-legal-monitor). JUPORTAL exposes no public REST API and restricts automated crawling to DG_JUSTICE_CRAWLER. Export a human-configured JUPORTAL RSS alert and pass its path via JUPORTAL_FEED_PATH to ingest Belgian ECLI decisions. |
| `fcfcoa` (Australia FCFCOA / Federal Court Judgments RSS) | `robots_disallowed` | — | 0 | Skipped compliantly (anti-bot/robots gate, never bypassed): anti-bot challenge on https://www.judgments.fedcourt.gov.au/robots.txt (HTTP 403). Supply FCFCOA_FEED_PATH from an AU-hosted or authorized feed if needed. |

## Newly Queued Candidates for Human Review

| Jurisdiction | Date | Citation | Docket / App No | Source | Review Card | Primary URL |
| --- | --- | --- | --- | --- | --- | --- |
| `uk` | `2026-10-14` | `[2026] EWFC 300 (B)` | `ewfc/b/2026/300` | `uk_tna` | `review-queue/candidates/uk/2026-10-14-2026-ewfc-300-b-qr-v-st.md` | [official](https://caselaw.nationalarchives.gov.uk/ewfc/b/2026/300) |
| `uk` | `2026-11-02` | `[2026] EWHC 3151 (Fam)` | `ewhc/fam/2026/3151` | `uk_tna` | `review-queue/candidates/uk/2026-11-02-2026-ewhc-3151-fam-dl-v-na.md` | [official](https://caselaw.nationalarchives.gov.uk/ewhc/fam/2026/3151) |
| `uk` | `2026-10-22` | `[2026] EWHC 2668 (Fam)` | `ewhc/fam/2026/2668` | `uk_tna` | `review-queue/candidates/uk/2026-10-22-2026-ewhc-2668-fam-b-v-g-test-for-appeal.md` | [official](https://caselaw.nationalarchives.gov.uk/ewhc/fam/2026/2668) |
| `echr` | `2026-12-17` | `ECLI:CE:ECHR:2026:1217JUD002713723` | `27137/23` | `hudoc` | `review-queue/candidates/echr/2026-12-17-ecli-ce-echr-2026-1217jud002713723-case-of-bevan-and-others-v-the-czech-republi.md` | [official](https://hudoc.echr.coe.int/eng?i=001-254053) |
| `echr` | `2026-12-17` | `ECLI:CE:ECHR:2026:1217JUD002271625` | `22716/25` | `hudoc` | `review-queue/candidates/echr/2026-12-17-ecli-ce-echr-2026-1217jud002271625-case-of-a-and-others-v-slovakia.md` | [official](https://hudoc.echr.coe.int/eng?i=001-254054) |
| `echr` | `2026-12-17` | `ECLI:CE:ECHR:2026:1217JUD001766020` | `17660/20` | `hudoc` | `review-queue/candidates/echr/2026-12-17-ecli-ce-echr-2026-1217jud001766020-case-of-cammarata-and-others-v-italy.md` | [official](https://hudoc.echr.coe.int/eng?i=001-254049) |
| `echr` | `2026-12-15` | `ECLI:CE:ECHR:2026:1215JUD002126222` | `21262/22` | `hudoc` | `review-queue/candidates/echr/2026-12-15-ecli-ce-echr-2026-1215jud002126222-case-of-mammadov-v-azerbaijan.md` | [official](https://hudoc.echr.coe.int/eng?i=001-254040) |
| `echr` | `2026-12-10` | `ECLI:CE:ECHR:2026:1210JUD003849621` | `38496/21` | `hudoc` | `review-queue/candidates/echr/2026-12-10-ecli-ce-echr-2026-1210jud003849621-case-of-q-v-croatia.md` | [official](https://hudoc.echr.coe.int/eng?i=001-253953) |
| `eu` | `2026-11-25` | `CELEX:32026R2699` | `CELEX:32026R2699` | `eurlex` | `review-queue/candidates/eu/2026-11-25-celex-32026r2699-regulation-eu-2026-2699-of-the-european-parliament-and-of-the.md` | [official](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32026R2699) |

## Reviewer Instructions

1. Open each review card under `review-queue/candidates/<jurisdiction>/`.
2. Complete every checkbox in the **Human Verification Checklist** against the official primary URL.
3. Promote verified entries manually into `case-law/`, `case-studies/`, or `statutes/` with full verbatim pinpoint citations, and run repository validation (`python3 -m farmers.validator review-queue` and `bin/aa-preflight` when available).
4. Never merge unverified staging cards directly into production knowledge directories.

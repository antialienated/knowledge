"""Render human-verified review cards, JSON sidecars, and Draft PR summaries."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from farmers.models import LegalCandidate, SourceRunResult, slugify, utc_now_iso


@dataclass(frozen=True)
class QueuedArtifact:
    candidate: LegalCandidate
    markdown_path: Path
    json_path: Path


def render_candidate_markdown(candidate: LegalCandidate) -> str:
    """Render a staging Markdown review card with a mandatory Human Verification Checklist."""
    terms_inline = ", ".join(f"`{t}`" for t in candidate.matched_terms)
    excerpt_lines = [
        f"> {line}" if line.strip() else ">"
        for line in candidate.primary_excerpt.strip().splitlines()
    ]
    excerpt_block = "\n".join(excerpt_lines)

    safe_title = candidate.title.replace('"', '\\"')
    safe_citation = candidate.official_citation.replace('"', '\\"')
    safe_docket = candidate.docket_or_app_no.replace('"', '\\"')
    safe_court = candidate.court_or_body.replace('"', '\\"')

    return f"""---
candidate_id: "{candidate.candidate_id}"
source_api: "{candidate.source_api}"
kind: "{candidate.kind}"
jurisdiction: "{candidate.jurisdiction}"
court_or_body: "{safe_court}"
title: "{safe_title}"
official_citation: "{safe_citation}"
docket_or_app_no: "{safe_docket}"
decision_or_action_date: "{candidate.decision_or_action_date}"
primary_url: "{candidate.primary_url}"
content_sha256: "{candidate.content_sha256}"
fetched_at: "{candidate.fetched_at}"
verification_status: "{candidate.verification_status}"
---

# {candidate.title}

> **STAGING CANDIDATE — PENDING HUMAN LEGAL VERIFICATION**
> This card was harvested deterministically from an official primary-source API (`{candidate.source_api}`).
> It MUST NOT be merged directly into `case-law/`, `case-studies/`, or `statutes/` until every item in the Human Verification Checklist below is completed.

## Primary-Source Metadata

| Field | Value |
| --- | --- |
| **Candidate ID** | `{candidate.candidate_id}` |
| **Source API** | `{candidate.source_api}` |
| **Kind** | `{candidate.kind}` |
| **Jurisdiction** | `{candidate.jurisdiction}` |
| **Court / Body** | {candidate.court_or_body} |
| **Official Citation** | `{candidate.official_citation}` |
| **Docket / Application / Bill ID** | `{candidate.docket_or_app_no}` |
| **Decision / Action Date** | `{candidate.decision_or_action_date}` |
| **Primary URL** | <{candidate.primary_url}> |
| **Matched Terms** | {terms_inline} |
| **Content SHA-256** | `{candidate.content_sha256}` |
| **Fetched At (UTC)** | `{candidate.fetched_at}` |
| **Verification Status** | `{candidate.verification_status}` |

## Verbatim Primary-Source Excerpt

*(Raw text extracted directly from the official API payload — zero LLM synthesis.)*

{excerpt_block}

## Human Verification Checklist (Mandatory Before Promotion)

- [ ] **Primary URL HTTP 200 verified:** Link opens the exact official court judgment or legislative record (not a portal homepage or broken redirect).
- [ ] **Exact date & court/bench verified:** Decision/action date (`{candidate.decision_or_action_date}`), court/chamber/legislative body, and panel/sponsor match the official primary document.
- [ ] **Party alignment & procedural posture verified:** Appellant/respondent or statutory amendment posture is accurately stated with no misattribution or omitted appeal reversal.
- [ ] **Verbatim pinpoint paragraphs checked:** Exact paragraph/section numbers and verbatim quotes are independently verified against the full official text before drafting any KB entry.
- [ ] **No PAS-label overclaim:** Analysis distinguishes court-found alienating behaviour / contact obstruction / statutory factors from unvalidated "Parental Alienation Syndrome" claims.
- [ ] **Deduplication confirmed:** Checked that no overlapping entry already exists in `case-law/`, `case-studies/`, `statutes/`, or `quarantine/`.
- [ ] **Reviewer sign-off:** `@reviewer-handle` — Date: `YYYY-MM-DD`
"""


def write_candidate_to_queue(candidate: LegalCandidate, queue_dir: Path) -> QueuedArtifact:
    """Write `<queue_dir>/candidates/<jurisdiction>/<slug>.{md,json}`."""
    jurisdiction_dir = queue_dir / "candidates" / slugify(candidate.jurisdiction, max_len=40)
    jurisdiction_dir.mkdir(parents=True, exist_ok=True)

    slug = slugify(
        f"{candidate.decision_or_action_date}-{candidate.official_citation}-{candidate.title}",
        max_len=90,
    )
    md_path = jurisdiction_dir / f"{slug}.md"
    json_path = jurisdiction_dir / f"{slug}.json"

    # Avoid filename collision if two distinct candidates share a truncated slug
    if json_path.exists():
        short_hash = candidate.content_sha256[:8]
        md_path = jurisdiction_dir / f"{slug}-{short_hash}.md"
        json_path = jurisdiction_dir / f"{slug}-{short_hash}.json"

    md_path.write_text(render_candidate_markdown(candidate), encoding="utf-8")
    json_path.write_text(candidate.to_json(indent=2), encoding="utf-8")
    return QueuedArtifact(candidate=candidate, markdown_path=md_path, json_path=json_path)


def render_pr_summary(
    *,
    source_results: Iterable[SourceRunResult],
    queued_artifacts: list[QueuedArtifact],
    rejected_count: int,
    duplicate_count: int,
    since_days: int,
    generated_at: str | None = None,
) -> str:
    """Generate `review-queue/PR_SUMMARY.md` for the scheduled Draft PR body."""
    ts = generated_at or utc_now_iso()
    results_list = list(source_results)

    lines: list[str] = [
        "# Primary-Source Legal Farmers — Human Review Queue Summary",
        "",
        f"- **Generated (UTC):** `{ts}`",
        f"- **Lookback Window:** last `{since_days}` day(s)",
        f"- **Newly Queued Candidates:** `{len(queued_artifacts)}`",
        f"- **Duplicates Skipped:** `{duplicate_count}`",
        f"- **Rejected by Legal-Hygiene Validator:** `{rejected_count}`",
        "",
        "> **Policy:** This Draft PR ONLY stages primary-source candidates under `review-queue/candidates/`.",
        "> Zero entries are auto-published to `case-law/`, `case-studies/`, or `statutes/`. Every promoted entry requires human legal verification.",
        "",
        "## Official Source Run Status",
        "",
        "| Source | Status | HTTP | Candidates Fetched | Notes |",
        "| --- | --- | --- | ---: | --- |",
    ]

    for res in results_list:
        http_str = str(res.http_status) if res.http_status is not None else "—"
        note = (res.message or "—").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| `{res.source_id}` ({res.display_name}) | `{res.status}` | {http_str} | {len(res.candidates)} | {note} |"
        )

    lines.extend(["", "## Newly Queued Candidates for Human Review", ""])
    if not queued_artifacts:
        lines.append("_No new candidates queued in this run._")
    else:
        lines.extend(
            [
                "| Jurisdiction | Date | Citation | Docket / App No | Source | Review Card | Primary URL |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for art in queued_artifacts:
            c = art.candidate
            rel_card = art.markdown_path.as_posix()
            if "review-queue/" in rel_card:
                rel_card = rel_card[rel_card.index("review-queue/") :]
            lines.append(
                f"| `{c.jurisdiction}` | `{c.decision_or_action_date}` | `{c.official_citation}` "
                f"| `{c.docket_or_app_no}` | `{c.source_api}` | `{rel_card}` | [official]({c.primary_url}) |"
            )

    lines.extend(
        [
            "",
            "## Reviewer Instructions",
            "",
            "1. Open each review card under `review-queue/candidates/<jurisdiction>/`.",
            "2. Complete every checkbox in the **Human Verification Checklist** against the official primary URL.",
            "3. Promote verified entries manually into `case-law/`, `case-studies/`, or `statutes/` with full verbatim pinpoint citations, and run repository validation (`python3 -m farmers.validator review-queue` and `bin/aa-preflight` when available).",
            "4. Never merge unverified staging cards directly into production knowledge directories.",
            "",
        ]
    )
    return "\n".join(lines)


def write_pr_summary(queue_dir: Path, content: str) -> Path:
    """Write `review-queue/PR_SUMMARY.md`."""
    queue_dir.mkdir(parents=True, exist_ok=True)
    summary_path = queue_dir / "PR_SUMMARY.md"
    summary_path.write_text(content, encoding="utf-8")
    return summary_path

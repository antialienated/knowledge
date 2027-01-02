"""CLI entry point for Primary-Source Legal Farmers.

Usage:
    python3 -m farmers run \\
      --sources all|free|uk_tna,uk_leg,hudoc,eurlex,juportal,courtlistener,legiscan,openstates,canlii,fcfcoa,helm_bundle \\
      --dry-run --since-days 30 --max-per-source 10 --dedup

    python3 -m farmers validate --queue-dir review-queue
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
from typing import Any

from farmers.dedup import RepoDeduplicator
from farmers.http_client import PoliteHttpClient
from farmers.models import LegalCandidate, SourceRunResult, utc_now_iso
from farmers.queue_writer import (
    QueuedArtifact,
    render_pr_summary,
    write_candidate_to_queue,
    write_pr_summary,
)
from farmers.sources import ALL_SOURCE_IDS, resolve_sources
from farmers.sources.base import BaseSource
from farmers.validator import validate_candidate, validate_queue_directory


@dataclass
class RunReport:
    started_at: str
    dry_run: bool
    since_days: int
    max_per_source: int
    source_results: list[SourceRunResult] = field(default_factory=list)
    accepted_candidates: list[LegalCandidate] = field(default_factory=list)
    queued_artifacts: list[QueuedArtifact] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[dict[str, Any]] = field(default_factory=list)
    pr_summary_path: Path | None = None
    scanned_repo_dirs: list[str] = field(default_factory=list)
    indexed_repo_files: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "dry_run": self.dry_run,
            "since_days": self.since_days,
            "max_per_source": self.max_per_source,
            "scanned_repo_dirs": self.scanned_repo_dirs,
            "indexed_repo_files": self.indexed_repo_files,
            "sources": [r.to_summary_dict() for r in self.source_results],
            "totals": {
                "fetched": sum(len(r.candidates) for r in self.source_results),
                "accepted": len(self.accepted_candidates),
                "queued": len(self.queued_artifacts),
                "duplicates_skipped": len(self.duplicates),
                "rejected_by_validator": len(self.rejected),
            },
            "accepted_candidates": [c.to_dict() for c in self.accepted_candidates],
            "duplicates": self.duplicates,
            "rejected": self.rejected,
            "pr_summary_path": str(self.pr_summary_path) if self.pr_summary_path else None,
        }


def execute_run(
    *,
    sources: list[BaseSource],
    repo_root: Path,
    queue_dir: Path,
    since_days: int = 30,
    max_per_source: int = 10,
    dry_run: bool = False,
    pre_dedup: bool = True,
    http_client: PoliteHttpClient | None = None,
) -> RunReport:
    """Run all selected official connectors through validation, dedup, and staging queue."""
    client = http_client or PoliteHttpClient()
    dedup = RepoDeduplicator(repo_root=repo_root, seen_index_path=queue_dir / "seen-index.json")

    report = RunReport(
        started_at=utc_now_iso(),
        dry_run=dry_run,
        since_days=since_days,
        max_per_source=max_per_source,
        scanned_repo_dirs=list(dedup.scanned_dirs),
        indexed_repo_files=dedup.indexed_files,
    )

    for source in sources:
        if pre_dedup and getattr(source, "supports_cluster_pre_dedup", False):
            result = source.fetch(  # type: ignore[call-arg]
                since_days=since_days,
                max_items=max_per_source,
                http_client=client,
                known_cluster_ids=dedup.courtlistener_cluster_ids,
            )
        else:
            result = source.fetch(
                since_days=since_days,
                max_items=max_per_source,
                http_client=client,
            )
        report.source_results.append(result)

        for cand in result.candidates:
            val = validate_candidate(cand)
            if not val.valid:
                report.rejected.append(
                    {
                        "candidate_id": cand.candidate_id,
                        "source_api": cand.source_api,
                        "title": cand.title,
                        "errors": list(val.errors),
                    }
                )
                continue

            dup = dedup.check(cand)
            if dup.is_duplicate:
                report.duplicates.append(
                    {
                        "candidate_id": cand.candidate_id,
                        "source_api": cand.source_api,
                        "official_citation": cand.official_citation,
                        "reason": dup.reason,
                        "matched_value": dup.matched_value,
                    }
                )
                continue

            dedup.record(cand)
            report.accepted_candidates.append(cand)
            if not dry_run:
                artifact = write_candidate_to_queue(cand, queue_dir)
                report.queued_artifacts.append(artifact)

    if not dry_run:
        dedup.save_seen_index()
        summary_md = render_pr_summary(
            source_results=report.source_results,
            queued_artifacts=report.queued_artifacts,
            rejected_count=len(report.rejected),
            duplicate_count=len(report.duplicates),
            since_days=since_days,
        )
        report.pr_summary_path = write_pr_summary(queue_dir, summary_md)

    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m farmers",
        description="Official Primary-Source Legal Farmers & Human-Verified Review Queue",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run primary-source legal farmers")
    run_p.add_argument(
        "--sources",
        default="all",
        help=f"Source preset ('all', 'free', 'keyed') or comma-separated list from: {', '.join(ALL_SOURCE_IDS)}",
    )
    run_p.add_argument(
        "--since-days",
        type=int,
        default=30,
        help="Lookback window in days (0 disables cutoff; default: 30)",
    )
    run_p.add_argument(
        "--max-per-source",
        type=int,
        default=10,
        help="Maximum candidates to collect per source (default: 10)",
    )
    run_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Run live queries, validation, and dedup without writing review-queue files",
    )
    run_p.add_argument(
        "--dedup",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pre-filter known CourtListener cluster IDs before text hydration (default: enabled)",
    )
    run_p.add_argument(
        "--repo-root",
        default=".",
        help="Repository root directory to scan for deduplication (default: '.')",
    )
    run_p.add_argument(
        "--queue-dir",
        default="review-queue",
        help="Staging review queue directory (default: 'review-queue')",
    )
    run_p.add_argument(
        "--json-out",
        default="",
        help="Optional path to write full JSON run report",
    )

    val_p = sub.add_parser("validate", help="Validate staged review-queue candidates")
    val_p.add_argument(
        "--queue-dir",
        default="review-queue",
        help="Staging review queue directory (default: 'review-queue')",
    )
    return parser


def _print_run_summary(report: RunReport) -> None:
    mode = "DRY-RUN" if report.dry_run else "STAGING-WRITE"
    print(f"=== Primary-Source Legal Farmers ({mode}) ===")
    print(
        f"Lookback: {report.since_days}d | Max/source: {report.max_per_source} | "
        f"Dedup scanned {report.indexed_repo_files} file(s) across {report.scanned_repo_dirs}"
    )
    print()
    for res in report.source_results:
        http_s = f"HTTP {res.http_status}" if res.http_status is not None else "n/a"
        print(
            f"  [{res.status:<20}] {res.source_id:<14} ({http_s:<8}) "
            f"fetched={len(res.candidates):<2} | {res.message}"
        )
    print()
    print(
        f"Totals: fetched={sum(len(r.candidates) for r in report.source_results)} "
        f"accepted={len(report.accepted_candidates)} "
        f"queued={len(report.queued_artifacts)} "
        f"duplicates={len(report.duplicates)} "
        f"rejected={len(report.rejected)}"
    )
    if report.accepted_candidates:
        print("\nAccepted sample candidates:")
        for cand in report.accepted_candidates[:15]:
            print(
                f"  - [{cand.source_api}/{cand.jurisdiction}] {cand.decision_or_action_date} "
                f"| {cand.official_citation} | {cand.title[:70]} | {cand.primary_url}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "validate":
        checked, failures = validate_queue_directory(Path(args.queue_dir))
        if failures:
            print(f"VALIDATION FAILED: {len(failures)}/{checked} invalid file(s)", file=sys.stderr)
            for path, errs in failures:
                print(f"  - {path}: {'; '.join(errs)}", file=sys.stderr)
            return 1
        print(f"VALIDATION PASSED: {checked} candidate file(s) valid.")
        return 0

    try:
        sources = resolve_sources(args.sources)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    repo_root = Path(args.repo_root).resolve()
    queue_dir = Path(args.queue_dir)
    if not queue_dir.is_absolute():
        queue_dir = repo_root / queue_dir

    report = execute_run(
        sources=sources,
        repo_root=repo_root,
        queue_dir=queue_dir,
        since_days=args.since_days,
        max_per_source=args.max_per_source,
        dry_run=args.dry_run,
        pre_dedup=args.dedup,
    )
    _print_run_summary(report)

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

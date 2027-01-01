# AntiAlienate — Open-Source Parental Alienation Knowledge Base

> Primary-source legal references, deeply investigated judicial case studies, step-by-step parent playbooks, clinical & evidentiary guides, jurisdiction overviews, practitioner directories, and shareable CC-BY-4.0 infographics. **Open-source. Free. No paywall. [CC BY 4.0](LICENSE) / [CC0 1.0 data](LICENSE-DATA).**

Maintained by [AntiAlienate](https://antialienate.com) · Canonical repository: [`antialienated/knowledge`](https://github.com/antialienated/knowledge) · See [ARCHITECTURE.md](ARCHITECTURE.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Start here

| If you are… | Go to |
|---|---|
| **A parent who just lost contact** | [First 90 Days](playbooks/first-90-days.md) and [Templates](templates/README.md) |
| **Preparing for a court hearing** | [Court Prep Checklist](playbooks/court-prep-checklist.md), [Court Bundle Structure](templates/court-bundle-structure.md), [Landmark Cases](landmark-cases/README.md) |
| **Navigating reunification & two healthy parents** | [Reunification & Two Healthy Parents Reference Pack](playbooks/reunification-two-parents-playbook.md) and [Reunification Therapy](playbooks/reunification-therapy.md) |
| **Tracking UK FJC Guidance & Parliament (2024–2026)** | [UK FJC & Parliament Status (2024–2026)](evidence/uk-fjc-parliament-alienating-behaviours-2026.md) and [UK FJC Guidance 2024](evidence/uk-fjc-guidance-2024.md) |
| **Facing a forensic evaluation** | [Evaluator Selection](playbooks/evaluator-selection.md) |
| **Accused of alienating** | [Accused of Alienation](playbooks/accused-of-alienation.md) |
| **In a cross-border / Hague case** | [Cross-Border / Hague Playbook](playbooks/cross-border-hague.md) |
| **In a case involving DV and PA allegations** | [PA + Domestic Violence](playbooks/pa-and-domestic-violence.md) |
| **Needing the vocabulary** | [Glossary](glossary/glossary.md) |
| **Understanding the field's debate** | [Recognition vs. Critique](the-debate/recognition-vs-critique.md) |
| **Reading structured judicial case studies** | [Case Studies](case-studies/README.md) (`case-studies/index.json`) |
| **Browsing case law & statutes by jurisdiction** | [Case Law](case-law/README.md) (`case-law/index.json`) and [2024–2026 Rulings](case-law/2024-2026-rulings.md) |
| **Looking for shareable educational cards** | [Infographics](infographics/README.md) — 38 CC-BY-4.0 knowledge cards |

## Canonical Repository Structure

| Directory | Contents | Machine-readable index |
|---|---|---|
| [`case-studies/`](case-studies/README.md) | 38 JSON-canonical judicial case studies + comparative matrices | [`case-studies/index.json`](case-studies/index.json) |
| [`case-law/`](case-law/README.md) | 299 case-law & statutory entries across 82 normalized jurisdictions + `2024-2026-rulings.md` | [`case-law/index.json`](case-law/index.json) |
| [`jurisdictions/`](jurisdictions/README.md) | 359 per-jurisdiction legal-reference guides | Listed in [`manifest.json`](manifest.json) |
| [`practitioners/`](practitioners/README.md) | Structured lawyer & therapist research directories with documented exclusions | [`lawyers/index.json`](practitioners/lawyers/index.json), [`therapists/index.json`](practitioners/therapists/index.json) |
| [`evidence/`](evidence/README.md) | 29 cross-jurisdictional doctrinal & evidentiary synthesis guides | Listed in [`manifest.json`](manifest.json) |
| [`playbooks/`](playbooks/README.md) | 13 practical parent & litigation playbooks | Listed in [`manifest.json`](manifest.json) |
| [`statutes/`](statutes/) | 5 deep-dive statutory analyses | Listed in [`manifest.json`](manifest.json) |
| [`clinical/`](clinical/README.md) | 5 clinical frameworks & assessment instruments | Listed in [`manifest.json`](manifest.json) |
| [`templates/`](templates/README.md) | 9 court & documentation templates | Listed in [`manifest.json`](manifest.json) |
| [`research/`](research/README.md) | 23 peer-reviewed research summaries | — |
| [`posts/`](posts/) | 154 educational articles mirrored from antialienate.com | — |
| [`infographics/`](infographics/README.md) | 38 CC-BY-4.0 educational PNG cards (1200×630) | — |
| [`schemas/`](schemas/) | Draft-07 JSON Schemas (`case-study`, `jurisdiction`, `practitioner`) | [`manifest.json`](manifest.json) |
| [`data/`](data/README.md) | CC0 1.0 CSV dataset schemas (`books`, `cases`, `jurisdictions`, `papers`, `statutes`) | — |
| [`tools/`](tools/README.md) | Directory of free authoritative legal-research databases | — |
| [`bin/`](bin/) | `aa-build`, `aa-preflight`, `aa-exclusions`, `aa-autolink` | — |

## Machine-Readable Discovery

Downstream consumers (`mcp.antialienate.com`, Liena RAG, research pipelines) walk [`manifest.json`](manifest.json) and per-collection `index.json` files. Entries in `quarantine/`, entries with `status: quarantined`, and unverified farmer candidates in `review-queue/` are automatically excluded from `manifest.json` and all live indexes.

## Local Validation

```bash
pip install -r requirements.txt
python bin/aa-build validate
python bin/aa-build refs --strict
python bin/aa-build check-placeholders
python -m unittest discover -s tests -v
```

## License & Attribution

- Content & structured records: **[CC BY 4.0](LICENSE)** — attribute to [AntiAlienate.com](https://www.antialienate.com).
- Tabular datasets (`data/`): **[CC0 1.0 Public Domain](LICENSE-DATA)**.

# Contributing to the AntiAlienate Knowledge Base

This repository's credibility rests on a single principle: **every load-bearing claim must be traceable to a primary source**. Contributors and maintainers alike must follow the editorial standards below.

---

## 1. Always link to original sources

For every factual claim, citation, statistic, judgment, or expert opinion:

- **Provide a working URL** to the primary source (judgment text, peer-reviewed paper, statute, official guidance, named-reporter article).
- **No paywalled-only sources** without an open-access alternative or accurate quotation.
- **Verify the URL resolves** at time of writing. If it disappears later, treat as link rot and update.
- **Cite verbatim** for load-bearing language. Do not paraphrase courts, statutes, or peer-reviewed conclusions when the exact wording matters.
- **No invented details**. If you can't verify a name, citation, date, or holding from a primary source, mark it `**not publicly confirmed**` and explain why (never ship `"to be confirmed"` inside a `verbatim_quotes` block).

### What counts as a primary source

| Topic | Primary source |
|---|---|
| Court judgment | The judgment itself ([UK National Archives](https://caselaw.nationalarchives.gov.uk/) / [CanLII](https://www.canlii.org/) / [AustLII](https://www.austlii.edu.au/) / [HUDOC](https://hudoc.echr.coe.int/) / [CourtListener](https://www.courtlistener.com/) / SAFLII / Légifrance / CENDOJ / Italgiure / De Rechtspraak / JUPORTAL / sn.pl / stj.jus.br / indiankanoon.org / scjn.gob.mx / saij.gob.ar / elitigation.sg / etc.) |
| Statute | The official gazette or legislative-text portal in the jurisdiction |
| Peer-reviewed paper | The published article (publisher URL + DOI + [PubMed](https://pubmed.ncbi.nlm.nih.gov/)/PMC mirror if available) |
| Professional-body position | The body's own published statement (not a third-party summary) |
| Journalism | Named-reporter article in a verifiable outlet |
| Government / institutional guidance | The official publication portal |

### What does NOT count as a primary source

- Wikipedia (use as a *finding aid* only; cite what Wikipedia cites)
- Quoting commentary about a case rather than the case itself
- Press releases written by parties to a dispute
- Forum threads, Reddit posts, or social-media accounts (context only, never a primary legal source)
- A book's marketing page (cite the book itself with publisher + year + chapter)

---

## 2. Anonymisation respect

- Family-law judgments typically anonymise children's names. Work within that anonymisation in your write-up.
- Where a child's name has been widely reported in contemporary press, acknowledge the issue explicitly rather than silently breaking court privacy conventions.
- Adult parties, counsel, expert witnesses, and judges named in the published judgment may be named in the write-up.

---

## 3. Both sides of contested questions

This is a contested field. The repo represents both recognition-camp and critique-camp literatures, figures, and case law:

- **Present the strongest evidence on each side.** Steelman, don't strawman.
- **Cite the critique** explicitly even when writing about pro-recognition material, and vice versa.
- **Identify what is empirically established vs. what is contested.**
- **Do not advocate** for one side in factual reference pages.

---

## 4. JSON-first workflow & validation

For `case-studies/` and `practitioners/`, edit the `.json` file and regenerate Markdown:

```bash
python bin/aa-build validate
python bin/aa-build refs --strict
python bin/aa-build render
python bin/aa-build caselaw
python bin/aa-build manifest
python -m unittest discover -s tests -v
```

Do not commit large binary media (`videos/`, `infographics/heros/`, `*.mp4`, or any file > 5 MB) or build output (`_site/`, `docs/`).

---

## 5. Pull-request hygiene

- One page or one tight section per PR.
- Title format: `<section>: <short description>` (e.g. `case-studies: add Hoge Raad 2005 contact-obstruction`).
- Include primary-source URLs in the PR description.
- Ensure CI (`Validate knowledge base`) passes green before merge.

---

## 6. Reporting factual or legal errors

Open a GitHub issue with:
- The file path and specific paragraph
- The error
- The primary-source citation supporting the correction

Unverified or disputed entries may be temporarily marked `status: quarantined` (or moved under `quarantine/`) so they are immediately excluded from `manifest.json` while under review.

---

## 7. License

Prose and structured records in this repository are licensed under **CC BY 4.0** ([LICENSE](LICENSE)). Tabular datasets in `data/` are dedicated to the public domain under **CC0 1.0** ([LICENSE-DATA](LICENSE-DATA)). By contributing, you license your contribution under these terms and confirm that you have the right to do so.

— [AntiAlienate.com](https://www.antialienate.com) · CC BY 4.0

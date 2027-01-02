# Primary-Source Legal Farmers — Human Review Queue Summary

- **Generated (UTC):** `2027-01-02T02:38:33Z`
- **Lookback Window:** last `0` day(s)
- **Newly Queued Candidates:** `75`
- **Duplicates Skipped:** `3`
- **Rejected by Legal-Hygiene Validator:** `0`

> **Policy:** This Draft PR ONLY stages primary-source candidates under `review-queue/candidates/`.
> Zero entries are auto-published to `case-law/`, `case-studies/`, or `statutes/`. Every promoted entry requires human legal verification.

## Helm `20270102` Bulk Screening & Selection Notes

- **Bundle Schema:** `helm-legal-bundle/1.0` (`build_date: 2027-01-02`, CourtListener bulk snapshot `2026-12-31`).
- **Judge-Data Guardrail:** Verified `manifest.json` `excluded_from_export` covers `judges.csv`, `trial_judges.csv`, `trial_judge_mentions.csv`, `trial_judge_edges.csv`, `trial_courts.csv`, `nodes.csv`, `edges.csv`, `summary.md`, `stats.json`, `raw/`, and `tools/`. Zero judge or attorney-directory files were pulled or committed.
- **Full Screening Totals:** `2,861` CSV rows -> `2,849` valid clusters with verbatim opinion text (`0` SHA-256 mismatches), `12` malformed non-numeric/no-text rows skipped cleanly (`missing_primary_text`, zero fabricated text), `2,333` out-of-domain rows skipped, `516` domain hits (`513` accepted across 12 accurate jurisdictions, `3` intra-bundle docket duplicates skipped, `0` validator rejections).
- **Curated Texas Selection (`75` of `486` deduplicated `us-texas` matches):**
  - **Tier 1 (Direct PA / alienating behaviors / interference / denial of possession / reunification / § 153.134 friendly-parent / child coaching):** `34` staged (of `34` Texas hits; verified non-custody false-positive matches excluded from staging).
  - **Tier 2 (UCCJEA / Hague Convention / child abduction / access rights / parenting time / shared parenting):** `35` staged (of `42` Texas hits).
  - **Tier 3 (Texas Family Code §§ 153.134 & 156.101 conservatorship & custody modification — Supreme Court of Texas & published `S.W.3d` prioritized):** `6` staged (of `70` Texas hits).
  - **Tier 4 (`Holley`-only / DFPS-heavy hits):** `0` staged (all `340` cataloged in the screening report).
  - **Authority mix among 75 staged cards:** `6` Supreme Court of Texas decisions, `44` published `S.W.2d`/`S.W.3d` reporter decisions, `51` private inter-parental custody/conservatorship disputes.
- **Companion Connector Compatibility PR:** `#9` (`fix/helm-bundle-20270102-compat`) fixes `manifest.json` descriptive `files` mapping, `excluded_from_export`, `txctapp1`–`txctapp15` court names, accurate non-TX jurisdiction derivation, and malformed row `missing_primary_text` warnings. This Draft PR touches ONLY `review-queue/`.

## Official Source Run Status

| Source | Status | HTTP | Candidates Fetched | Notes |
| --- | --- | --- | ---: | --- |
| `helm_bundle` (Helm Legal Bundle (20270102 Texas Appellate Bulk Harvest)) | `ok` | — | 75 | Screened 2,861 rows (2,849 valid clusters with verbatim opinion text, 0 SHA-256 mismatches, 12 malformed/no-text rows skipped cleanly with missing_primary_text); 516 domain matches (486 deduplicated us-texas + 27 non-TX other_court_tx_attorney_family + 3 intra-bundle docket duplicates, 0 validator rejections); staged top 75 highest-signal us-texas appellate candidates for human legal verification. |

## Newly Queued Candidates for Human Review

| Jurisdiction | Date | Citation | Docket / App No | Source | Review Card | Primary URL |
| --- | --- | --- | --- | --- | --- | --- |
| `us-texas` | `2011-08-25` | `2011 Tex. App. LEXIS 6850` | `02-09-00402-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2011-08-25-2011-tex-app-lexis-6850-in-the-interest-of-b-g-d-a-j-d-and-j-b-d-minor-children.md` | [official](https://www.courtlistener.com/opinion/3122381/x/) |
| `us-texas` | `2024-11-22` | `702 S.W.3d 358` | `23-0281` | `helm_bundle` | `review-queue/candidates/us-texas/2024-11-22-702-s-w-3d-358-in-the-interest-of-j-o-l-and-i-c-l-children-v-the-state-of-texas.md` | [official](https://www.courtlistener.com/opinion/10282916/x/) |
| `us-texas` | `2004-12-15` | `157 S.W.3d 9` | `No. 10-03-00392-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2004-12-15-157-s-w-3d-9-in-the-interest-of-a-c-s.md` | [official](https://www.courtlistener.com/opinion/5278169/x/) |
| `us-texas` | `2024-05-31` | `702 S.W.3d 573` | `01-22-00396-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2024-05-31-702-s-w-3d-573-in-re-c-j-s.md` | [official](https://www.courtlistener.com/opinion/11243128/x/) |
| `us-texas` | `2025-05-15` | `715 S.W.3d 451` | `NUMBER 13-24-00285-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2025-05-15-715-s-w-3d-451-in-the-matter-of-the-marriage-of-jason-bryant-and-lindsey-bryant.md` | [official](https://www.courtlistener.com/opinion/11089568/x/) |
| `us-texas` | `2013-08-28` | `2013 Tex. App. LEXIS 10898` | `08-11-00350-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2013-08-28-2013-tex-app-lexis-10898-in-the-interest-of-t-m-p-and-j-c-p-children.md` | [official](https://www.courtlistener.com/opinion/3090865/x/) |
| `us-texas` | `2009-08-28` | `2009 Tex. App. LEXIS 6898` | `No. 05-08-00858-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2009-08-28-2009-tex-app-lexis-6898-in-the-interest-of-s-e-k.md` | [official](https://www.courtlistener.com/opinion/5280857/x/) |
| `us-texas` | `2022-04-27` | `647 S.W.3d 485` | `04-20-00347-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2022-04-27-647-s-w-3d-485-in-the-interest-of-e-a-c.md` | [official](https://www.courtlistener.com/opinion/11241301/x/) |
| `us-texas` | `2010-03-17` | `2010 Tex. App. LEXIS 1855` | `No. 08-07-00356-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2010-03-17-2010-tex-app-lexis-1855-in-the-interest-of-s-k-h.md` | [official](https://www.courtlistener.com/opinion/5281087/x/) |
| `us-texas` | `2019-07-17` | `581 S.W.3d 434` | `08-18-00117-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-07-17-581-s-w-3d-434-in-the-interest-of-s-c-b-jr.md` | [official](https://www.courtlistener.com/opinion/11107782/x/) |
| `us-texas` | `2022-07-14` | `652 S.W.3d 488` | `14-21-00409-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2022-07-14-652-s-w-3d-488-in-the-interest-of-n-h.md` | [official](https://www.courtlistener.com/opinion/11095130/x/) |
| `us-texas` | `1979-12-05` | `591 S.W.2d 626` | `9013` | `helm_bundle` | `review-queue/candidates/us-texas/1979-12-05-591-s-w-2d-626-in-the-interest-of-l-l-k.md` | [official](https://www.courtlistener.com/opinion/1792880/x/) |
| `us-texas` | `2007-10-30` | `243 S.W.3d 211` | `14-06-00279-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2007-10-30-243-s-w-3d-211-in-the-interest-of-c-a-m-m.md` | [official](https://www.courtlistener.com/opinion/2932933/x/) |
| `us-texas` | `2000-03-29` | `16 S.W.3d 451` | `10-98-076-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2000-03-29-16-s-w-3d-451-in-re-marriage-of-robinson.md` | [official](https://www.courtlistener.com/opinion/1448504/x/) |
| `us-texas` | `2018-04-25` | `549 S.W.3d 293` | `No. 08-16-00091-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2018-04-25-549-s-w-3d-293-in-re-interest-of-j-m-m.md` | [official](https://www.courtlistener.com/opinion/6241828/x/) |
| `us-texas` | `2016-06-14` | `2016 Tex. App. LEXIS 6231` | `06-15-00085-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2016-06-14-2016-tex-app-lexis-6231-in-the-interest-of-e-r-c-a-minor-child.md` | [official](https://www.courtlistener.com/opinion/3213254/x/) |
| `us-texas` | `2023-10-06` | `676 S.W.3d 355` | `12-23-00042-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2023-10-06-676-s-w-3d-355-in-the-interest-of-a-h-s-and-a-y-s.md` | [official](https://www.courtlistener.com/opinion/11237757/x/) |
| `us-texas` | `2025-05-21` | `722 S.W.3d 481` | `04-23-00838-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2025-05-21-722-s-w-3d-481-in-the-interest-of-o-l-p.md` | [official](https://www.courtlistener.com/opinion/11096071/x/) |
| `us-texas` | `2014-08-19` | `2014 Tex. App. LEXIS 9147` | `14-13-00536-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2014-08-19-2014-tex-app-lexis-9147-in-the-matter-of-the-marriage-of-isis-spencer-butts-and.md` | [official](https://www.courtlistener.com/opinion/2718787/x/) |
| `us-texas` | `2013-03-25` | `2013 WL 1197803` | `07-12-0481-CV, 07-12-0482-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2013-03-25-2013-wl-1197803-in-the-interest-of-n-k-a-child.md` | [official](https://www.courtlistener.com/opinion/3090690/x/) |
| `us-texas` | `2011-07-14` | `2011 Tex. App. LEXIS 5382` | `No. 05-10-00482-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2011-07-14-2011-tex-app-lexis-5382-in-the-interest-of-j-k-f.md` | [official](https://www.courtlistener.com/opinion/5281202/x/) |
| `us-texas` | `2021-06-04` | `627 S.W.3d 211` | `20-0175` | `helm_bundle` | `review-queue/candidates/us-texas/2021-06-04-627-s-w-3d-211-in-the-interest-of-j-j-r-s-and-l-j-r-s-children.md` | [official](https://www.courtlistener.com/opinion/4889376/x/) |
| `us-texas` | `2008-07-30` | `2008 Tex. App. LEXIS 5751` | `10-07-00276-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2008-07-30-2008-tex-app-lexis-5751-in-the-interest-of-c-s-a-child.md` | [official](https://www.courtlistener.com/opinion/2911188/x/) |
| `us-texas` | `2023-06-29` | `671 S.W.3d 682` | `11-22-00153-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2023-06-29-671-s-w-3d-682-in-the-interest-of-e-r-d-and-h-j-d.md` | [official](https://www.courtlistener.com/opinion/11237383/x/) |
| `us-texas` | `2021-03-17` | `621 S.W.3d 346` | `04-20-00274-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2021-03-17-621-s-w-3d-346-in-the-interest-of-t-d-l.md` | [official](https://www.courtlistener.com/opinion/11090906/x/) |
| `us-texas` | `2020-11-12` | `613 S.W.3d 722` | `02-20-00143-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2020-11-12-613-s-w-3d-722-in-the-interest-of-h-l.md` | [official](https://www.courtlistener.com/opinion/11246611/x/) |
| `us-texas` | `2003-05-15` | `109 S.W.3d 61` | `02-02-00252-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2003-05-15-109-s-w-3d-61-in-the-interest-of-k-l-v-and-k-j-v-minor-children.md` | [official](https://www.courtlistener.com/opinion/2845145/x/) |
| `us-texas` | `2009-10-23` | `2009 Tex. App. LEXIS 8192` | `06-08-00145-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2009-10-23-2009-tex-app-lexis-8192-in-the-interest-of-m-t-c-and-d-l-c-jr-minor-children.md` | [official](https://www.courtlistener.com/opinion/2884233/x/) |
| `us-texas` | `2008-07-17` | `2008 Tex. App. LEXIS 5352` | `02-07-00184-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2008-07-17-2008-tex-app-lexis-5352-in-the-interest-of-j-p-c-a-child.md` | [official](https://www.courtlistener.com/opinion/2853546/x/) |
| `us-texas` | `2023-06-09` | `670 S.W.3d 520` | `21-0998` | `helm_bundle` | `review-queue/candidates/us-texas/2023-06-09-670-s-w-3d-520-in-the-interest-of-a-a-g-a-and-k-a-children-v-the-state-of-texas.md` | [official](https://www.courtlistener.com/opinion/9405687/x/) |
| `us-texas` | `1992-09-09` | `1992 WL 140837` | `D-0477` | `helm_bundle` | `review-queue/candidates/us-texas/1992-09-09-1992-wl-140837-weirich-v-weirich.md` | [official](https://www.courtlistener.com/opinion/2372648/x/) |
| `us-texas` | `2023-06-09` | `670 S.W.3d 614` | `22-0419` | `helm_bundle` | `review-queue/candidates/us-texas/2023-06-09-670-s-w-3d-614-in-the-interest-of-j-n-l-n-k-n-and-m-n-children-v-the-state-of-t.md` | [official](https://www.courtlistener.com/opinion/9405686/x/) |
| `us-texas` | `2019-10-22` | `612 S.W.3d 47` | `14-17-00883-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-10-22-612-s-w-3d-47-charles-lee-cunningham-iii-and-karan-lozano-v-christi-lee-waymire.md` | [official](https://www.courtlistener.com/opinion/11074782/x/) |
| `us-texas` | `2019-09-25` | `587 S.W.3d 484` | `08-18-00023-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-09-25-587-s-w-3d-484-in-the-interest-of-s-d-a.md` | [official](https://www.courtlistener.com/opinion/11092469/x/) |
| `us-texas` | `2018-03-30` | `593 S.W.3d 358` | `05-17-00539-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2018-03-30-593-s-w-3d-358-in-the-interest-of-a-r-m.md` | [official](https://www.courtlistener.com/opinion/11091948/x/) |
| `us-texas` | `2023-02-15` | `665 S.W.3d 763` | `04-21-00453-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2023-02-15-665-s-w-3d-763-in-the-interest-of-e-a-c.md` | [official](https://www.courtlistener.com/opinion/11098594/x/) |
| `us-texas` | `2022-08-30` | `657 S.W.3d 549` | `08-21-00058-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2022-08-30-657-s-w-3d-549-in-the-interest-of-d-a-a-b.md` | [official](https://www.courtlistener.com/opinion/11236889/x/) |
| `us-texas` | `2020-04-23` | `631 S.W.3d 244` | `14-18-00281-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2020-04-23-631-s-w-3d-244-in-the-interest-of-m-e-h.md` | [official](https://www.courtlistener.com/opinion/11084939/x/) |
| `us-texas` | `2000-06-22` | `24 S.W.3d 338` | `No. 99-0843` | `helm_bundle` | `review-queue/candidates/us-texas/2000-06-22-24-s-w-3d-338-in-the-interest-of-v-l-k.md` | [official](https://www.courtlistener.com/opinion/5271555/x/) |
| `us-texas` | `2006-02-21` | `184 S.W.3d 410` | `No. 05-05-00419-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2006-02-21-184-s-w-3d-410-in-the-interest-of-a-p.md` | [official](https://www.courtlistener.com/opinion/5279007/x/) |
| `us-texas` | `2012-10-04` | `2012 Tex. App. LEXIS 8393` | `05-11-01185-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2012-10-04-2012-tex-app-lexis-8393-in-the-interest-of-a-s-c-h-a-child.md` | [official](https://www.courtlistener.com/opinion/3120253/x/) |
| `us-texas` | `2011-11-23` | `2011 Tex. App. LEXIS 9257` | `04-10-00646-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2011-11-23-2011-tex-app-lexis-9257-in-the-interest-of-j-p-l.md` | [official](https://www.courtlistener.com/opinion/3126724/x/) |
| `us-texas` | `2006-04-05` | `193 S.W.3d 197` | `No. 10-04-00347-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2006-04-05-193-s-w-3d-197-in-the-interest-of-z-a-t.md` | [official](https://www.courtlistener.com/opinion/5279281/x/) |
| `us-texas` | `2019-12-31` | `595 S.W.3d 272` | `07-18-00285-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-12-31-595-s-w-3d-272-in-the-interest-of-c-h.md` | [official](https://www.courtlistener.com/opinion/11086170/x/) |
| `us-texas` | `2019-08-14` | `589 S.W.3d 267` | `10-17-00108-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-08-14-589-s-w-3d-267-in-the-matter-of-the-marriage-of-angelina-sandoval-and-angel-san.md` | [official](https://www.courtlistener.com/opinion/11093291/x/) |
| `us-texas` | `2002-02-06` | `2002 Tex. App. LEXIS 1027` | `No. 10-01-207-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2002-02-06-2002-tex-app-lexis-1027-in-the-interest-of-t-j-s.md` | [official](https://www.courtlistener.com/opinion/5274431/x/) |
| `us-texas` | `2017-02-23` | `2017 Tex. App. LEXIS 1513` | `NO. 14-17-00054-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2017-02-23-2017-tex-app-lexis-1513-in-re-s-j.md` | [official](https://www.courtlistener.com/opinion/5448571/x/) |
| `us-texas` | `2005-10-04` | `175 S.W.3d 526` | `No. 06-05-00045-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2005-10-04-175-s-w-3d-526-in-the-interest-of-j-s.md` | [official](https://www.courtlistener.com/opinion/5278825/x/) |
| `us-texas` | `2003-11-26` | `123 S.W.3d 685` | `02-03-00071-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2003-11-26-123-s-w-3d-685-in-the-interest-of-s-l-p-a-minor-child.md` | [official](https://www.courtlistener.com/opinion/2844195/x/) |
| `us-texas` | `2016-06-09` | `2016 Tex. App. LEXIS 6136` | `NO. 14-14-00799-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2016-06-09-2016-tex-app-lexis-6136-in-the-interest-of-p-a-c-and-k-v-c-children.md` | [official](https://www.courtlistener.com/opinion/3212571/x/) |
| `us-texas` | `2015-01-01` | `2014 WL 7473768` | `NO. 02-12-00498-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2015-01-01-2014-wl-7473768-in-the-interest-of-c-r-a-and-s-a-a.md` | [official](https://www.courtlistener.com/opinion/2766144/x/) |
| `us-texas` | `2014-06-04` | `2014 Tex. App. LEXIS 6100` | `05-13-00864-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2014-06-04-2014-tex-app-lexis-6100-in-the-interest-of-s-h-v-and-p-j-v-c-children.md` | [official](https://www.courtlistener.com/opinion/3074183/x/) |
| `us-texas` | `2009-11-18` | `2009 Tex. App. LEXIS 8860` | `No. 05-08-00717-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2009-11-18-2009-tex-app-lexis-8860-in-the-interest-of-j-g.md` | [official](https://www.courtlistener.com/opinion/5280891/x/) |
| `us-texas` | `2008-06-11` | `2008 Tex. App. LEXIS 4189` | `04-07-00656-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2008-06-11-2008-tex-app-lexis-4189-in-the-interest-of-h-g-k-g-j-g-and-t-g-children.md` | [official](https://www.courtlistener.com/opinion/2879535/x/) |
| `us-texas` | `2008-03-19` | `2008 Tex. App. LEXIS 1986` | `No. 05-07-00016-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2008-03-19-2008-tex-app-lexis-1986-in-the-interest-of-b-n-s.md` | [official](https://www.courtlistener.com/opinion/5280491/x/) |
| `us-texas` | `2001-01-11` | `2001 Tex. App. LEXIS 160` | `06-00-00040-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2001-01-11-2001-tex-app-lexis-160-in-the-interest-of-walters.md` | [official](https://www.courtlistener.com/opinion/1947373/x/) |
| `us-texas` | `2009-11-23` | `2009 Tex. App. LEXIS 9021` | `No. 05-08-001298-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2009-11-23-2009-tex-app-lexis-9021-in-the-interest-of-k-l-w.md` | [official](https://www.courtlistener.com/opinion/5280892/x/) |
| `us-texas` | `2026-01-28` | `731 S.W.3d 355` | `07-25-00156-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2026-01-28-731-s-w-3d-355-in-the-interest-of-a-n-g-and-a-g-g.md` | [official](https://www.courtlistener.com/opinion/11238235/x/) |
| `us-texas` | `2022-02-17` | `641 S.W.3d 873` | `02-22-00011-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2022-02-17-641-s-w-3d-873-in-re-d-l.md` | [official](https://www.courtlistener.com/opinion/11248282/x/) |
| `us-texas` | `2020-08-19` | `609 S.W.3d 237` | `06-19-00090-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2020-08-19-609-s-w-3d-237-in-the-interest-of-d-l-n.md` | [official](https://www.courtlistener.com/opinion/11102779/x/) |
| `us-texas` | `2016-04-06` | `2016 Tex. App. LEXIS 3513` | `No. 05-13-00305-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2016-04-06-2016-tex-app-lexis-3513-in-the-interest-of-b-t-g.md` | [official](https://www.courtlistener.com/opinion/5447069/x/) |
| `us-texas` | `2024-12-02` | `711 S.W.3d 126` | `01-24-00417-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2024-12-02-711-s-w-3d-126-in-the-interest-of-r-r-and-r-r.md` | [official](https://www.courtlistener.com/opinion/11075542/x/) |
| `us-texas` | `2023-04-06` | `665 S.W.3d 907` | `14-21-00594-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2023-04-06-665-s-w-3d-907-in-the-interest-of-l-n-a-h-and-k-n-a-h.md` | [official](https://www.courtlistener.com/opinion/11104442/x/) |
| `us-texas` | `2023-03-09` | `665 S.W.3d 800` | `14-22-00361-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2023-03-09-665-s-w-3d-800-in-the-interest-of-a-y-c.md` | [official](https://www.courtlistener.com/opinion/11100797/x/) |
| `us-texas` | `2022-10-13` | `654 S.W.3d 312` | `11-21-00122-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2022-10-13-654-s-w-3d-312-in-the-interest-of-a-j-t.md` | [official](https://www.courtlistener.com/opinion/11089865/x/) |
| `us-texas` | `2021-10-05` | `635 S.W.3d 430` | `07-21-00105-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2021-10-05-635-s-w-3d-430-in-the-interest-of-a-a.md` | [official](https://www.courtlistener.com/opinion/11108610/x/) |
| `us-texas` | `2020-03-26` | `598 S.W.3d 789` | `02-19-00360-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2020-03-26-598-s-w-3d-789-in-the-interest-of-j-p-and-a-p.md` | [official](https://www.courtlistener.com/opinion/11242753/x/) |
| `us-texas` | `2012-05-23` | `2012 Tex. App. LEXIS 4102` | `No. 05-10-00850-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2012-05-23-2012-tex-app-lexis-4102-in-the-interest-of-m-i-m.md` | [official](https://www.courtlistener.com/opinion/5281977/x/) |
| `us-texas` | `2019-08-06` | `583 S.W.3d 335` | `14-18-00015-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2019-08-06-583-s-w-3d-335-in-the-interest-of-k-a-m-s-k-a-s.md` | [official](https://www.courtlistener.com/opinion/11094618/x/) |
| `us-texas` | `2009-07-16` | `292 S.W.3d 764` | `09-08-00160-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2009-07-16-292-s-w-3d-764-in-the-interest-of-s-j-o-b-g.md` | [official](https://www.courtlistener.com/opinion/2907172/x/) |
| `us-texas` | `2008-11-20` | `2008 Tex. App. LEXIS 8751` | `No. 05-08-00183-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2008-11-20-2008-tex-app-lexis-8751-in-the-interest-of-s-j-a.md` | [official](https://www.courtlistener.com/opinion/5280684/x/) |
| `us-texas` | `2006-01-19` | `2006 Tex. App. LEXIS 501` | `08-05-00096-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2006-01-19-2006-tex-app-lexis-501-in-the-interest-of-v-l-c-a-child.md` | [official](https://www.courtlistener.com/opinion/2902437/x/) |
| `us-texas` | `2002-06-20` | `2002 Tex. App. LEXIS 4390` | `08-01-00054-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2002-06-20-2002-tex-app-lexis-4390-in-the-interest-of-brilliant.md` | [official](https://www.courtlistener.com/opinion/2352032/x/) |
| `us-texas` | `2002-01-23` | `2002 Tex. App. LEXIS 411` | `06-01-00054-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2002-01-23-2002-tex-app-lexis-411-in-the-interest-of-bellamy.md` | [official](https://www.courtlistener.com/opinion/2335509/x/) |
| `us-texas` | `2001-05-02` | `2001 Tex. App. LEXIS 2931` | `No. 10-00-198-CV` | `helm_bundle` | `review-queue/candidates/us-texas/2001-05-02-2001-tex-app-lexis-2931-in-the-interest-of-b-o-g.md` | [official](https://www.courtlistener.com/opinion/5273136/x/) |

## Reviewer Instructions

1. Open each review card under `review-queue/candidates/<jurisdiction>/`.
2. Complete every checkbox in the **Human Verification Checklist** against the official primary URL.
3. Promote verified entries manually into `case-law/`, `case-studies/`, or `statutes/` with full verbatim pinpoint citations, and run repository validation (`python3 -m farmers.validator review-queue` and `bin/aa-preflight` when available).
4. Never merge unverified staging cards directly into production knowledge directories.

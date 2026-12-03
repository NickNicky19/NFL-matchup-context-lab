# Reviewed Website and Session C deliveries

Session C's 505 delivered historical score panels reconciled to the frozen case probabilities, original outcome masks and original score body. The Lab imported 5,050 panel reliability bins and 120 ranked-selection bins. All panels have distinct product, category and week keys. Missing, duplicate and conflicting score panels each total zero. The Website's late capture independently yielded ten complete area-weather windows across 14 events. [Machine-readable receipt](reviewed-deliveries-35.json) · [Source-by-source digests](../registry/reviewed-deliveries-35.json)

## Historical probabilities

| Input | Revision or source | Verified SHA-256 |
| --- | --- | --- |
| C handoff | `42efa9b1668b579e8c1dc817b8e27d0ae302085a` | `5880fe9408a20961881d123cc29c7d708382e99c25f84fa0b4f5d3ee7e419a55` |
| Reviewed H1 panel export, 63,698 bytes | Same handoff commit | `95922ae6b2b5a7322c1b8b17b6c568ebd803f7bf012ca701416c0f5795dcb8e9` |
| Original H1 score body, 87,157 bytes | `ca000fdbb69e9bc2b8480c396b0c92b7d5030848` | `988dad96fd8981be6ae0d6b048b7c7345839ef6e1bd4563de8cfecebd6d4d8ce` |
| Frozen case probabilities | `121de616ada5c0298e387044fd49f40118c9bc4d` | `cd95a78049ebb7ecbfd98a981e7d94352349b5cee1e39512661b70dfd712f28f` |

The original C products used W6–7 development and W8 calibration with fallback. W9–12 supplied 2,303 external half-point offers across 56 NFL games. There were 1,960 decided outcomes, 341 unknowns and two statistical DNP category views. Both DNP views belong to one Week 12 player-game, in receptions and receiving yards. Bookmaker void status remains unknown. Across eleven native product identities the Lab verified 340 score strata, 137 H1 paired contrasts, 56 ordered lists, 672 membership slots, 28 H2 panels, six H2 paired contrast bodies and twelve selected reliability groups. Seven lists can describe the same NFL game or player. All new scientific results remain research-only. [Reviewed H1 import](https://nicknicky19.github.io/NFL-matchup-context-lab/#/accuracy?dataset=reviewed_h1_panels) · [Original C handoff](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/42efa9b1668b579e8c1dc817b8e27d0ae302085a/reports/abc-championship/weekly-forecast-20261201/probability-first-v1/independent-review/LAB_HANDOFF.json)

On 583 original reception offers, the full-strength method supplied 582 probabilities and selected a direction on all 582. One forecast was technically unavailable. Of those available, 485 graded, 96 had unknown outcomes and one was a statistical DNP. The neutral reference supplied 583 probabilities and intentionally abstained on all 583 directions. Its probability still graded on 485 outcomes. Binary Brier was 0.268894 raw, 0.259951 calibrated with fallback and 0.250000 neutral. Natural-log loss was 0.744450, 0.720247 and 0.693147 respectively. The Lab fit zero models. [Historical study and paired uncertainty](probability-first-replay.md)

The adapter maps C's `UNDER, PUSH, OVER` mass by label to the Lab's `OVER, UNDER, PUSH`. On an observed Over with probabilities 0.75 Over, 0.25 Under and zero push, the matched binary and three-class half-sum Brier scores are both 0.0625. The three-class sum is 0.125. A tested push-capable example has Over 0.60, Under 0.15 and push 0.25, with one observed Over and one push. The decisive binary scores one case at 0.04, while the half-sum and sum score two cases at 0.2975 and 0.595. A statistical DNP requires separate venue evidence before unconditional settlement grading. Each H2 row carries its original class definition, period, matched counts, native half-sum, derived same-population sum and native conditional-decisive binary score. B's two completion laws each have 69 nominal common offers and zero common Website pre-slate origins. The direct GLM's historical procedure is the weekly kickoff retrospective extension. [Native H2 evidence](https://nicknicky19.github.io/NFL-matchup-context-lab/#/offers?dataset=reviewed_h2_scales)

## Capture-only Website receipt

The 195,566-byte artifact was retrieved before its March 2, 2027 expiration. Its SHA-256 is `991d8206e355b5c4a7d13c7eb768a55da294bc927d4dc75c2ded9299b9d3db4e`. All 35 ZIP members passed integrity checks. Both internal manifests, the 12,018-byte context body `6c0b46db90272debae764d65dd207a5006d0cca45dee10ec92a702e397e05e2b`, board binding, collection bounds and source references were checked. The Lab reran the reviewed parser on the archived NWS bodies and reproduced every weather field and qualification. The original board reproduced all 162 restrictions and the 312 indexed facts attributed to 51 quarterback relationship records. The restrictions cover one kicker, 13 quarterbacks, 43 running backs, 36 tight ends and 69 wide receivers. Numerical personnel effects remain unknown. [Website release receipt](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6da3f3ee137fdd08a3cf227efe0e4093d315c9de/reports/probability-first-website-v1/PR29_RELEASE_RECEIPT.json) · [Artifact](https://github.com/NickNicky19/nicks-expert-nfl-picks/actions/runs/46997482176/artifacts/15668796311)

The context contained 32 source receipts. All 30 NWS references matched exact bodies. The secondary stadium CSV also matched independent retained bytes. The artifact omitted the original 254,497-byte ESPN scoreboard response. A later 254,452-byte response had a different digest. Neither the source board tree nor the release receipt tree contained a file of the original size. The 14 event identities, teams, kickoffs, venues and neutral-site designations matched the pinned board and Lab evidence. The missing original HTTP body remains explicitly unresolved. [Source receipts](https://nicknicky19.github.io/NFL-matchup-context-lab/#/sources?dataset=website_capture_sources)

| Original origin, December 2 UTC | Qualified area windows | Evidence scope |
| --- | ---: | --- |
| Earlier Website capture, 20:22 | 8 / 14 | Earlier Website late capture |
| Lab FAA capture, 22:23 | 14 / 14 | Separately collected Lab forecast |
| PR 29 Website capture, 23:48 | 10 / 14 | `LATE_ORIGIN_CONTEXT_ONLY` |

The PR 29 source reported zero O1 queries or points and zero research-overlay selections. The full-strength verified-history-v3 incumbent retained its production attribution. The Wednesday primary remained missed. Future Thursday and W14–18 cohorts have their own cutoffs. Current exact-offer probability admission from this import is zero.

## Venue crosswalk for the Website owner

Use the event ID, teams, kickoff, season, stadium ID, venue ID, city and state to bind one active FAA facility center. Record the exact FAA feature and source digest with each subsequent forecast capture. For relocations, conflicting aliases or an ambiguous facility, retain an unsupported match. Apply any adoption to a newly timed capture. The December 2 Website record keeps its four original unsupported rows. [Crosswalk with facility identifiers](https://nicknicky19.github.io/NFL-matchup-context-lab/#/weather?dataset=website_capture_venues)

| Event | Venue | ESPN / schedule ID | FAA latitude, longitude | Secondary-coordinate distance |
| --- | --- | --- | --- | ---: |
| 401873097 | Huntington Bank Field | 3679 / CLE00 | 41.5060, −81.6996 | 0.014 km |
| 401873099 | Caesars Superdome | 3493 / NOR00 | 29.9511, −90.0813 | 70.312 km |
| 401873107 | Acrisure Stadium | 3752 / PIT00 | 40.4467, −80.0157 | 0.011 km |
| 401873108 | Lumen Field | 3673 / SEA00 | 47.5952, −122.3316 | 0.003 km |

The Superdome's earlier secondary coordinates remain excluded. Actual roof state and field exposure were unknown at these capture origins. The integration recommendation gives the Website owner a verified location for an independently timed future request. [Original FAA and venue research](environment.md)

## Reproduction

Use the owner-held source bytes and empty output paths. The public pack contains 5,817 derived rows across ten tables. Each input filename, byte count, URL and digest is in the source registry. The restricted artifact, scoreboard probe and case files stay in the owner archive.

```sh
python -m lab.review35 --cache "$private_dir/review35" --website "$private_dir/website" \
  --probability "$private_dir/probability" --out "$new_dir/review35" --receipt "$new_dir/receipt.json"
diff -r site/data/review35 "$new_dir/review35"
cmp reports/reviewed-deliveries-35.json "$new_dir/receipt.json"
```

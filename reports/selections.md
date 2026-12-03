# Prospective selection freeze and grading

The first Lab-observed 2026 Week 13 selection cohort is frozen. The original Website lists retain the Website issuance. Each new strength comparison uses the later Lab creation and persistence clocks. The Website's original ordinary margin rule selected 181 Overs and 115 Unders on its 433 primary external lines. It abstained on 137. The Lab also retained the alternate offered lines, bringing the distinct book and threshold frame to 837. All 96 ranked slots across the original and three research variants are inspectable by player and event, with their first-six order. [Frozen cohort](../releases/selections/2026/w13/freeze.json) · [Public research tables](../site/data/selections/index.json)

## Chronology

| Event | UTC timestamp |
|---|---|
| Website feature cutoff | 2026-12-02 12:24:07.051918 |
| Website board issue | 2026-12-02 12:24:12.954391 |
| Website source commit | 2026-12-02 12:24:38 |
| First Lab board observation | 2026-12-02 22:21:59.193637 |
| First Lab board Git record | 2026-12-02 22:25:46 |
| Lab selection registration | 2026-12-03 00:02:34.352809 |
| Public registration commit | 2026-12-03 00:03:17 |
| Lab selection construction | 2026-12-03 00:06:49.169680 |
| Lab selection persistence | 2026-12-03 00:06:49.325341 |
| First selection Git commit | 2026-12-03 00:08:05 |
| Independent GitHub push event | 2026-12-03 00:08:08 |
| Earliest scheduled kickoff | 2026-12-04 01:15:00 |

The registration commit is `89f593087592f93b7d79c4a935042b68b5b71900`. The pregame commitment is `ac39c3b5d1e0f37746f3f9c026a62cb13ab1da7d`. The GitHub event provides an independent availability timestamp. The board, registration and selected memberships all reached Git before the first kickoff. The public provenance view distinguishes this Lab-observed slate from the scheduled Wednesday and Thursday studies. [Registration](selections-registration-v1.json) · [First Git evidence](../releases/selections/2026/w13/first_git.json) · [GitHub witness](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47000720364)

## Exact membership and denominators

Within the ten numerical categories, the primary Website line follows its DraftKings-first, Sleeper-fallback selection. Original ordinary leans use the source category margin. Each shadow applies both strict and margin policies to the full 837-offer frame. Ranked lists use the same primary-line, role, availability, workload, projection-to-line and minimum-score gates as the original Website selector. Ranking preserves the original stable iteration order, the intermediate two-decimal stored score and the per-player, per-side choice. The first six are a literal prefix of each sealed list. The current full-strength replay matched both original lists in membership, order and score. [Upstream selector](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/pull/build.py) · [Scales and category limits](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/pull/scoring.py)

| Policy | Offer scope | Overs | Unders | Abstentions |
|---|---|---:|---:|---:|
| Original margin | Primary | 181 | 115 | 137 |
| No adjustment, strict | All exact | 528 | 307 | 2 |
| No adjustment, margin | All exact | 361 | 168 | 308 |
| Half strength, strict | All exact | 495 | 336 | 6 |
| Half strength, margin | All exact | 359 | 194 | 284 |
| Full strength, strict | All exact | 480 | 353 | 4 |
| Full strength, margin | All exact | 345 | 225 | 267 |

Abstentions count once for the two sides of each ordinary policy. Comparing policies on equal primary offers requires restricting the private case frame to primary cases. The freeze preserves 2,128 source prop rows and 1,695 rows without a real offer. The private working case table has 2,532 records after separating distinct book and threshold presentations. Source-reported prices and clocks stay unknown wherever the source omits them.

| Research arm | Candidates Over / Under | Top 12 shared with original Over / Under | First six shared with original Over / Under |
|---|---|---|---|
| No adjustment | 70 / 31 | 9 / 6 | 3 / 4 |
| Half strength | 68 / 36 | 11 / 10 | 4 / 5 |
| Full strength | 64 / 42 | 12 / 12 | 6 / 6 |

All original and numerical shadow lists filled twelve positions on each side. The probability selector retained twelve unfilled slots on each side, including six unfilled prefix slots. The offer frame had zero admitted exact probabilities at this origin. Coverage rows repeat eligibility for each selection definition and should be analyzed within policy and side.

## Settlement and version control

Statistical grading requires a trusted, independently versioned final game at the same kickoff, exact event and player identity, positive participation and a finite category total. A verified zero is graded. An injury-shortened appearance keeps its known total. Unreported totals, identity conflicts, interrupted games, and unknown participation remain unresolved. Explicit DNP, push and void have separate dispositions. The current outcome authority authenticates game statistics. Book action, voiding and payment require independent venue evidence. Every selected leg was statistically unresolved at the freeze.

The first public Git evidence caps admission for the whole slate. The grader withholds results for a late or pending commitment. Historical deletion, replacement, restored deletion and Git-blob discrepancies fail verification for every selection and grade receipt, including the grade observation clock. Subsequent board and outcome revisions reopen the original cases at the original score and exact line and append each new grade receipt. The W14–18 opportunity study retains its original owner.

## Reproduction

An empty private cache recovered 5,351,570 bytes of the original board by immutable revision and Git blob. Using the later Week 13 source revision `f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f` as the active refresh retained the initial selection seal. Two independent staged exports matched the public selections pack, with no new immutable files added on the retry. The initial unresolved-data pack SHA-256 was `8d4b2a3aace536d58f544d964a06a440e4ea8560aed45f8f1db7674d0da846db`. The permanent private membership digest is `3e8b55a7d95f54ab73ddca38a75f9c62784d5c46321d22865e721021f8915a5f`. Grade revisions can legitimately change the public pack digest. [Original public source](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/output/data/week.json)

From the Lab checkout, use the documented private source cache, a dedicated private directory outside the checkout, and the immutable origin path.

```sh
python -m lab.selections --cache "$PRIVATE_SOURCE_CACHE" --private "$PRIVATE_SELECTIONS" --origin releases/2026/w13/6894e30222fd6523c31a4bcc726deadd91375fb3/origin.json
python -m unittest discover -s tests -p test_selections.py -v
python -m lab.selection_owner --season 2026 --week 13 --private "$PRIVATE_SELECTIONS" --out "$PRIVATE_HANDOFF"
```

The private ZIP runs directly with Python 3.12. Its offline verification checks every file digest and reconstructs both original and research decisions without a network call. Exact terms, source bytes and per-case private outcomes stay in the owner package. The public commit contains only the authorized ranked identities, aggregate eligibility and grade results, source references, and combined commitments.

## Within-week Website revision

The December 2 reissue shared 1,482 event/player/category numerical identities with the first board. Seventeen original identities left and 16 entered. On shared cases, 789 published points and 794 numerical bases changed. The Classic factor and peer denominator stayed identical in all 1,482. Of 837 original exact offers and 901 reissued offers, 574 retained the same event, player, category, book and threshold. Only six of the original 12 Over offers and four of the original 12 Under offers appeared anywhere in the corresponding reissued Top 12. The first Lab selection packet remains bound to its original lines and ranks. [Per-category revision counts](w13-board-revisions.json) · [Offline comparison](../docs/review_board_revisions.py)

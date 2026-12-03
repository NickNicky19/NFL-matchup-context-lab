# Weekly play, period and opportunity forecast audit

The December 3, 2026 producer board still covered Week 13 at 21:50:42 UTC. All 14 games were pregame. The first kickoff was December 4 at 01:15 UTC. The official schedule listed 15 Week 14 games. The verified cluster therefore had no Week 14 issue and no earned Week 13 grade. The 21:41 and 21:50 checks found the same qualified earlier populations after a published schedule revision.

| December 3 readback | Actual population |
| --- | ---: |
| Completed 2026 games with full regulation play coverage and reconciled earlier player/team credits | 179 |
| Qualified earlier team sides | 358 |
| Earlier offensive player appearances in the period builder | 4,209 |
| Play rows with retained individual statistical credits | 23,607 |
| Unique team, Sleeper and GSIS mappings on the Week 13 roster | 1,621 |
| Live research source assets checked by body SHA-256 and publisher metadata | 9 |

The Website board commit was `c218236cc3a5ddeeb449828f11ea382caa35db1e`. The producer issued its numerical board at 16:28:47 UTC and committed it at 16:29:10 UTC. The Lab's canonical first capture was 19:07:50 UTC. The active numerical board is a separate provenance record from the later team, FTN and player-allocation issues. The independent weekly outcome file was still absent at its previously recorded head. Both receipts preserve that state and their actual observation times. [First public source check](weekly-source-check.json) · [Later revision and source check](weekly-source-check-2150.json)

## Original Week 13 evidence and scoring

| Frozen method | Eligible statistical targets | Issued | Support abstentions | Earned finals |
| --- | ---: | ---: | ---: | ---: |
| Team play distributions and appearance-conditioned player marginals | 31,350 | 20,722 | 10,628 | 0 |
| Corrected ordinary-scrimmage FTN marginals | 112 | 112 | 0 | 0 |
| Coherent pass-attempt, carry and target allocations | 2,211 | 1,398 | 813 | 0 |
| Combined | 33,673 | 22,232 | 11,441 | 0 |

Each regulation-halves probability includes three mutually exclusive classes and counts as one target in these totals. Team, player and allocation targets share games and outcomes. The recorded total is an accounting denominator. All 4,060 original team means and P10/P90 pairs, including corrected FTN marginals, matched reconstruction from archived earlier statistics and the original sampled game/weight lists. SHA-256 of the derived empirical distributions is `13166665e2d71aae7c4a199440ca48deae3b0ba0f9e4c1c4be7a8807f993503d`. The original W13 team/player packet itself replayed byte-for-byte at `cb8be32169c693a20fcca24a4c75c076525c6bf271e684e6c975248489c03e91`, including 681 player identities. Outcome statistics will change only after authenticated finals and qualified component sources. [Recovered distributions](weekly-w13-laws.json) · [Replay receipt](weekly-rollover-replay.json)

The public score tables preserve signed error as forecast minus actual, MAE, RMSE and empirical P10–P90 coverage for the relevant products. They score proper binary Brier for binary events, multiclass-sum Brier on ordered zero/one/two qualifying halves, and natural log loss. A zero assigned probability on an observed class increments the infinite-loss count and leaves the JSON mean null. CRPS is the expected absolute distance to the observation minus one half the pairwise expected distance under the frozen law. W13 team marginals and team opportunity budgets supply complete empirical laws. Individual player forecasts with only points or interval summaries report the available scores. The 80% nominal intervals have no demonstrated calibration yet.

Issued and unissued members can both have observed outcomes. A previously unsupported player with an unambiguous original GSIS/role and qualified later offensive participation contributes their actual to the availability denominator. Numerical and probability errors use issued forecasts only. Known zero, unresolved participation, statistical DNP, conditional appearance and venue settlement are separate states. This play product currently lacks an independent DNP feed. Its DNP value is unknown. A numerical or selection advantage cannot yet be attributed to these prospective features.

A passing-rating final retains completions, official attempts, yards, touchdowns and interceptions, the earlier numerical representation, and the exact rational half-up target identity `nfl-passer-rating-rational-half-up-v2`. Earlier W13 forecast points retain their originally issued values. New weekly issues apply the revised arithmetic to earlier player observations. The NFL.com and ESPN displayed ratings can differ on exact half ties. The analytical convention is explicit.

## Subsequent-week operation

On each healthy schedule or manual run of the existing canonical research writer, the workflow reopens the producer board with immutable SHA, Git blob, issuance and first capture. It checks the official full slate, home/away, ESPN and NFL game IDs, kickoff, team-bound roster crosswalks, earlier completed game identities, regulation quarters, game-end indicators, official boxes, play-level credits and source SHA-256. Snap, role and chart limitations propagate through the existing experimental definitions. The original procedures apply to the 2026 regular-season successor weeks 14–18. First-issue clocks use the actual verified intake. The owner-controlled Website/A/B/C common origin and independent W14–18 opportunity study retain their own origins.

The first new issue retains explicit team/player/target identities, points, joint half probabilities, empirical team distributions, corrected ordinary-play FTN flags, allocation scenarios, named and remaining buckets, nine source revisions, registration hashes, separate allocation issuance, and the first slate deadline. Exact betting quotes, source bodies and protected model artifacts never enter this packet. Roster recency, complete preceding game evidence, and the pregame official slate must qualify on the current source. Each temporary staged packet is installed atomically. A retry reuses identical bytes. The oldest existing GitHub artifact takes precedence over a newly calculated packet.

GitHub's artifact API supplies the independent archive digest and persistence clock. The canonical writer downloads that archive and checks every byte, including its file list, authorized workflow, event, branch, SHA, UTC times, original producer, full targets and registrations. Git archives the complete four-file issue with its receipt. A later readback reopens the exact archive and its server metadata after that first Git commit. This produces a separately committed durable receipt for use after artifact retention expires. A source conflict, invalid clock, late artifact, conflicting mutable checkout, or expired archive without a prior verified readback prevents admission. A later Git recovery can admit the complete pregame bytes only when the server archive establishes the earlier availability and its full contents match during subsequent independent readback. The independently timed archive is the external pregame availability evidence. The local Git timestamp supplies a consistency check. No external W14 artifact can exist until the calendar, producer and source clocks qualify.

Grades require the independently confirmed final, original schedule identities and kickoff, source publish time after confirmed final, reconciled official statistics, compatible role and a source-specific revision. Each week keeps its own append-only chain. A later incomplete source retains a prior verified zero or other known result. A concrete correction receives its own trackable revision. A cancelled, interrupted or rescheduled game withholds current grading of that original origin. Eligibility never expands retroactively. The same writer now also invokes the support-aware §64 grader for its separately witnessed W13 cohort. The §67 hosted grader reconstructs the 8,489 original committed keys in memory from verified earlier public derivatives. Its 7,839 supported forecasts and 650 abstentions remained pregame with zero graded keys on December 3. Only aggregate, independently source-bound game contributions and known-outcome masks can enter its public ledger. The alternative owner replay uses the original private case file.

## Independent replay

From the audited source checkout, use the supplied owner runtime and the sealed source directories described below.

```sh
python -m unittest discover -s tests -p 'test_weekly_issuance.py' -v
python -m lab.weekly_issuance_replay --source "$AUDIT3_SOURCE" --out "$PRIVATE_SCRATCH/weekly-rollover"
python -m lab.weekly_issuance_probe --recorded reports/audit4/weekly-source-check-2150.json --source "$WEEKLY_SOURCE" --out "$PRIVATE_SCRATCH/weekly-cold-source"
```

The rollover replay reads the original producer board, four retained earlier period/credit tables and nine locked source bodies. It compares the W13 original byte-for-byte, reconstructs all original team laws, then tests the real 15-game Week 14 schedule using a visibly projected W13 roster and only W1–12 evidence. Its 628 player identities, 120 FTN targets, 90 allocation groups and 21,521 grade components are test fixtures. The fixture's explicit authority field causes archive admission to reject the packet. The tests also execute an isolated hypothetical later-week dispatch, independent artifact recovery, first Git witness, pregame check, independent final, genuine observed zero, partial source revision and later correction. All testing writes to temporary storage.

For the recorded source replay, retain the active board at `website/output/data/week.json` and matching asset bodies in `revised/`, `recorded/` or `cache/<sha256>/`. The command uses the original observation clocks. To perform a new read-only qualification instead, omit `--recorded`. Current-source checks rely on public publisher availability and can point to later source revisions. Both original probe digests are separately reproducible. The operational schedule gate requires a real qualifying GitHub writer and verifier. Predictive admission requires future matched outcomes, proper scores and independent review. [Workflow](../../.github/workflows/research.yml) · [Source and issue verifier](../../lab/weekly_issuance_evidence.py) · [Regression tests](../../tests/test_weekly_issuance.py)

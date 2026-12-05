# Section 81 · Incremental information and exact-line predictions

The most useful historical distinction was between the probability needed to score a whole board and the order needed to select six athletes. Across 1,414 Week 9–12 decisions, the Lab's existing contracted provider-error law scored better than C's saved calibrated preslate law. C's law nevertheless selected three more correct Overs than the Website in the first six, and fewer correct Unders. The uncertainty intervals for selection include no difference. The new test of expected team passing volume produced no meaningful reception improvement. No method earned prospective or production admission. [Saved forecasts](saved-findings.md) · [Opportunity comparison](information-findings.md)

## What was compared

The first registration matched saved forecasts by player, team, opponent, game, category, original book and line, applicable period, statistical action condition and source-board origin. We reopened 2,303 original C H1 v1 cases, checked class order and retained strikes with independently reconciled outcomes. These historical H1 correspondences establish a common retained source origin. They lack complete independent proof of original offer availability. C's near-kickoff H2, private v2, and unmatched A/B cases have separate dispositions. Published original Website W9–12 Top 12 Unders remain 37 wins, nine losses and two statistical DNPs. All six-pick comparisons below are reconstructed, matched lists. [Method and category inventory](saved-inventory.json) · [Registration](saved-registration.json) · [Direct receptions supplement](saved-direct-registration.json) · [Independent checks](qa-crosscheck.json)

The Section 80 ancestry contains 75 source-qualified historical offers with both sides evidenced and 2,639 broader statistical lines. Intersecting the available Section 81 common methods with W9–12 left 32 strict terms, of which 30 had positive-use decisions and two were unknown. The broad intersection had 1,463 terms across 56 games, with 649 Overs, 765 Unders, 15 statistical DNPs, 20 unconfirmed offensive-use records and 14 unknown outcomes. The 1,414 graded decisions represent 168 athletes and 454 athlete-games in four weeks. A game or athlete appearing in several panels is counted once within its comparison. [Full population, qualification and fallback panels](saved-results.json)

| W9–12 probability method | Binary Over Brier | Natural-log loss | Over AUC |
|---|---:|---:|---:|
| C H1 raw, no Classic adjustment | 0.279904 | 0.764063 | 0.5508 |
| C H1 calibrated, no Classic adjustment | 0.269916 | 0.739699 | 0.5568 |
| Lab contracted provider-error law | 0.246799 | 0.686688 | 0.5615 |
| Earlier category prevalence | 0.248484 | 0.690109 | 0.5323 |
| Neutral 0.50 | 0.250000 | 0.693147 | 0.5000 |

For C calibrated minus contracted, the paired Brier difference was +0.023117. The 99.5% game-block interval was +0.008367 to +0.038594 and the week-block interval was +0.003671 to +0.035063. These intervals adjust ten registered comparisons. C calibrated assigned a mean Over probability of 58.02% against 45.90% observed. On the strict 30 decisions C calibrated scored 0.283393, contracted 0.243821 and neutral 0.250000. Both adjusted strict intervals included zero. Complementary Under probabilities were scored once through the binary Over event. On this no-push population the two-class sum Brier equals twice the binary Brier. [Reliability, support and intervals](saved-results.json)

| Broad first six, four weeks | Website | C calibrated | C minus Website |
|---|---:|---:|---:|
| Fixed Over pool, correct per 24 requested | 11 | 14 | +3 |
| Fixed Under pool, correct per 24 requested | 19 | 18 | −1 |
| Complete policy, Over correct per 24 requested | 11 | 14 | +3 |
| Complete policy, Under correct per 24 requested | 19 | 17 | −2 |

All four comparisons filled 24 slots on each side of the broad board. Each adjusted selection interval included zero. On the strict board, complete Website Overs won 5 of 14 filled slots and Unders 4 of 6. C won 6 of 16 filled Over slots and 4 of 7 filled Under slots, with one unknown on each side. Each policy requested 24 slots per side. Strict fixed-side differences were zero. The owner archive binds original orders and lists, with unfilled, unknown, statistical DNP and abstaining states. No venue settlement or six-leg joint distribution qualified. [Same-side, own-policy, all-hit, mixed and capacity results](saved-results.json)

C's saved direct-threshold reception method scored 0.275423 binary Brier on 347 common decided offers, against 0.243047 for contracted. Its six-pick Overs tied Website at 11/24 and its Unders trailed 14/24 to 17/24. On six matched groups with the same position, source, player point and line but different athletes, C direct varied on one and the contracted law on all six. That answers whether a saved law can distinguish identical point/line pairs. It does not establish which feature caused the differences. None of the 583 direct offers provided an adjacent distinct threshold on the same case. The Lab law had 49 such groups and no observed monotonicity violations. [Case-specific variation](saved-results.json) · [Threshold checks](fit-preflight.json)

Existing prior-season reception shrinkage also helped on its narrower 311-decision intersection. Binary Brier fell from 0.270663 for current-season history to 0.257502 with the prior season. Contracted still scored better at 0.240169. Fixed-side first-six wins changed from 10 to 12 for Overs and from 15 to 16 for Unders. Complete-policy wins changed from 12 to 14 and held at 13 respectively. These are secondary development results. [Matched reception controls](saved-findings.md)

## Testing one additional information block

The fixed challenger used the leading quarterback's same-board projected attempts relative to that team's earlier board history. It changed the spread of provider-error draws while preserving the point forecast, historical location and contraction. Same-board forecasts of passing volume reuse information available to the provider. The decision criterion was registered before calculation. The eight retained boards supplied 230 pregame team-board observations. We did not use realized targets, snaps, new outcomes, routes, alignment or target-game game script. [Formula, eligibility and fallbacks](information-registration.json) · [Source locks](information-inputs.json)

| Historical W6–12 decisions | Receptions | Receiving yards |
|---|---:|---:|
| Decided positive-use terms | 1,802 | 1,765 |
| Baseline → challenger binary Brier | 0.245057 → 0.245139 | 0.250856 → 0.250789 |
| First-six complete-policy Over wins per 48 slots | 25 → 26 | 21 → 19 |
| First-six complete-policy Under wins per 48 slots | 26 → 26 | 24 → 24 |

Receptions covered 256 athletes and 98 games in seven graded weeks. Of 1,951 retained reception offers, 77 had no baseline law and 285 used the common missing-volume fallback. The challenger changed 1,093 probabilities and only two side choices. Mean binary Brier worsened by 0.000082 with a 95% game-block interval of −0.000045 to +0.000206 and a week-block interval of −0.000009 to +0.000190. Natural-log loss worsened from 0.683239 to 0.683403. Both reception Over policies filled 42 of 48 slots and shared 40 selections. Neither had an all-hit list. Strict two-sided reception support was 11 decisions and Brier worsened from 0.235089 to 0.236003. The receiving-yard improvement was small and both laws scored worse than neutral. We advance zero new volume-based candidates. [All strata, orders and outcomes](information-results.json)

Separately, three retained Week 13 Website board revisions yielded 734 common pregame identities with 35 player designation changes across 14 games, then 682 common pregame identities with 40 designation changes across 13 still-future games. Among receiving-position players whose own flag changed, reception points changed in 13 of 25 cases with points in both first snapshots, then 15 of 20 cases in both later snapshots. A null designation means unflagged on that board. The original designation and provider row-update clocks are missing. The direction of influence cannot be identified, and the apparent news cannot be inserted into earlier forecast vintages. The private projection and public source locks retain new, missing and unchanged points and teammate changes. [Three immutable source editions](personnel-clocks.json)

## Owner-authorized fits

The owner's instructions were first observed at 2026-12-05 11:25 UTC. We verified the four pinned input files and the original proposals. The receiving-yard ridge reconciled 413 training, 168 diagnostic and 544 exposed replication cases with both features. Among the 544 replication cases (227 athletes, 43 games), raw-provider MAE was 19.9061 yards. Tactical MAE was 19.9459, equal-game peer 20.1395, half Classic 20.1518 and full Classic 20.4805. Across 943 known replication cases including raw fallbacks, raw, tactical and equal-game peer scored 14.4256, 14.4528 and 14.5594. The ridge itself has no fitted coefficients or forecast outputs.

Receptions reconciled 708 W6–8 training decisions (360 athlete-games), 271 W9 diagnostic decisions (141 athlete-games) and 823 W10–12 exposed replication decisions (417 athlete-games). On replication the local probability law scored 0.246544 and fixed contraction 0.244620, with unchanged AUC of 0.5775. Earlier prevalence scored 0.246396 and neutral 0.250000. The proposed fitted logistic calibration remains unevaluated. Independent fixture tests checked the numerical solutions and new code refuses to spend the fit allowance until a C-owned private nonduplication receipt or equivalent artifact is verified. Both budgets remain at zero of one used. C has a proposal-specific request on the existing tracker. No further owner authorization is needed for either pinned proposal. [Fit readiness and conditions](fit-readiness.md) · [Owner authority](owner-authorization.json) · [C coordination](https://github.com/NickNicky19/NFL-matchup-context-lab/issues/1#issuecomment-7437243279)

## Prospective clocks and operational evidence

The canonical Week 14 source request returned Week 13. Sections 79 and 80 each have zero witnessed confirmation weeks and zero requested slots. Five Week 13 origins share 486 original terms with 13 future games at the grade check. Three append-only grade editions per origin were preserved. The source carried 180 official finals and none belonged to those 13 games. A separate capacity check on the frozen board found seven joint-eligible offers across four athletes and three games, sufficient for at most two Website Overs and three Unders. This was a feasibility calculation. The registration still requires eight independently witnessed weeks, 40 contributing games, 48 requested slots and 90% finally qualified coverage, with the registered joint look and adjustments. [Governing comparisons and original clocks](forward.md)

The earlier Section 78 scheduled writer and verifier qualified. A later scheduled writer, 47475181290, published retained research and failed its upstream-health step after anonymous GitHub API rate limiting. Its follow-on verifier skipped. The existing writer now supplies the canonical ranking step with the existing job token for read requests to the public GitHub API. A subsequent genuine scheduled writer and verifier must demonstrate this correction under schedule. No duplicate monitor was introduced. [Specific workflow receipts](schedule-review.json)

The Section 80 auditor's actual private archive and replay JSON matched both owner-provided SHA-256 digests. The supplied-code replay reproduced 540 outputs and passed 704 tests. Independently written recipient checks cover 7,653 classifications, eight primary comparisons and twelve fixed-side comparisons. Section 81 tested the producer's own work separately. Published aggregate evidence binds to source and Pages. Private evidence includes case-level forecasts, outcomes and orders, source projections, checksums and offline replay. [Six specialist responsibilities and independent checks](verification-scope.md) · [Prior recipient scope](prior-recipient-replay.json) · [Independent implementation checks](qa-crosscheck.json) · [Requirement history](requirements.json) · [Release receipt](verification.json)

## Owner decisions

| Question | Decision at this checkpoint |
|---|---|
| What extra information helped? | The existing local contracted provider-error law beat C H1 calibrated on the 1,414-case broad historical population. The new QB-volume block did not improve reception Brier. Independent personnel news has no clock-qualified effect estimate. |
| Which objective improved? | Contracted improved probability quality against C. C recorded three more correct first-six Overs and fewer Unders than Website. The selection intervals admit no change. |
| What explains the difference? | With sides fixed, ordering accounts for the broad +3 Over and −1 Under difference. Allowing complete policies gave −2 Unders. Strict-board coverage limited each method. A later-information advantage was not demonstrated. |
| What was witnessed prospectively? | Original Week 13 issues and their immutable grades. New method comparisons are exposed development evidence. Neither original confirmation had an eligible Week 14 source. |
| What continues? | Keep the Section 79/80 shadow studies, including the existing contracted comparator. Reject escalation of the QB-volume variance rule. Retain the two original one-fit allowances pending C. |
| What is needed next? | C's authenticated proposal-specific dispositions or equivalent saved artifacts, genuine two-sided same-origin offers, coverage through the registered future weeks, and an independent successful scheduled verification of the upstream correction. |

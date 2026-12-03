# First-six statistical probability benchmarks

The full-strength probability selector produced zero all-hit Under tickets in four exposed weeks. Multiplying its six saved marginal probabilities gave an average benchmark of 35.45%. The Website's frozen Under lists produced one all-hit week in four. Applying the same C full-strength marginals to that different membership gave a 25.88% average. These four weekly outcomes cannot validate a joint probability. [Ticket cases and scores](../site/data/ticket_sensitivity/index.json)

## Population and model identities

The Lab registered the secondary calculation before scoring ticket probabilities. The historical W9–12 lists, grades and leg-level diagnostics had already been inspected. C's residuals were developed on W6–7 and calibration used W8 where supported. The saved C artifact at `b4bfa05674f0180f52ffdd655f980d6519095f7c` and pregrade artifacts at `121de616ada5c0298e387044fd49f40118c9bc4d` supplied the marginals and original order. The Lab fit zero models. It verified all 56 twelve-member orders before attaching outcomes, then used only the original six-member prefixes. Exact book, threshold, player, game, horizon and period were joined privately. [Protocol registered at cc3ed0f](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/cc3ed0fb17f6ef2ed649f544bb0fe66ff020e2c1/docs/registrations/first-six-dependence-v1.json) · [Source locks](../registry/probability-audit-inputs.json)

Seven overlapping selectors, two sides and four weeks produced 56 ticket views. Each filled all six slots and had six saved marginal forecasts. There were 44 fully decided ticket views. The remaining 12 each had a known losing leg and at least one unresolved leg. The 336 leg slots included 15 unresolved statistical observations. No selected first-six leg had a recorded statistical DNP or push. Venue settlement remained unknown for every ticket. The same players, games, lists and aggregate labels recur across the 56 views. The results below retain each method and side separately. [Coverage by selector](../site/data/ticket_sensitivity/first_six_benchmark_scores.json)

| Original Under order and marginal source | Complete weeks | Distinct games | All hit | Mean product | Ticket Brier | Fair-leg product Brier | Product log loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Website scaled gap, C full overlay | 4 | 23 | 1 | 0.258836 | 0.243911 | 0.242432 | 0.717582 |
| C no-adjustment probability | 4 | 22 | 1 | 0.253536 | 0.184737 | 0.242432 | 0.553420 |
| C half-adjustment probability | 4 | 22 | 1 | 0.294328 | 0.197823 | 0.242432 | 0.584793 |
| C full-adjustment probability | 4 | 22 | 0 | 0.354527 | 0.130230 | 0.000244 | 0.443366 |

The fair independent six-leg benchmark assigns `1/64` to an all-hit. The full-strength probability selector exceeded that benchmark's Brier by 0.129986 on its own four complete Under tickets. Omitting each week in turn gave differences from +0.104740 to +0.149870. The corresponding Website-membership differences ranged from −0.043242 to +0.090937. These are leave-one-week-out sensitivity ranges. The registered tables report the Over results and all rank-only arms, including their incomplete weeks.

## Dependence and action

The product assumes the statistical leg outcomes are independent. It also assumes each marginal conditional on its own participation transfers to the population where all six participate. On 41 of 56 ticket views at least two legs came from the same NFL game. The Lab computed intersection bounds for six arbitrary dependent Bernoulli outcomes and a second pair of bounds allowing dependence within games with independence across games. Both sets of bounds require marginals on the same conditioning population.

For the W10 full-strength Under list, six players occupied five games. The product was 0.362540. Varying within-game dependence gave 0.351052–0.410879. Allowing arbitrary dependence across all six gave 0.068566–0.807979. The observed ticket contained a losing leg. More weeks, common action qualification and independent prospective calibration are needed to estimate a usable joint law. [Weekly sensitivity rows](../site/data/ticket_sensitivity/first_six_benchmarks.json)

Two clean offline exports using separate copies of the pinned data produced identical files. The public pack SHA-256 is `2502704e43636b1f90f2773620488f5c99a195687631b7f7d709ca79195cab53`. The owner package includes the locked probability inputs under its private `probability` directory. Use the public source tag containing this supplement and an empty output directory.

```sh
python -m lab.ticket_sensitivity --cache "$owner_dir/probability" --out "$temp_dir/ticket_sensitivity"
diff -r site/data/ticket_sensitivity "$temp_dir/ticket_sensitivity"
```

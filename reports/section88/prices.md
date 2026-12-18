# Reception lines across venues · September 2026

**The registered simultaneous comparison had zero qualifying pairs.** A timestamp check across *all* retained versions of two-sided, standard PrizePicks reception half-lines and conventional two-way sportsbook half-lines found no identical cross-venue observations. The 189 eligible PrizePicks snapshots and 7,503 paired book snapshots produced 3,358 candidate timestamp comparisons on matching participant and event keys. The smallest absolute lag was 10.66 seconds. These counts describe observations, not independent football outcomes.

## What the earlier observation sensitivity shows

[Section 88 registration](registration.json) · [Aggregate results, timestamps and input hashes](prices.json) · [Original statistical contracts](../section86/exchange.md)

The historical sensitivity reuses the original boards for Weeks 2 and 3. Each venue contributes its last qualifying observations within 24 hours before the common cutoff. Each retained sportsbook quote requires simultaneous two-way prices at its own half-point line. Each PrizePicks term requires simultaneous More and Less options at its own standard half-point line. Neither source proves continued availability. For the eight weekly discrepancies, six book snapshots came **later** than PrizePicks. The median absolute time gap was 15 hours 43 minutes.

| Registration step | Weekly, Sunday 12:30 Eastern | Each game, kickoff minus 30 minutes |
|---|---:|---:|
| PrizePicks reception terms, all variants in original frame | 18 | 169 |
| Standard | 18 | 35 |
| Paired at one PrizePicks instant | 18 | 31 |
| Half-point eligible | 16 | 25 |
| At least one qualifying sportsbook | 13 | 21 |
| Paired sportsbook presentations | 58 | 93 |
| Equal thresholds excluded | 50 | 84 |
| Unequal presentations | 8 | 9 |
| Distinct PrizePicks terms with a discrepancy | 3 | 4 |
| Distinct games | 2 | 3 |

Each unequal presentation votes More if the PrizePicks line is lower than the book's and Less if higher. The score averages correct votes within each PrizePicks term, then gives each term equal weight. All the votes for each term agreed. No statistical zero, missing outcome or DNP was inferred. Both grade sources agreed on the underlying count throughout the matched half-point samples. All discrepant outcomes were decided.

| Frame and comparator | Less correct | More correct | Confirmed total | Always Less on that support | Always More on that support |
|---|---:|---:|---:|---:|---:|
| Weekly, all books | 1/3 | — | 1/3 | 1/3 | 2/3 |
| Weekly, DraftKings | 0/1 | — | 0/1 | 0/1 | 1/1 |
| Weekly, FanDuel | 0/1 | — | 0/1 | 0/1 | 1/1 |
| Weekly, other books | 1/3 | — | 1/3 | 1/3 | 2/3 |
| Game-specific, all books | 1/3 | 0/1 | 1/4 | 2/4 | 2/4 |
| Game-specific, DraftKings | 0/1 | — | 0/1 | 0/1 | 1/1 |
| Game-specific, FanDuel | 0/1 | — | 0/1 | 0/1 | 1/1 |
| Game-specific, other books | 1/3 | 0/1 | 1/4 | 2/4 | 2/4 |

A dash means no signal on that side. DraftKings and FanDuel point to the same single losing Less case in both frames. All three weekly terms recur in the game-specific frame. The additional game-specific More missed. No rows should be summed. For comparison, randomly assigning the same observed direction mix independently of outcomes would give expected accuracy of 33.3% weekly and 50% game-specific. Within a one-sided subset, the corresponding side's base rate is mechanically identical to the hit rate.

**Decision.** Neither sensitivity justifies a selection rule. The comparisons span two exposed weeks and tiny, overlapping sets of games. Record both venues together at an authorized common origin, with quote clocks, explicit sides, variant, game, participation and action rules. Preserve standalone prices at their own thresholds. Do not assign a different line's probability or price to a PrizePicks term. No settlement, accepted entry, payout, return or prospective validation is established.

**Source and checks.** PropLine via [andyt338](https://www.kaggle.com/datasets/andyt338/graded-player-props-mlb-nfl-23-sportsbooks) and [Hugging Face](https://huggingface.co/datasets/propline/graded-player-props-sample), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived clock, identity, price and line comparisons. The replay verified the original raw file hash, regenerated reception board membership from normalized Section 81A and 82 terms, checked each paired market law, and compared frozen records and Section 82 revised grades with the Section 86 exchange. It requires the original owner-local evidence.

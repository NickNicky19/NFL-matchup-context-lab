# Cross-project NFL research data exchange

The Lab verified 85,543 projections across 16 public products and 192 distinct public partitions. Another four projections have 22,603 owner-controlled statistical records. Counts refer to different units and include overlapping views of the same games. The source editions are `715454e841cdf7e54428893c3fede7e2a4a396ba` and `4b234d38c8d581fabe32e6e4682721ba31ebfc80`. Each product has a declared scope, immutable source reference, typed allowlist, exact identity, definition, count and SHA-256 of the canonical NDJSON. Reopening the uncompressed NDJSON avoids dependence on a particular gzip runtime. [Product and source contracts](../../registry/shared-evidence-v1.json) · [Verified output digests](shared-evidence.json)

| Consumer product | Rows | Unit and use |
| --- | ---: | --- |
| Corrected outcome coverage | 44 | Named retrospective populations and evidence states |
| Player-game identity | 4,209 | Positive offensive player appearances with historical role and exact event |
| Defensive production and efficiency | 6,656 | Week, defense, position and category across separate denominators |
| Team efficiency | 64 | Offensive and defensive views for 32 teams |
| Team rushing direction / passing direction | 1,100 / 3,119 | Team, side and tactical group |
| Individual rushing / passing tendencies | 2,289 / 3,771 | Player, team, side and tactical group |
| Frozen team play / player period estimates | 4,172 / 17,085 | Expected statistical opportunities and outcomes, including abstentions and separately identified FTN revisions |
| Player-period targets / expanded targets | 33,969 / 4,209 | Credited production on observed periods and positive offensive appearances |
| Field provenance | 1,532 | Source versions, observed clocks, coverage and rights for each field |
| Website points | 1,498 | Original published model, event, Sleeper player and category on the December 3 issue |
| Coherent player opportunities | 1,314 | Separate Week 13 issue with 84 team/category budgets, each with an explicit remaining-player member |
| Defensive rank support | 512 | Native, repaired and independently reconciled Week 13 views with omitted-game and omitted-week sensitivities |

The coherent-issue exporter independently checked that player and remaining-player means total their team budgets and their shares sum to one within `1e-9`. It verifies each actual cutoff, issue and kickoff. The original scenario references and frozen allocations are bound separately. The 512 defensive records include recovered zeros and nonzeros, withheld totals, denominator changes and sensitivity to individual games and weeks. These rows support review of ranking stability. Predictive contribution requires a matched evaluation. [Joint opportunity issue](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/4b234d38c8d581fabe32e6e4682721ba31ebfc80/evidence-public/play-distribution/2026-w13-allocations-v1.json) · [Ranking evidence](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/4b234d38c8d581fabe32e6e4682721ba31ebfc80/reports/audit3/rank-support.json)

## Owner-controlled case projections

| Product | Rows | Coverage and restrictions |
| --- | ---: | --- |
| `corrected-grade-bindings` | 8,664 | Literal provider case keys, seven frozen forecast revisions, original literal/registered outcome and a separately bound later grade, source digest, evidence type, roster role and clocks |
| `identity-bridge` | 4,880 | Distinct historical or matched-panel event/player keys, including 31 unresolved GSIS identities. Position refers to the game or its matching weekly roster |
| `prior-workload` | 3,331 | Last earlier feature week, prior games and relevant opportunities on the tactical three-yardage panel. Original row availability at historical cutoff is unknown |
| `position-group-credits` | 5,728 | Team-game, position and category. The first credit-reconciliation edition supports 5,399 totals and withholds 329. The stricter subsequent Week 13 support study has a separate public contract |

The 8,664 cases contain **7,159 numeric grades**, **20 statistical DNPs** and **1,485 unknowns**. The earlier 4,925 numeric observations are preserved. The later edition adds 2,234. All 1,614 retained numeric zeros meet the published verification rule. Six rows carry conflicting source evidence, which remains visible at the case level. Venue action and settlement remain unknown. A revised statistical zero, DNP or new cross-provider identity has its own qualification.

An exact season/week/Sleeper ID and unique roster team on the identified game recovered GSIS for 232 previously unmapped player-game records. This supplies 771 case-level bindings. Forty-eight case records still lack GSIS. Every case now has a historical or event-linked roster position, with the role source identified. A roster assignment supplies neither participation nor an original forecast-time role. The operation changes the identity export and preserves all frozen grades. The seven source origins bind the original generation, protocol cutoff, event kickoff, board Git object and provider-case digest. An individual evidence timestamp is null when the retained verdict lacks a source-specific clock. [Original provider origin calendar](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/84e165b1ee2ccb422a53f3a0354c12850376ccaa/reports/matchup-strength-2026-w1-w12-v1/INPUT_MANIFEST.json) · [Outcome-source registry](../../registry/repair-inputs.json)

## Owner reviews and remaining dispositions

| Owner | Independently observed before this packet | Status of these 20 projections at preparation |
| --- | --- | --- |
| Website | Retrieved earlier Lab repair reports, source registries and the previous offline receipt. Requested the original-key, later-stat/DNP, participation, clock and source-digest binding | Case-level readback and future feature admission pending. [Website intake](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/5e19c35616f4e6dd1746ac0998276c4759edf06c/reports/probability-first-website-v1/DEC03_SOURCE_AND_ORIGIN_INTAKE_V1.json) |
| A | Checked 17 earlier Lab registry objects and four catalogs, found zero matches to its native input fingerprints, and demonstrated no compute, acquisition or storage savings. Existing native source and protected execution requirements apply | New edition readback, native compatibility and scientific contribution pending. [A review](https://github.com/NickNicky19/NFL-forecasting/blob/844e70d6c955a7d1ebb98d02bb02758b7ff7f96e/reports/abc-championship/weekly-qualified-inputs-v3/A/CONTEXT_LAB_REUSE_AND_EVIDENCE_V1.md) |
| B | Reopened an earlier owner-relayed 166-game source. Requested a separate join of the original C v1/v2 external case IDs and ordered memberships to the revised grade, prior unknown and participation evidence | Original C and B horizons, qualified subset, protected retention and model-input contracts require B’s review. [Earlier source readback](https://github.com/NickNicky19/NFL-forecasting-V2/blob/a6b72a2f869e3b900944ba3fb7f4f4fe6c372bbd/reports/history-repair-weekly-20261201/B/weekly/w13-source-handoff-v1/QUALIFIED_HISTORY_V2.json) · [Request](https://github.com/NickNicky19/NFL-forecasting-NGS-C/pull/65#issuecomment-7390984818) |
| C | Confirmed the earlier 505-panel Lab import and its score conventions | New feature/label bytes, native horizons and any proposed agreement experiment require C’s independent disposition. [C acknowledgment](https://github.com/NickNicky19/NFL-forecasting-NGS-C/pull/65#issuecomment-7363620426) |

The Lab can supply one canonical projected body per permissioned use and retain one SHA-256 across owners. An independent owner can reuse an already-held matching digest and validate just its required fields. Measured savings depend on identical inputs, a qualified native horizon and that owner's access and retention contract. Numeric validation or transport readback does not grant model compatibility, scientific admission or execution authority. Each owner returns the exact digest, rows opened, matching identities, permitted use and exclusions through the established channel.

## Offline verification and exchange

Use a checkout with the two pinned data commits in Git history. The reader reopens both editions even if current Pages has advanced. When using detached source archives without Git history, supply extracted editions with `--public-root` and `--supplement-root`. The public command only needs Python 3.12 and Git.

```sh
python -m lab.shared_evidence
python -m lab.shared_evidence --product defensive-rank-support --out "$new_public_dir"
python -m lab.shared_evidence --owner-root "$private_audit_root" \
  --product corrected-grade-bindings --out "$new_private_dir"
python -m lab.shared_evidence --readback "$new_private_dir/corrected-grade-bindings.ndjson" \
  --product corrected-grade-bindings --consumer Website
python -m unittest discover -s tests -p test_shared_evidence.py -v
```

The four owner projections were regenerated from pinned inputs and the output digests checked. The eight focused tests exercised actual public partitions, duplicate identities, data mutation, malformed or late origins, workload leakage, unknown-versus-zero handling, residual-team conservation, field omission and readback failures. A recipient's locally generated readback becomes evidence of recipient access once that owner independently returns it on its established channel. Restricted source bodies, exact offers and private model artifacts stay outside the public tree. [Executable verifier](../../lab/shared_evidence.py) · [Regression tests](../../tests/test_shared_evidence.py)

# Website evidence and public export audit

The December 2, 2026 board contains 1,499 numerical Classic outputs, 197 separately published touchdown event estimates and 837 source-reported offers. All 837 lack qualified, calibrated exact-offer probabilities in this checkpoint. The Lab recovered the board and its prior weeks from the Website’s Git objects. [Public source receipts](../site/data/research/sources/2026-w13.json)

| Source identity | Verified value |
| --- | --- |
| Repository | NickNicky19/nicks-expert-nfl-picks |
| Commit | `6894e30222fd6523c31a4bcc726deadd91375fb3` |
| Root tree | `6f6c9a49d399914446b1753aff59e76fbbfceb43` |
| Board Git blob | `58414b695b8937d78ff6dcf582da21b23889bb3f` |
| Feature cutoff UTC | 2026-12-02T12:24:07.051918+00:00 |
| Board generation UTC | 2026-12-02T12:24:12.954391+00:00 |
| Upstream commit UTC | 2026-12-02T12:24:38Z |
| Verified files | Board, team file, metadata, 12 historical weeks, 10 archives and README |
| Built research manifest SHA-256 at this checkpoint | `962d273634a3d5d49a98e8d90e5d0d4e178ea47e3bd5dd02cf7a0a7d00f060e9` |

The board clock precedes the Wednesday 08:30 Chicago study cutoff. Each query must retain its original origin. The early board cannot supply a missing Wednesday or Thursday owner packet. [Pinned board](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/output/data/week.json)

## Published historical views

| Dataset | Scope at the checkpoint |
| --- | --- |
| Player matchups | 1,499 numerical outputs with a stamped model and base source, 10 numerical categories |
| Touchdown event model | 197 published Poisson event estimates, 432 missing estimates across 629 targets |
| Player game histories | 4,646 verified player/team/event memberships, W1–12, QB/RB/WR/TE |
| Defense descriptive ranks | 6,656 rows across 13 weeks, 32 teams and 16 position/category combinations |
| Team scoring ranks | 416 as-of team/week records. Includes scoring and points allowed plus a separate opponent residual |
| Archived numerical factors | 13,649 W4–12 qualified numerical records. Separate archive model tags unavailable on each row |
| Injury status | 712 board subjects excluding defense units, 455 with a reported status and 257 missing |
| Timeline | 691 initial observations and subsequent status transitions |
| Depth/availability | 941 roster slots, 2,323 entries, 782 entries with a provider ID, 648 same-team current-board matches and 562 entries with a usable status |
| Games | 179 retained completed games through W12 plus the 14 W13 games |
| Offers | 427 DK and 410 Sleeper source-reported book/threshold identities grouped into 442 public coverage rows |
| Chart-PPR | 2,193 older archived factor entries excluded from the numerical export while their scoring/settlement contract is unresolved |
| Original W1–3 historical factors | Missing |

Within a team/position/category the raw allowed mean divides total known production by known player-games. The opportunity rate divides paired production by the sum of known positive denominators. The ranks use only earlier completed weeks and require positive appearance evidence. All unknown target values stay unknown. These 6,656 records are descriptive statistics computed by the Lab. The separately reproduced exploratory defensive factors share the size of this grid and use a different estimator. [Machine definitions, samples and per-partition sources](../site/data/research/manifest.json)

The score residual compares points allowed in each prior game with the opponent’s own scoring average entering that game, requiring at least three even earlier games. No personnel or causal attribution is made. Raw points include defensive and special-teams scoring. As of W13, Dallas ranked first in scoring at 31.25 points across 12 games. Minnesota ranked first in points allowed at 15.91 across 11. [W13 scoring rows](../site/data/research/offense/2026-w13.json)

## Publication scope

GitHub reports no repository-wide license for the pinned Website data. The project owner authorizes the research publication. Public views contain selected source-published model outputs, factual identifiers, derived research statistics, counts, denominators, statuses and source links. This audit relies on authorization for these specific research outputs. The alpha-zero comparison includes the already-published board reference points, including 1,226 provider-based points and 273 fallbacks. Raw third-party feeds, bulk provider projection files, exact commercial quote and price series, report narratives, league/account records, private workbooks, model binaries, complete caches and raw study packets stay outside the public repository. The offer counts measure records already retained on the Website. [Website provenance and inherited project attribution](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/README.md)

Records tie to a commit, partition and stable provider identifiers. The collector verifies the commit’s tree, exact selected paths, Git blobs, SHA-256 digests and lengths. Writers publish complete immutable input files atomically. Export column allowlists constrain each public table. New model and category contracts require review. A second offline build matched all 69 partition files and the manifest byte-for-byte.

## Rebuild

Use a private evidence cache outside this checkout and a new, empty output directory.

```sh
python -m lab.sources --cache /tmp/nfl-lab-inputs --revision 6894e30222fd6523c31a4bcc726deadd91375fb3
python -m lab.export --cache /tmp/nfl-lab-inputs --revision 6894e30222fd6523c31a4bcc726deadd91375fb3 --out /tmp/nfl-lab-public
diff -qr /tmp/nfl-lab-public site/data/research
python -m unittest discover -s tests -p test_sources.py -v
```

The comparison with the served files applies while the served manifest identifies the same revision. Each later source revision receives a different private cache location. The cutover report records the deployment and scheduler state.

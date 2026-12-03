# Frozen Week 13 point origins

All 1,499 numerical points across 14 events exactly reproduce from the original Website board. The independent replay verified the provider player and event IDs, team and opponent, category, numerical value, source model, scheduled kickoff and original pregame scope of every point. The first Lab commit contains the same 113,385 origin bytes still on disk. Two fresh local replays produced identical receipts. [Receipt](origin-audit.json) · [Original origin](../releases/2026/w13/6894e30222fd6523c31a4bcc726deadd91375fb3/origin.json) · [Pinned Website board](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/6894e30222fd6523c31a4bcc726deadd91375fb3/output/data/week.json)

| W13 evidence | UTC time or identifier |
|---|---|
| Original Website feature cutoff | 2026-12-02 12:24:07.051918 |
| Original Website issuance | 2026-12-02 12:24:12.954391 |
| Website commit | 2026-12-02 12:24:38 |
| First recorded Lab capture | 2026-12-02 22:21:59.193637 |
| First Lab Git persistence | 2026-12-02 22:25:46 |
| First Lab commit on the release lineage | `ae7d2e612cb86c285ac9a686fa86f7d780a61582` |
| Source board SHA-256 | `37e907a800133ccdb52f3a0794023746aea91eb28bef9dfda257e63f3301c133` |
| Frozen origin SHA-256 | `1e0dc2fcc71030579526e84e962d4f892ea7c73ad90d79201a8cecf1c5eca9fb` |
| Canonical 1,499-point SHA-256 | `cfa24b26a83cfc4abd073e038a67e62925a516c082fbc73c44f09f82fe2d0e2a` |

A full first-parent Lab checkout identifies the earliest commit carrying the archive and corroborates the first capture against the status and research manifest from that commit. The validation checks the archived producer receipt, source manifest, original origin and historical feature receipt. It independently reconstructs the board's Git tree ancestry from the pinned Website commit metadata, verifies its raw Git blob and SHA-256 and compares the complete canonical cohort. Any intervening edit to a persisted origin or its immutable receipts fails verification even if a later commit restores the original bytes. Source times and the Git committer time are provenance clocks. An exact first public download time would require independent service logs.

Newly collected points retain their original on-disk capture and issuance. A separate grading view holds a new pregame capture until a later verifier can demonstrate first Git persistence before that specific kickoff. An observation first collected at kickoff counts as late. A first persistence during the second containing kickoff cannot qualify as pregame. A genuine zero remains a numerical point. Missing point estimates, anytime touchdown event products and unresolved chart-PPR contracts stay outside this numerical cohort. A missing source cutoff stays explicitly unknown. The receipt describes the Website’s issuance origin. A separately registered Wednesday or Thursday model requires its own forecast and clocks.

From a full checkout and a private directory containing the immutable Website cache, run

```bash
python -m lab.origin_audit --cache /absolute/private/cache
python -m unittest discover -s tests -p test_origin_audit.py -v
```

The CLI accepts `--fetch` to reopen missing pinned public source bytes. It preserves the archived historical files. Eighteen local tests passed, including altered values, identities, clocks, source tree ancestry, later board versions, same-second cutoff boundaries, status history, missing sources, shallow history, file deletions and committed-then-reverted mutations.

# Independently verify a research refresh

An Actions run, its triggering commit, the checkout actually used, the resulting data commit and the site-only Pages commit each have a distinct identity. A frozen board also has its own Website revision. Weekly outcomes can change when the numerical board stays the same.

## Verify the hosted run

Use a successful scheduled or manual research refresh ID from the target repository. The cache must be outside the public checkout and may contain restricted source data.

```sh
python -m lab.verify_refresh "$refresh_run_id" \
  --cache "$private_dir/website" \
  --require-audit1 --require-live \
  --out "$private_dir/run-$refresh_run_id-$verification_id.json"
```

The verifier reads the exact Actions attempt and completed build job. It finds the Git commit containing the matching run URL, event and collection clock. It checks the single-parent persistence commit, its changed paths, its relationship to the trigger and the resulting site tree. It independently reads the Website producer run and artifact metadata. The native Pages build must reference the same tree as the source commit. For a live release the verifier compares SHA-256 over HTTP for the HTML, script, stylesheet, status, each pack manifest and one partition per nonempty pack. It validates every partition’s checksum and row count against the full Git checkout. The receipt records which URLs it checked over HTTP.

Omit `--require-live` to inspect a completed historical deployment after a successor has shipped. A superseded release records the native build URL and the confirmed descendant build. Earlier refreshes used the single-origin receipt format. Omit `--require-audit1` to inspect one of those runs. The verifier requires a fresh output filename for each run audit. Hosted workflow artifacts carry the independent attempt number. A schedule expression appears only when the run recorded it.

## Reopen all historical decisions offline

Pin a full Lab Git clone to the receipt’s `persisted_commit`. A shallow checkout cannot establish first persistence. Run the verifier from the audit-capable Lab revision, with the pinned clone supplied as the data root.

```sh
git clone https://github.com/NickNicky19/NFL-matchup-context-lab.git "$private_dir/checkout"
git -C "$private_dir/checkout" checkout --detach "$persisted_commit"
python -m lab.verify_audit1 --root "$private_dir/checkout" \
  --cache "$private_dir/website" --fetch --receipt "$private_dir/first.json"
python -m lab.verify_audit1 --root "$private_dir/checkout" \
  --cache "$private_dir/website" --receipt "$private_dir/replay.json"
cmp "$private_dir/first.json" "$private_dir/replay.json"
```

The first command invocation retrieves missing immutable Git evidence. The second uses the retained private bytes. An owner handoff with those inputs can start with the second invocation. Preserve the private cache, full Lab Git history and exact audit implementation. Private point and selection case files are regenerated in that cache.

| Evidence | Independent check |
| --- | --- |
| All releases | Inspect first-parent Git history for deleted, restored or amended bytes. Cross-check current blobs and the initial persistence commit. |
| Every original point board | Reopen its pinned upstream commit, tree, blob, SHA-256, model, identities, cutoff, issuance and first Lab Git history. Recalculate every point and eligibility scope. Current admissions also reopen the independently witnessed GitHub push clock or main-branch readback and its commit ancestry. |
| Weekly actuals | Rebuild each upstream directory along the weekly file path from Git object bytes. For a present file, reopen its last modifying commit at the observed head, both file-tree entries, source clock, file size, SHA-256, Git blob and content. An absent file requires proof from the complete directory. Each correction retains its predecessor. |
| Point grades | Reopen the historical receipt prefix for each grade, regenerate case rows and metrics, and compare the public aggregates. Two named commissioning receipts predate per-case SHA fields. Their existing bytes remain independently replayable. A separately labeled forensic receipt preserves the one intermediate Git-only calculation from before the hosted gate. It contributes zero cases to current grades. |
| Selections | Recreate each exact private packet, the eligibility masks and all ordered lists from the pre-slate board and the original registered selector. Reopen the public persistence witness. Regenerate every archived statistical disposition, venue disposition, ticket, ranked slot and public coverage row as of that grading clock. |
| Public packs | Check sequence, row counts and partition hashes, then bind manifests and public readback to the correct Pages release. |

With the first two Week 13 issues in Lab commit `d187a4f1a1c54d480fae26115c736bd3e65b35f9`, an online acquisition and a second offline replay produced identical receipt bytes. The two sources contained 1,499 and 1,498 numerical points. The first grade snapshot for the second issue held all 1,498 until its first Git record. The independent outcome directory showed that the Week 13 weekly file was absent. The single selection freeze contained 34 registered ordered lists. Both the initial and witnessed selection-grade receipts replayed. These are integrity and coverage results.

## Reproduce the research products

The owner verifier builds the private components from supplied material. The public repository retains source locks, schemas, aggregate output, experiment definitions and code. Keep new source revisions in a separate cache path or content-addressed entry, preserve the previous receipt, and compare the resulting report and manifest hashes before replacing a published export.

| Product | Source, registration and replay |
| --- | --- |
| Probability-first scoring and selectors | `registry/probability-audit-inputs.json` locks 28 artifacts, including pre-grading C selections. Run `python -m lab.probability_audit --cache "$private_dir/probability" --out "$output/probability_audit"`. Add `--fetch` to acquire missing pinned artifacts. Compare the complete directory with `site/data/probability_audit`. [Results and score contracts](../reports/probability-first-replay.md) |
| External context history | Use `lab.external` with `--cache`, `--history-db`, `--database`, `--out` and `--receipt`. `registry/external-inputs.json` and companion source, weather and study registries specify the retained versions. The private baseline database comes from the existing `lab.environment` replay. |
| Workload, schedules, prior-snap and rolling chronology | Use the versioned registrations in `docs/registrations`. Run the base workload study, prior-snap supplement and chronology audit in the documented order. The supplement appends its registered datasets to the base output directory. Record case, partition and combined manifest hashes. [Commands and cohort definitions](../reports/workload-study.md) |
| Outcome repair sensitivity | `registry/repair-inputs.json` and `registry/repair-study-v1.json` bind the source versions and cohorts. Run `lab.outcome_repairs` with the pinned factor inputs, environment and identity caches, migrated workbook database, reviewed peer rows and original Top Picks artifact. The owner replay gives the exact command and paths inside the package. [Complete offline replay](verify_audit1_owner.py) |
| Source chronology and fixed research | Original migration, factors, offers and independent law inventory retain their first checkpoint inputs. The owner verifier checks the expected version for each module and reports the executed comparisons. [Initial review and reproduction](independent-review.md) |

The source-verification workflow has read-only GitHub permissions and writes its receipt as an Actions artifact. Running either verifier leaves the Lab, Website, A, B and C refs unchanged. GitHub-native administrative evidence such as the latest Pages build and a specific Actions run remains an online observation. A local archive reproduces the scientific payload and frozen ledger checks independently.

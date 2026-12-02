# Architecture and data contracts

Python 3.12 drives collection, migration, reproduction and evaluation. SQLite provides transactions, foreign keys, indexes, read-only attachment and offline distribution on a standard Python installation. A separate partitioned JSON projection serves browsers without exposing the private database. These choices keep the runtime free of a database server, an odds subscription and a Sheets dependency. A columnar analytics layer can consume the same identity contracts if larger historical populations require it.

## Evidence stores

| Store | Identity and purpose | Persistence |
|---|---|---|
| Workbook checkpoint | Original OOXML bytes, worksheet XML and semantic hashes, every row/cell address, cached value, formula, and source assertion. Distinct views cover both operational methods and the audit workbook. | Private deterministic SQLite build and owner-only portable archive. |
| Website input cache | Repository, commit, tree, path, Git blob, byte length, SHA-256. A network acquisition records its first locally observed completion. Cached bytes with unknown collection time retain that state. | Private, content-verified cache. Upstream bytes stay at the identified immutable Git object. |
| Website ledger | Event and provider player identity, dated memberships, schedule and score, native participation/workload and actual, originally issued point, factor binding, source offer sightings and quote, revision and clocks. | Append-only private SQLite with atomic per-revision transactions. Re-reading an unchanged revision preserves all rows. |
| Multiseason research | nflverse schedule and event index, GSIS player-games, position/workload, injuries and stadium facts, weather vintages and a verified ESPN/nflverse crosswalk. | Immutable source locks and private SQLite generations. Each observation retains its population and field provenance. |
| Public releases | A source manifest, bound upstream run and artifact metadata, an exact observed point cohort, input manifest binding and per-partition digests. | Append-only origin directories on main and a fast-forward-only site tree on gh-pages. Git history retains earlier projections, status checks and forecast revisions. |

To materialize partitioned research alongside the Website ledger, use `python -m lab.derived_store --database "$ledger" --data site/data` for a matching board revision. This adds archive targets with no presumption of participation, matched week-frozen factor and peer-support calculations, raw allowed production and per-opportunity team summaries, and separately timed area forecasts. Source SHA-256 and exact row pointers trace every derivative. Retried unchanged partitions produce no new rows. [Verified counts](../reports/warehouse-derivatives.json)

Open all three private databases with `python -m lab.catalog --website "$ledger" --workbooks "$workbooks" --nflverse "$historical"`. The catalog exposes `event_crosswalk` and `issued_matchups`. It joins source event identity and same-revision membership, while preserving independent player-provider namespaces. Names never resolve a player identity. Use a family-qualified product and origin when joining predictions, offers and results. [Ledger definitions](../schemas/history.sql) · [Workbook views and parity](../reports/migration.md)

## Time and revision identity

Event kickoff describes the game. Source observation describes when a fact applied. Source update describes a revision. Availability requires evidence that the revision existed by a time. Local collection and persistence are separate facts. Cutoff and issuance belong to an identified forecasting procedure. SQL NULL preserves any unknown instant. Timestamps passed to a cutoff gate must include a UTC offset. The Wednesday study has an 08:30 America/Chicago cutoff and 10:00 issuance. Thursday and late Wednesday products carry independent origins.

The new Lab ledger first observed the W13 point board during the afternoon of December 2. First observation preceded kickoff but followed Wednesday's study origin. Each published point revision gets a distinct cohort. An observed cohort qualifies for forward numerical grading only when its recorded first observation preceded its event kickoff. A later retained weekly file can supply a corroborated native outcome once the event is final. Grading uses the frozen point, same player and event and known participating actual, including shortened appearances. All other cases remain pending or explicitly late. Comparing multiple source issuances requires a matched decision origin. The 48 verified W13 interception zeros belong to the input view bound to that board; a different revision must supply its own admissible evidence.

## Scientific products

The website shows saved and retroactively computed factors, descriptive raw/per-opportunity defense, schedule and team scoring controls, player peer traces and exposed error comparisons. Every pack carries its own origin. The ten ordinary numerical categories have distinct denominators. The anytime-TD source event product and incompatible fantasy scoring fields have separate contracts. A verified injury flag, observed exposure, game-time roof decision and player-level performance effect each need different evidence. Unsupported model components remain unpopulated.

The exact-offer contract encodes a decimal line, period, source quote, pricing format, versioned venue rule, conditional Over/Under/push, action and appearance. An action law must normalize within 1e-9. The unconditional vector requires a known nonaction disposition. Missing probability values remain null. The whole-ticket interface preserves ordered membership, DNP, push, void and uncertainty. Only the named independence benchmark multiplies marginal probabilities. [Offer schema](../schemas/exact-offer-v1.json) · [Scoring code](../lab/evaluate.py) · [Bounded experiment registry](../registry/experiments.json)

## Consumer exchange

`python -m lab.exchange --consumer B --out /private/exports/B.jsonl` writes source-bound research records. Substitute Website, A or C to produce the corresponding delivery. Each row includes product/version, provider namespaces, source origin, revision, qualification, sample-size definition and provenance. The current feed exports issued Classic companion factors. All consumers retain control of testing and admission. No publishing endpoint, account or live forecasting writer in another repository is part of this system. [Exchange schema](../schemas/consumer-v1.json)

## Publication boundary

The public projection contains selected derivatives, scientific receipts, authorized source references and coverage. Raw XLSX files, native data feeds, prices and individual exact offers, unlicensed bodies, learned artifacts, private execution state and account data stay outside the checkout. Federal weather responses and their hashes under evidence-public support rechecking game-level joins. All public browser datasets are partition-checked, including on browser read. Website storage accepts only manifest-listed tables and static assets. Qualification also depends on manual source and licensing review for each new product. A hash confirms bytes, and a hash alone confers no redistribution rights.

The free public GitHub workflow uses an ephemeral input cache and retains public derivatives, original point cohorts, permitted weather evidence and pinned input references. Durable retention of restricted provider bytes outside the original upstream and locally built private stores requires an owner-controlled private store. This deployment uses no new paid storage or execution account.

# Historical context cutoffs

The original Website board for 2026 Week 13 had a feature cutoff of 12:24:07.051918 UTC on December 2. None of the 370 dated player reports, 648 exact-player depth listings or 14 area forecasts in the independently checked Lab snapshots met that cutoff. Each has its own source, observation, collection and first persistence evidence. The 14 weather records passed replay against the retained NWS bodies and the pinned parser. Weather describes the area around each facility. Actual roof position and field exposure remain unresolved. [Machine-readable replay](context-cutoffs.json) · [Original point origins](origin-audit.md) · [Weather evidence](../evidence-public/weather/26ca04ad9a7f3b7b731de9a99b301f6dd7b9662c24ff2dc58c023a1c0ab5ae4e.json)

At 22:28:51 UTC, all 1,032 facts were eligible in a counterfactual clock check. This time is the conservative upper bound of the second when the later weather packet first entered the Lab Git history. The result measures availability alone. Each player report is a source-reported status, including statuses such as Active. A depth entry identifies a named slot and ordinal for the same team, event and player ID. The source does not establish how many snaps that player will take or the underlying provider's original depth-report issue time.

The `context_as_of` function uses the shared chronology contract. It checks season, week, stable event ID, franchise designations, kickoff, source revision, report and edition times, availability, collection and first persistence. For area weather it also checks the source age at the requested decision, the complete game window and the required body identities. A late or undated fact cannot replace a prior authenticated fact. Changes to the decision's event, team designations or kickoff select a different snapshot.

## Retained weekly rankings

Perturbing all Week 10–12 scores and individual production left all 20 Week 1–10 offensive and defensive ranking partitions unchanged. The Week 10 comparison covered 32 offense/team rows and 512 role/category defense rows, including raw production, opportunity rates, denominators, score residuals and rank ties. The Week 11 offensive and defensive ranks both changed after Week 10 became eligible. Permuting source player and game rows across all twelve retained weeks left all 26 ranking partitions byte-identical. The companion study independently exercised the two inherited opportunity-rate definitions on actual retained NFL rows. These tests establish the calculation’s ordering on the supplied files. Historical source availability remains a separate requirement. [Ranking hashes](context-cutoffs.json) · [Inherited rate chronology](workload-chronology.json)

```bash
python -m unittest discover -s tests -p test_context_asof.py -v
python -m lab.context_audit --cache /absolute/private/website-cache --weather-cache /absolute/private/weather-cache
```

The audit requires the pinned Website input cache and a full Lab Git checkout. Its optional `--fetch` retrieves the pinned reviewed weather parser if it is missing. Eight regression tests passed. No model coefficients, statuses or historic predictions changed.

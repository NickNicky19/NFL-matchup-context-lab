# NFL Matchup & Context Lab

[Open the live research site](https://nicknicky19.github.io/NFL-matchup-context-lab/)

Explore NFL player matchups, sortable team rankings, comparable player games, forecast histories, injuries, weather and study results. The Lab follows the December 2, 2026 checkpoint and preserves the original Website, A, B and C programs as independent forecasting owners. All new predictive products have research or shadow status.

The initial Week 13 board contains 1,499 numerical forecasts and 837 source-reported offers. The two workbook methods qualify 656 and 919 targets under different rules. No calibrated exact-offer probability qualified. Original Weeks 1–3 saved factors remain unrecovered. The earlier-season research database supports player workload and team/environment studies across 2017–2026.

## Run locally

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m lab.publication
python -m http.server 3000 --directory site
```

Open the served URL to use the static research application. Hash routes and relative assets work both locally and at the GitHub Pages project subpath. The checked-in site works without a Google Sheets, odds or model-serving account.

## Research and operations

- [Master charter](docs/charter.md) and [research program](docs/research-program.md)
- [Architecture, private databases and export contracts](docs/architecture.md)
- [Workbook migration](reports/migration.md) and [source admission audit](reports/handoff-review.md)
- [Reproduced studies](reports/reproduction.md) and [existing probability assets](reports/probability-asset-inventory.md)
- [Deployment and recurring workflow](docs/deployment.md) and [verified cutover status](reports/cutover.md)
- [Independent audit and reproduction](docs/independent-review.md)

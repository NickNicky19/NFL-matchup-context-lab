# Environmental, workload and personnel evidence

## Historical database

The environment study covers 2,383 completed regular-season games from 2017–2025. The checkpoint adds 179 completed and 14 upcoming games in 2026. All 193 retained Website event IDs match the schedule on season, week, both teams and kickoff instant. The join accounts for the LA/LAR team-code difference and converts the schedule’s Eastern times using IANA daylight-saving rules.

The private SQLite generation contains 169,811 linked player-game observations for 5,428 identified athletes. Explicit provider zeroes survive the import. Another 170 weekly rows lack a stable GSIS player ID and remain in the unresolved ledger. Team matching retains the Oakland abbreviation for pre-relocation Raiders events even where the player release labels their franchise LV. Being absent from the player-stat release cannot establish a DNP. These rows carry a separate GSIS namespace and revision from the inherited provider actuals. As a cross-check, nflverse reports 3 completions on 5 attempts for 20 yards for Jaxson Dart in 2026 W2 at the Rams.

The 52,369 weekly injury-report records cover listed positions across the roster. Of these, 52,352 link to a unique team event. The other 17 belong to BUF and CIN in 2022 W17. The retained completed-game schedule has no Bills–Bengals fixture for that week. Both 2024 W15 player-team-week pairs with two records remain separate source rows. Early 2026 W13 has 23 entries across two teams at the pinned release. Practice participation, listed designation, a roster spot, in-game exit and venue settlement are separate facts. The 2025 and 2026 injury releases omit their row-level modification clock. Original pregame availability remains unknown even on older rows that supply that clock.

The public histories aggregate these private-source tables into 4,200 team/position/opportunity rows, 4,153 team/position personnel rows and 3,380 team/context scoring splits. Known positive opportunity, known zero volume and incomplete rows carry separate denominators. Every historical rate uses the opportunity observed in that game. Slot and outside alignment, pregame expected volume and full-personnel causal injury effects require additional evidence.

## Environmental replication

The original workbook’s six sample sizes and rounded point estimates reproduce from nflverse schedule blob 38c10b88a1781e3d5546d768d7c4f095d8e35cb7. These outcomes were exposed before implementation. The independent intervals below use 10,000 resamples of whole seasons, which keeps team and game dependence within the sampled season. Nine seasons contribute to the first five contrasts and three to the last. Three distinct seasons give especially coarse uncertainty. Every row describes an association.

| Comparison | Measure | Sample | Difference | Season-block 95% interval |
| --- | --- | ---: | ---: | ---: |
| Outdoor/open code, wind ≥15 versus 0–7 mph | Combined points | 171 / 760 games | −4.267 | −7.002 to −1.427 |
| Same wind contrast | Combined points minus reported total | 171 / 760 games | −3.173 | −5.712 to −0.634 |
| Dome/closed code versus outdoors | Combined points | 699 / 1,638 games | +3.402 | +1.960 to +4.842 |
| Same roof contrast | Combined points minus reported total | 699 / 1,638 games | +1.619 | +0.628 to +2.590 |
| One game at each team’s home venue within season | Mean home margin | 425 reverse-fixture pairs | +1.531 | +0.798 to +2.138 |
| Within-team home minus away score, 2023–25 | Team points per game | 96 team-seasons | +2.201 | +1.682 to +2.673 |

Home/away groups exclude neutral venues. Stadium and roster composition confound scoring differences. The schedule carries a source roof code and sometimes temperature and wind. Its score, observed weather, rest, surface and total line have heterogeneous availability. The data cannot establish archived forecast vintages, precipitation, play-by-play roof decisions or betting settlement.

The 2026 checkpoint schedule blob is 1232eaebe2f1151e4c7193f729b6a6fde6d98b46. Ten games changed between the exposed environment-study blob and that checkpoint. Eighteen games changed in the later inspected schedule blob e53118da456317b45d6ab1444e0f776b8a3004c9. All changes affect line/price columns. The receipt enumerates the differences. Historical calculations use their specified original source.

## Observed weather and forecast weather

Only 45 of 179 completed 2026 games have both temperature and wind in the checkpoint schedule, including 44 of 123 outdoor/open-coded games. A bounded cross-check retrieved 11 standard KTEB airport reports at MetLife games. Seven of these games lack a temperature/wind pair in the schedule. The latest observation within 60 minutes before kickoff is retained with actual UTC observation time, station distance, temperature, apparent temperature, humidity, wind and gust in knots, direction and prior-hour precipitation in inches. A trace, missing value and measured zero are distinct. These later-retrieved airport observations cannot qualify as contemporaneously captured forecasts or precise field measurements. [Iowa Environmental Mesonet ASOS archive](https://mesonet.agron.iastate.edu/request/download.phtml)

The reviewed Website capture had eight qualified W13 hourly windows at its own late origin. Two unresolved venue names subsequently matched identical tenant-coordinate rows and four name changes linked through stable historical stadium IDs. That secondary coordinate table contains a geographic error. Its older Superdome longitude lies **70.312 km** from the FAA center. The preliminary 22:19 NWS replay succeeded at the requested secondary points, yet one was the wrong location. That run is excluded from the public forecasts. Matching a request to an NWS grid cannot independently verify a stadium.

The corrected Lab capture at **22:23:06.823253 UTC on December 2** matched each venue to a single active FAA facility-center record by name, city and state, and matched the football game on two teams, ID, season, week, neutral state, venue and kickoff. Thirteen secondary coordinates fell within 0.1 km of the FAA center. The FAA release identifies the visual geographic center of each venue and its published AIRAC cycle. Facility-center coordinates describe the stadium’s location. [FAA Aeronautical Information Services stadium data](https://www.arcgis.com/home/item.html?id=67af16061c014365ae9218c489a321be)

The Lab reused the independently reviewed Website v2 weather adapter, with its SHA-256 pinned before loading. All 14 W13 windows covered four hours. All 42 NWS points/hourly/grid source bodies and the event packet replay. Source grid intervals keep their own time and units. The public table shows the first hourly period overlapping kickoff and first overlapping valid grid interval. Game-time roof state remains unknown on these windows. The new observations are later than the prespecified Wednesday study cutoff and carry no player adjustment. The rolling weather intake keeps separate first-capture receipts. [Reviewed Website capture and adapter](https://github.com/NickNicky19/nicks-expert-nfl-picks/tree/bef89b8c8ebab5c6d059b23de681014af7921160/tools/context_shadow)

## Reproduction and operations

The builder requires Python 3.11+ and version-locked inputs. The database and raw third-party inputs belong outside the checkout. From the repository root, substitute the private input-cache paths in these commands.

    python -m lab.environment --cache /path/to/context-cache --website-cache /path/to/website-6894e30 --fetch
    python -m unittest discover -s tests -p test_environment.py -v

The first command reconstructs an immutable generation of the SQLite database in the context cache and atomically publishes the table index after every partition has been sealed. Repeating the same inputs reproduces the public content hashes. The source lock includes asset IDs, SHA-256, lengths and release dates. Later revisions at a mutable nflverse download URL are rejected. An unavailable retired release requires its retained exact bytes. Source commit dates and issue dates alone cannot authenticate the time the Lab originally knew a value. The public source lock and machine receipt can be used without a Google Sheet. [Source lock](../registry/environment-sources.json) · [Study contract](../registry/environment-study.json) · [Executed results and per-source counts](environment-results.json) · [Public NWS replay packet](../evidence-public/weather/26ca04ad9a7f3b7b731de9a99b301f6dd7b9662c24ff2dc58c023a1c0ab5ae4e.json)

The rolling command runs after the producer-bound release using the same private cache root. It locates the exact board through the current source receipt. The latest schedule branch resolves to an explicit commit and data blob before downloading bytes. Only upcoming games inside seven days can qualify. The collector saves first-observation timestamps by URL and SHA, permits one complete acquisition per six-hour UTC slot for an unchanged slate after success, stops requesting on rate limits, and checks elapsed time and bytes. Repeated or started games cannot create backdated forecasts. A changing schedule, unbound venue, source limit, international venue or a newly constructed stadium can leave an explicit gap. A degraded source reports the failure and serves the last successful data. Source bodies and packets are immutable under the public evidence directory.

    python -m lab.environment_refresh --cache /path/to/shared-producer-cache

Government NWS JSON, the FAA public-use stadium layer, authored derived rows and the Lab’s source receipts are public. Raw nflverse and provider feeds, human-authored venue documents and the secondary coordinate file remain in the private cache. No numerical weather or injury coefficient, calibrated offer probability or independent prospective admission occurred here. [nflverse data releases and CC BY 4.0 license](https://github.com/nflverse/nflverse-data) · [Lee Sharpe’s schedule field definitions](https://github.com/nflverse/nfldata/blob/cba021d59705a34d69bb672bf01a7cb4c06148c1/DATASETS.md) · [Secondary geography, ThompsonJamesBliss](https://github.com/ThompsonJamesBliss/WeatherData)

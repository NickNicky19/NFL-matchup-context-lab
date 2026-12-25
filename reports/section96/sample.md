# One private, free data check before any new study

**Spending cap $0.** No new account, API call to a book, subscription, code-based signup, protected model or wager. [SharpAPI free plan](https://sharpapi.io/pricing) advertises DraftKings and FanDuel with a delay of 60 seconds and 12 requests per minute. Verify availability, current terms and limits at intake. No free historical backfill assumed. [Personal internal use and redistribution restrictions](https://sharpapi.io/terms) apply. The public sample covers other sports. The [documented fields](https://docs.sharpapi.io/en/api-reference/odds/) were inspected. No authorized key for this feed was available in the designated runtime.

## Minimum owner step

Use only an owner-authorized private export. If choosing the free plan, review the service's terms and signup yourself. In its own console obtain one pregame NFL regular-season event, one book, a supported receiver receptions market, full game, main lines only. Use the exact event and market identifiers from its catalog, the full response format, no alternate lines or live markets, limit 200. Record UTC request start and completion times, including the published delay. No API key, login or account information belongs in an exchange. Keep returned data in authorized owner-only storage.

Inspect the JSON page with the [offline checker](../../lab/s96_sample.py). Place the unmodified response, a receipt and destination outside the checkout. The receipt is a JSON object with these fields.

| Field | Meaning |
|---|---|
| research_rights_checked | true only after review of permitted internal research use |
| sha256 | lowercase SHA-256 of the actual response bytes |
| started, received | actual UTC timestamps ending in Z |
| period | full_game, explicitly requested |
| season_type | regular |
| book | draftkings or fanduel |
| event_id, market_type | exact request identifiers |

Run from the Lab checkout with its environment active.

    umask 077
    python -m lab.s96_sample PRIVATE_RESPONSE PRIVATE_RECEIPT NEW_PRIVATE_SUMMARY

A missing or conflicting field is a failure or exclusion. The checker preserves nanosecond precision, separates price movement from the feed clock, requires matching sides at the same feed time and explicitly flags incomplete pagination. It always admits zero observations. It cannot authenticate the provenance of a provided receipt or ensure execution. A 60-second delay precludes calling the sample a live price at our original decision clock.

**Next gate.** At least one complete pair with native player and event identity, exact half-point, price, period and timestamps, separately verified against game, player, action and data rights, would justify a larger coverage assessment. The sample alone cannot admit a forecast or change existing studies. A later experiment would need a fixed decision origin and forecasts observed at that origin, coverage denominators, direction and payout rules, external readback and future validation. PrizePicks requires its own authenticated selectable options, terms and payouts. No cross-platform substitution.

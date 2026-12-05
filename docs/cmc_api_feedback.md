# Notes on building with the CoinMarketCap API

## What the API made possible

Three calls give me everything the note needs: a price, a market wide move and a sentiment reading, all with timestamps from CMC itself. The `status.timestamp` on each response is what dates the note, so I never have to trust my own clock. The keyless `/public-api` routes meant I could build and test against real responses before I had a key, and the same parsing code works for both.

`total_market_cap_yesterday_percentage_change` in global metrics was the most useful single field. It saves keeping my own history to know whether the market is up on the day.

The free plan includes 12 months of daily history for quotes, global metrics and Fear and Greed. That was enough to backtest the label on every day of the past year with 16 credits (the `status.credit_count` of the three committed responses in `samples/history_20261204`: 11, 4 and 1), which turned the note from a claim into something I could measure.

CMC's hosted MCP server added what the free REST plan does not give me. With the same free key it returned trending narratives, technical analysis for one coin and a list of upcoming catalysts. The tool descriptions are unusually honest: the macro tool says up front that rows are news derived, unsorted and can include forecasts, which told me exactly what to parse defensively.

## Where it got in the way

1. **Tickers are not unique.** `quotes/latest?symbol=BTC,ETH,SOL` returned 28 coins: 14 using BTC, 8 using SOL and 6 using ETH. The first match is not always the one you mean. I switched to `id=1,1027,5426`, which is exact but means looking ids up first.
2. **v1 and v3 shapes differ.** In v3 quotes, `data` is a list and each coin's `quote` is a list of objects with a `symbol` field. In v1 global metrics, `quote` is an object keyed by currency. Fear and Greed in v3 returns a single object. Each needs its own parsing.
3. **Moving versions.** The v1 quotes and listings routes I first wrote against are marked deprecated in the docs in favour of v3, so I rewrote the client. A changelog entry per route with a removal date would help.
4. **The anonymous limit is low and undocumented in the response.** After a handful of keyless calls I got HTTP 429 with error 1022 ("limit for anonymous access"). That is fair, but the response does not say when it resets, so a client cannot back off sensibly.
5. **Two header names for one key.** REST takes `X-CMC_PRO_API_KEY` and the MCP server takes `X-CMC-MCP-API-KEY`, underscore against hyphen. The same key works for both, but the names are easy to mix up.
6. **The macro list cannot be narrowed.** `get_upcoming_macro_events` has no parameters and returns tens of KB of article text per call, with dates as display strings ("9 December 2026", sometimes with a time). I parse the first three words as a date and drop anything outside 14 days. A date filter and an ISO date field would save most of that.
7. **CMC AI on the free plan.** `GET /v5/cmc-ai/latest` returned HTTP 403 with error 1006 ("Your API Key subscription plan doesn't support this endpoint") on my Basic key on 2026-12-04, so I did not use it.
8. **History limits are only learned by trying.** `/v2/cryptocurrency/ohlcv/historical` returned 403 (error 1006) on Basic while `/v3/cryptocurrency/quotes/historical` worked, and a start date older than 12 months returned 400 with the exact cutoff. The cutoff message is helpful. A table of history depth per plan and endpoint would save the trial and error.

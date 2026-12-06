# CMC Delphi Signal Bridge: DoraHacks BUIDL submission

**Hackathon**: Build with CMC: API Hackathon (#2466)
**Track**: AI Agents and Automation
**Repository**: https://github.com/manderson240/cmc-delphi-signal-bridge

This is the text I paste into the DoraHacks build form, kept in the repo so it stays in step with the code.

## Form fields

### Name
```text
CMC Delphi Signal Bridge
```

### Brief description (118 characters)
```text
Live CoinMarketCap data and CMC MCP context in, a dated, hashed, backtested evidence note out for a prediction market.
```

### Tags
```text
AI Agents, CoinMarketCap API, MCP, Prediction Markets, Python
```

### Team
```text
Mike Anderson
```

### Links
- GitHub: https://github.com/manderson240/cmc-delphi-signal-bridge
- Demo video: https://raw.githubusercontent.com/manderson240/cmc-delphi-signal-bridge/main/docs/cmc_bridge_demo.mp4

### Contact
- Telegram: `manderson240`
- Discord: `miked238725`

## Description

### Why I built this

Forecasting agents often justify a position with something like "sentiment looks bullish", with no date, no numbers and no source. I wanted a tool an agent can call that returns a short note with the exact figures, the CMC timestamp they came from, and a hash that ties the note to the raw responses.

### What it adds over a plain API call

A single quotes call gives a price. It does not say what that price means for one side of one question. The tool joins three endpoints, reads which coin the question is about, fetches it by id so a ticker clash cannot slip in, turns the numbers into a verdict for the side and direction the agent holds, and hashes the raw responses so a forecaster can check the note was not edited. An agent gets one dated paragraph it can cite, through MCP, instead of three JSON blobs to interpret.

It also decides when not to opine. Before it writes a verdict it checks the label against its own 12 month backtest: if the lower end of the 95% interval of the label's hit rate does not clear the rate a random day gets, the note says "I abstain" with the numbers and keeps the raw label visible. This needs no flag. For BTC risk off that is 57 right in 101 calls, interval 0.467 to 0.657, against 0.570. Tests show the note states its verdict when the record is a planted strong signal, and that the interval decides, not the point estimate. The check is in sample over overlapping windows, so it is a weak test and I say so. `uv run cmc-bridge demo --context` prints it.

### How it works

It calls three CoinMarketCap endpoints:

- `GET /v3/cryptocurrency/quotes/latest` with `id=1,1027,5426` for the price, 24h change and market cap of BTC, ETH or SOL
- `GET /v1/global-metrics/quotes/latest` for BTC dominance and the total market cap change against yesterday
- `GET /v3/fear-and-greed/latest` for the index and its label

With `--context` it also calls three tools on CMC's hosted MCP server (`https://mcp.coinmarketcap.com/mcp`, same free key): `get_crypto_technical_analysis` for the 30 day average and 14 day RSI of the coin, `trending_crypto_narratives` for the top narrative, and `get_upcoming_macro_events` for the nearest dated catalyst within 14 days. That context goes into the note and the hash but never changes the label or the abstain decision. The committed keyed capture is BTC only, so offline `demo --context` refuses ETH and SOL with a clear message. `live --context` passes the coin's id for ETH and SOL too, but I have only run it for BTC.

It labels the market risk on (Fear and Greed 60 or more and market cap up), risk off (35 or less and market cap down) or mixed. Given a question, a side and whether YES needs prices up or down, it writes one paragraph saying whether that regime supports, cuts against or is neutral for the side, or that it abstains when the label's own backtest shows no measured edge. The output includes a SHA-256 over the three raw responses, the market address, the side and the note, which anyone can recompute.

### Verification

The repo ships three unedited keyless responses captured on 2026-11-26 at 05:20 UTC in `src/cmc_delphi_bridge/samples/`. The client code that makes the calls is `src/cmc_delphi_bridge/client.py`. Running the offline demo on those responses gives:

"As of 2026-11-26T05:20:17.241Z, CoinMarketCap shows BTC at $60,871.35 (+2.87% over 24h, market cap $1,224.58B), BTC dominance at 58.72%, total market cap +2.56% against yesterday, and the Fear and Greed Index at 10 (Extreme fear). I read that as a mixed market, which is neutral for YES on "Will BTC close the week higher than it opened?"."

One raw response, copied unedited from `src/cmc_delphi_bridge/samples/fear_and_greed_v3.json`. It came from the keyless URL `https://pro-api.coinmarketcap.com/public-api/v3/fear-and-greed/latest`. No API key was used or is stored, these are keyless public-api samples.

```json
{"data":{"value":10,"update_time":"2026-11-26T05:08:10.060Z","value_classification":"Extreme fear"},"status":{"timestamp":"2026-11-26T05:20:08.653Z","error_code":"0","error_message":"","elapsed":1,"credit_count":1}}
```

The note above uses `value` 10 and `value_classification` "Extreme fear" from this response. The date in the note comes from the `status.timestamp` of the quotes response.

`cmc-bridge live --save receipts/now.json` makes the three calls again and saves the raw responses next to the note.

A keyed capture from 2026-12-04 at 15:19 UTC, with the MCP context, is in `src/cmc_delphi_bridge/samples/keyed_20261204/` (the key is not stored). `uv run cmc-bridge demo --context` turns it into a risk off note for BTC that abstains on YES and adds: "BTC is below its 30 day average of $65,360.62 with a 14 day RSI of 18.18, the top trending narrative is Layer 1 (-1.91% over 24h), and the nearest dated catalyst in CMC news within 14 days is "Federal Reserve FOMC Meeting (December 8-9, 2026)" on 2026-12-08." Its digest is `0b11070dee3dac550a3e8a44b5719d39ced0e08b97a9220a9ae513b38668c7d4`.

### Does the label predict anything?

I committed a test plan (`docs/backtest_prereg.md`) before pulling 12 months of CMC history, then applied the unchanged rule to every day. Over 133 directional calls the label was right about BTC's next 7 days 56.4% of the time, against 53.6% for the same label mix on a random day (95% interval 47.9% to 64.5%), and shuffled labels did as well 28.6% of the time. ETH (54.1%, shuffle 49.5%) and SOL (54.9%, shuffle 41.9%) were weaker still. Neighbouring 7 day windows overlap, so the true intervals are wider than shown. The label did not beat chance this year, so I say so: with `--history` the note adds, for the label it just gave, how often the coin actually rose afterwards, for example 44 of 101 risk off days against 153 of 356 days overall, "so treat the label as a description, not a forecast." `uv run cmc-bridge backtest` reruns it from the committed responses.

### How to try it

`uv sync`, then `uv run cmc-bridge demo` with no key and no network. `uv run cmc-bridge live` calls the API (keyless works for a few calls, a free key in `.env` removes the limit). `uv run cmc-bridge mcp` starts the MCP server with two tools, `cmc_market_regime` and `cmc_evidence_note`. `--context` adds the MCP context, and the MCP tool takes `context: true`. `--history` adds the backtest sentence. There are 87 tests that run offline, and the verifier is mutation-tested.

### What the API enabled and where it got in the way

CMC's own `status.timestamp` dates every note, and `total_market_cap_yesterday_percentage_change` saves keeping history. What got in the way: `symbol=BTC` returns 14 different coins, so I request by id. v1 and v3 responses have different shapes. The v1 quotes route I started on is deprecated. The keyless limit returns HTTP 429 (error 1022) with no reset time. The MCP server gave me trending data the free REST plan does not, but the macro tool cannot be filtered and its dates are display text. Details are in `docs/cmc_api_feedback.md`.

### Tech

Python 3.11 standard library only: `urllib` for HTTP, `hashlib` for the digest, a line based JSON-RPC loop for MCP. Tests with pytest.

### Limits

The regime rule is two thresholds, meant to be readable rather than clever. The note covers BTC, ETH and SOL, read from the question, and needs an asset argument when the question names none or several. The tool writes the note but does not post it anywhere.

### Future roadmap

Add more coins by adding their CMC ids, and read whether YES needs prices up or down from the question too.

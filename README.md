# CMC Delphi Signal Bridge

A small tool that turns live CoinMarketCap data into a dated evidence note for one side of a prediction market. It reads the asset the question is about (BTC, ETH or SOL), BTC, the total market cap and the Fear and Greed Index, labels the market risk on, risk off or mixed, and says whether that supports, cuts against or is neutral for the side you hold. When the label's own 12 month backtest shows no edge, it says it abstains instead. Every note carries a SHA-256 over the raw CMC responses it was built from, so anyone with those responses can check it.

The name comes from the oracle at Delphi. The tool does not connect to or post on any particular market.

With `--context` it also asks CoinMarketCap's own hosted MCP server for three things the REST note lacks: where the coin sits against its 30 day average and its 14 day RSI, the top trending narrative, and the nearest dated catalyst in CMC news. That context is added to the note and the hash but never changes the label or the abstain decision. The offline `demo --context` replays one keyed capture, which is for BTC, so it refuses an ETH or SOL question with a message saying so. `live --context` sends the coin's CMC id for ETH and SOL as well, but I have only captured and run it for BTC.

It runs as a CLI or as a stdio MCP server, so an agent can call it as a tool. It uses only the Python standard library.

I built it because forecasting agents tend to write notes like "the market looks bullish" with no date and no numbers. A note that names its source, its timestamp and the exact figures, and can be traced back to the bytes it came from, is much easier to trust or argue with.

![Architecture](https://raw.githubusercontent.com/manderson240/cmc-delphi-signal-bridge/main/docs/architecture_diagram.png)

Demo video (166 seconds, 2560x1440, narrated): [cmc_bridge_demo.mp4](https://raw.githubusercontent.com/manderson240/cmc-delphi-signal-bridge/main/docs/cmc_bridge_demo.mp4). It covers the REST note, the CMC MCP context and the backtest. Its code panels are cut from the source, and every terminal panel is real output from the captured responses.

## For judges

| Criterion | Evidence |
|---|---|
| Does it work (30) | `uv run pytest -q` prints 88 passed with no network. `uv run cmc-bridge demo --context` rebuilds the keyed 2026-12-04 note from the committed responses and its digest `0b11070d...668c7d4` |
| Does the agent do something a plain API call could not (25) | One quotes call gives a price. The note joins three endpoints, reads the coin from the question, gives a verdict for the side held and hashes the raw responses. It runs as a stdio MCP tool, see Quickstart. It also checks its own label against its own 12 month backtest and says when to abstain: every evidence record has an `edge` field, and for BTC risk off it reads `abstain: true` because the hit rate 57 of 101 has a 95% interval of 0.467 to 0.657 that does not clear the 0.570 a random day gets. See "When the tool abstains" |
| Interesting use of the API (20) | Three REST endpoints, three tools on CMC's hosted MCP server, and 12 months of history from three historical endpoints for a backtest planned before the data was pulled, see "Does the label predict anything?" |
| Code quality and documentation (15) | Standard library only, 1,046 lines in `src/cmc_delphi_bridge/`, 87 tests, [docs/cmc_api_feedback.md](docs/cmc_api_feedback.md) |
| Presentation (10) | The diagram and demo video above, 166 seconds |

Visible real API call: the REST call is `CMCClient.get` in `src/cmc_delphi_bridge/client.py` and the MCP call is `CMCMCPClient.call_tool` in `src/cmc_delphi_bridge/cmc_mcp.py`. The responses they returned on 2026-12-04 at 15:19 UTC, with a key, are committed unedited in `src/cmc_delphi_bridge/samples/keyed_20261204/`. For example `fear_and_greed_v3.json` holds `"value": 4` and `"value_classification": "Extreme fear"` under `status.timestamp` 2026-12-04T15:19:34.253Z. The key is not stored.

Read-only commands to check, last run 2026-12-05 (`demo` and `backtest` use committed responses, so their output does not change):

```bash
uv run cmc-bridge demo --context       # note and sha256 from the keyed capture
uv run cmc-bridge backtest             # BTC 133 calls, 75 right, 56.4%
uv run cmc-bridge live                 # three live calls, needs network and optionally a key
```

## Quickstart

```bash
uv sync
uv run cmc-bridge demo                                  # offline, from the captured responses
uv run cmc-bridge demo --question "Will ETH close the week higher than it opened?"   # reads ETH from the question, with its own price, move and market cap
uv run cmc-bridge demo --question "Will BTC fall below $55,000 this week?" --side NO --yes-means down
uv run cmc-bridge demo --context                        # offline, from the keyed capture with MCP context
uv run cmc-bridge live --save receipts/now.json         # three live calls, saves responses and note
uv run cmc-bridge live --context                        # plus three calls to CMC's MCP server (needs a key)
uv run cmc-bridge demo --context --history              # plus how often BTC rose after days with the same label
uv run cmc-bridge backtest                              # the 12 month backtest, from the captured history
uv run cmc-bridge mcp                                   # stdio MCP server
```

For `live`, put a free key in `.env` (`cp .env.example .env`, then set `CMC_API_KEY`). The keyless routes work for a few calls and then return HTTP 429 with error 1022.

The MCP server has two tools. `cmc_market_regime` returns the numbers and the label. `cmc_evidence_note` takes `market_address`, `question`, `side` and optional `yes_means` and `asset` (BTC, ETH or SOL). Without `asset` it reads the coin from the question, and refuses when the question names none or more than one. Both take `offline: true` to use the captured responses. `cmc_evidence_note` also takes `context: true` to add the MCP context and `history: true` to add the backtest sentence.

```json
{"mcpServers": {"cmc-bridge": {"command": "uv", "args": ["run", "--directory", "/path/to/cmc-delphi-signal-bridge", "cmc-bridge", "mcp"]}}}
```

## CoinMarketCap endpoints

Three calls per note, one credit each:

| Endpoint | What I use from it |
|---|---|
| `GET /v3/cryptocurrency/quotes/latest?id=1,1027,5426&convert=USD` | price, 24h change and market cap of the asset the note is about (BTC, ETH or SOL), plus BTC for context |
| `GET /v1/global-metrics/quotes/latest?convert=USD` | BTC dominance and `total_market_cap_yesterday_percentage_change` |
| `GET /v3/fear-and-greed/latest` | index value and its label |

With `CMC_API_KEY` set, the client calls `https://pro-api.coinmarketcap.com` with the `X-CMC_PRO_API_KEY` header. Without a key it calls the same routes under `/public-api`, which CMC serves anonymously with a low rate limit.

Coins are requested by CMC id, not by ticker. Asking for `symbol=BTC` returns 14 different coins that use that ticker.

With `--context`, three more calls go to CMC's hosted MCP server at `https://mcp.coinmarketcap.com/mcp` (HTTP, header `X-CMC-MCP-API-KEY`, the same free key):

| MCP tool | What I use from it |
|---|---|
| `get_crypto_technical_analysis` with `id` | the 30 day simple moving average and the 14 day RSI of the coin |
| `trending_crypto_narratives` | the narrative ranked first and its 24h market cap change |
| `get_upcoming_macro_events` | the nearest event dated within 14 days of the quote timestamp |

Trending data is not on the free REST plan, but the MCP tool returned it with a free key. The macro list is news derived, unsorted and has display dates such as "9 December 2026", so I parse the date, drop rows outside the window and take the nearest.

## Real responses in the repo

`src/cmc_delphi_bridge/samples/` holds three unedited responses from the keyless API, captured on 2026-11-26 at 05:20 UTC. The offline demo and the tests run on them. `uv run cmc-bridge demo` prints JSON. Its `note` and `sha256` fields are:

```
As of 2026-11-26T05:20:17.241Z, CoinMarketCap shows BTC at $60,871.35 (+2.87% over 24h, market cap $1,224.58B),
BTC dominance at 58.72%, total market cap +2.56% against yesterday, and the Fear and Greed
Index at 10 (Extreme fear). I read that as a mixed market, which is neutral for YES on
"Will BTC close the week higher than it opened?".

86d26728312abc3f6bffb4dcca5960e31a703d891aca1ca9ed3b0ed58d7df93e
```

Fear at 10 points down and a market cap up 2.56% point up, so the rule calls it mixed.

`src/cmc_delphi_bridge/samples/keyed_20261204/` holds a keyed capture from 2026-12-04 at 15:19 UTC: the same three REST responses and the three MCP tool results for BTC, taken in one run of `live --context`. The key itself is not in any file. `uv run cmc-bridge demo --context` gives:

```
As of 2026-12-04T15:19:33.871Z, CoinMarketCap shows BTC at $51,206.03 (-4.69% over 24h, market cap $1,030.26B), BTC dominance at 56.10%, total market cap -3.43% against yesterday, and the Fear and Greed Index at 4 (Extreme fear). I read that as a risk off market, but I abstain on YES: from 2025-12-07 to 2026-11-27 the label's hit rate 57/101 has a 95% interval of 0.467 to 0.657, which does not clear the 0.570 a random day gets. The raw label would say it cuts against YES on "Will BTC close the week higher than it opened?", and I do not count that. CMC's MCP server adds context that does not change that reading: BTC is below its 30 day average of $65,360.62 with a 14 day RSI of 18.18, the top trending narrative is Layer 1 (-1.91% over 24h), and the nearest dated catalyst in CMC news within 14 days is "Federal Reserve FOMC Meeting (December 8-9, 2026)" on 2026-12-08.

0b11070dee3dac550a3e8a44b5719d39ced0e08b97a9220a9ae513b38668c7d4
```

## How it works

- Risk on: Fear and Greed at 60 or more and total market cap up on the day.
- Risk off: Fear and Greed at 35 or less and total market cap down on the day.
- Anything else is mixed.
- `--yes-means up` (the default) says a YES outcome needs prices to rise. Use `--yes-means down` for questions like "Will BTC fall below X?". Read raw, risk on supports the side that needs prices up, risk off supports the side that needs them down, and mixed is neutral for both. The note only states that verdict when the label's own backtest clears its noise band, see "When the tool abstains".

The digest is `sha256` of the canonical JSON (sorted keys, no spaces) of `{"responses": {quotes, global_metrics, fear_and_greed}, "market_address", "side", "note"}`. With `--context`, `responses` also holds `mcp_context`, the asset and the three tool results as the exact text CMC returned. `evidence_digest()` recomputes it.

## Does the label predict anything?

I wrote the test plan in `docs/backtest_prereg.md` and committed it before pulling any history. Then I applied the unchanged rule to every day of the last 12 months of CMC data (`GET /v3/cryptocurrency/quotes/historical`, `GET /v1/global-metrics/quotes/historical` and `GET /v3/fear-and-greed/historical`, all on the free plan, saved unedited in `src/cmc_delphi_bridge/samples/history_20261204/`) and checked whether each coin was higher 7 days later.

| Coin | Directional calls | Right | Hit rate (95% interval) | Same label mix on a random day | Shuffled labels doing as well |
|---|---|---|---|---|---|
| BTC | 133 | 75 | 56.4% (47.9 to 64.5) | 53.6% | 28.6% of 10,000 |
| ETH | 133 | 72 | 54.1% (45.7 to 62.4) | 53.6% | 49.5% |
| SOL | 133 | 73 | 54.9% (46.4 to 63.1) | 53.6% | 41.9% |

Days run from 2025-12-07 to 2026-11-27 (356 days with a price 7 days later). Neighbouring 7 day windows overlap, so the real intervals are wider than shown. The label did not beat chance over this year. Risk off days were followed by a BTC rise 44% of the time (44 of 101), close to the 43% of all days (153 of 356).

So I do not present the label as a forecast. With `--history`, the note says this in numbers for the label it just gave, for example "BTC was higher 7 days later after 44 of 101 risk off days (44%), against 153 of 356 days overall (43%), so treat the label as a description, not a forecast." A forecaster then knows how much weight to give it. If a future year shows a shuffle result under 5%, the same sentence says the label has carried some signal instead. The `history` field in the output carries the SHA-256 of the three historical responses (`64899d62...fd8809`). `uv run cmc-bridge backtest` reruns it in about a second.

## When the tool abstains

The backtest above says the label has not earned a position, so the note says so itself.

What abstains where:

- Every note, with no flag, checks the label against the committed 12 month backtest before it writes the verdict. This needs no network and no `--history`.
- For a risk on or risk off label, it takes the label's hits (risk on followed by a rise, risk off by a fall), the 95% Wilson interval, and the rate a random day gets for that direction. If the lower end of the interval does not clear that rate, the note says "I abstain on YES" (or NO) with those numbers. The raw label stays visible: the sentence still says it read a risk off market and what the label would have said, and `label_verdict` holds that wording as data.
- A mixed label was already neutral and is never a directional call, so nothing changes there.
- The `edge` field carries the numbers and `abstain`. `--history` adds the separate sentence about how often the coin rose after days with the same label.

On the committed history it abstains for every coin and both directions. For BTC risk off it has 57 right in 101 calls, interval 0.467 to 0.657, against 0.570 for a random day, so `uv run cmc-bridge demo --context` prints the abstaining note above. The note digest covers the raw responses and the note text. The history numbers inside the note come from `uv run cmc-bridge backtest`, and `edge.history_sha256` (`64899d62...fd8809`) names the data they came from.

It is not hard wired. Tests show the note states its verdict when the record is a planted strong signal, that forcing the check to pass turns the note back to a verdict, and that 3 of 3 right still abstains because the interval, not the point estimate, decides.

This is a weak test. It scores the same 12 months the rule was shown, in sample, and neighbouring 7 day windows overlap, so the interval is narrower than the data supports. It cannot show the label has no edge, only that this year gave no evidence of one. I would rerun it each month.

## Configuration

| Variable | Read by | Required |
|---|---|---|
| `CMC_API_KEY` | `load_api_key()` in `client.py`, from the environment or a local `.env` | No. Without it the client uses the keyless `/public-api` routes, which are rate limited. `--context` needs it, because CMC's MCP server has no keyless access. The offline `demo` and the tests never need it. |

## Tests

```bash
uv run pytest -q    # 87 tests, no network
```

They cover:

- The regime thresholds on both sides of each boundary and every regime, side and direction combination, including mixed.
- ETH and SOL notes built from their own captured quote, an unknown asset rejected, the asset read from the question, and a question naming no coin or two coins refused.
- Picking BTC by id when another coin shares the ticker, a Fear and Greed value of 0, and a missing Fear and Greed value raising an error instead of being guessed.
- The digest changing when any one of the three responses changes, even in a field the note does not use.
- Keyless versus keyed URLs and headers, the CLI, and the MCP server over stdio.
- For the MCP context: the numbers read from the keyed capture, context never changing the regime or verdict, the digest changing when a tool result changes while the plain digest stays the same, context for one coin refused for a note on another, the catalyst window skipping past, far and undated rows, the key header and session id sent to CMC, tool errors and malformed MCP content giving a clean error, common date spellings, a notification arriving ahead of the reply, and no REST credits spent when `--context` has no key.
- For the abstain check: it abstains on the committed history for every coin and direction, states the verdict when the record is a planted strong signal, follows the interval and not the point estimate, and the note follows the check with no flag.
- For the backtest: the same rule as the live note at every threshold, a planted signal found and labels unrelated to the future not called a signal, the forward return looking exactly 7 days ahead, the Wilson interval, the history digest, and the committed numbers in the table above.

I also mutation-tested the verifier. Each of eight deliberate bugs (threshold off by one, `and` swapped for `or`, a verdict that always says supports, the side flip removed, selecting by ticker, a digest without the responses, `or 50` or a `.get(..., 50)` default on the index read) makes at least one test fail.

## Limits

- The regime rule is two thresholds, not a model. It is meant to be read and argued with, not trusted blindly.
- The note covers BTC, ETH and SOL. It reads the coin from the question by name or ticker, and needs `--asset` when the question names none or several.
- The tool builds the note. It does not post it to any market.
- The macro catalyst comes from news text, so a dated forecast in an article can show up as an event. CMC's tool description says the same. The note calls it a catalyst in CMC news, not a scheduled event.

API notes, including what got in the way: [docs/cmc_api_feedback.md](docs/cmc_api_feedback.md).

## Future roadmap

Add more coins by adding their CMC ids, read whether YES needs prices up or down from the question too, and refresh the backtest each month so the history sentence tracks the latest 12 months.

## Hackathon deliverables

- Repository: this one, MIT licensed.
- Architecture diagram: `docs/architecture_diagram.png`.
- Demo video: `docs/cmc_bridge_demo.mp4`, 166 seconds, 2560x1440, narrated.
- BUIDL text: `BUIDL_SUBMISSION.md`.
- API notes: `docs/cmc_api_feedback.md`.

## License

MIT, see [LICENSE](LICENSE).

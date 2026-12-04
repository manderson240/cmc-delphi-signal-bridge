# Backtest plan, written before running it

Written 2026-12-04 before I pulled any history. The regime rule was fixed on 2026-11-26 and is not tuned here.

## Question

When the note says risk on or risk off, does the coin's price over the following 7 days move the way the label points more often than it does on an average day?

## Data

All from CoinMarketCap with a free Basic key, which allows 12 months of history:

- `GET /v3/cryptocurrency/quotes/historical` daily for BTC (1), ETH (1027) and SOL (5426)
- `GET /v1/global-metrics/quotes/historical` daily, for the total market cap
- `GET /v3/fear-and-greed/historical`, daily values

The raw responses are saved in the repo so anyone can rerun the numbers.

## Method

- For each day t, the regime uses the Fear and Greed value on day t and the change in total market cap from day t-1 to day t, with the same thresholds as the live note (60 or more and up is risk on, 35 or less and down is risk off, anything else mixed).
- The outcome is the coin's price change from day t to day t+7. Days without a price 7 days later are dropped.
- A call is right when risk on is followed by a rise or risk off by a fall.
- Base rate: how often a randomly chosen day's 7 day change has the same sign the label predicts, over all days in the window.
- Main number: hit rate of directional calls with a 95% Wilson interval, per coin, next to the base rate.
- Significance: the regime labels are shuffled across days 10,000 times (seed 0) and I report how often a shuffle does as well as the real labels.
- Overlapping 7 day windows mean neighbouring days are not independent, so the interval is too narrow. I say so next to it rather than claim more than it shows.

## What I will do with the result

Report it in the README whatever it says. If the hit rate is not clearly above the base rate, the README will say the label is a description of the market, not a forecast. The rule will not be changed to fit the year.

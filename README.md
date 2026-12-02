# BTC Race 24h — make.fun entry

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/luthfi130502/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/luthfi130502/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Entry for the make.fun bounty "Race a BTC trading bot live for 24 hours": https://make.fun/bounty/btc-race-24h-20261201-1800

A trend-riding bot for 1-minute cbBTC bars (stdlib-only Python, NDJSON protocol):
a long opens only once the trend is confirmed — fast EMA (12) clears slow EMA
(72) by 25 bps, price sits above the slow EMA, and the slow EMA is rising. The
position is then held with a hard stop 150 bps under entry and a wide disaster
trailing stop 300 bps under the peak since entry. Dev-window grade-local:
net PnL +$28.65 on $1,000, max drawdown 1.94%, deterministic.

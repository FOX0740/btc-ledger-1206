# BTC Ledger Trading Bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/FOX0740/btc-ledger-1206/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/FOX0740/btc-ledger-1206/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A deterministic trend-following bot for the [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) competition on [make.fun](https://make.fun). It starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, scored on final BTC × (1 − worst drawdown).

## How it works

See [STRATEGY.md](STRATEGY.md) for the full description. In short: slow EMA trend following (24/72-period EMAs plus a 36-period momentum filter) with a 5% stop-loss, a 4% trailing stop, an 8-step re-entry cooldown, and no new buys in the last ~8 steps. The bot keeps its own exact-integer ledger mirroring the harness rules, so every size decision is based on its true total holdings.

## Practice result

Graded locally with the kit's own grader on the practice window (2026-12-01 → 2026-12-04, 288 steps):

- **Score: 1.017932 BTC** (final BTC × (1 − worst drawdown))
- Final BTC: 1.044670 BTC
- Worst drawdown: 2.559%
- Trades: 9 (ETH 1, SOL 3, RAY 5), 0 of 864 decisions rejected
- Two executions reproduced byte for byte

## Run it

```sh
python3 main.py < candles.ndjson
```

The bot reads one candle line per asset on stdin (`{"asset":"ETH","t":...,"open":"...","high":"...","low":"...","close":"...","volume":"0"}`) and answers each line with exactly one decision line (`{"action":"hold"}`, `{"action":"buy","pct":N}` or `{"action":"sell","pct":N}`). Python standard library only, no network, no randomness — fully deterministic.

## License

MIT — see [LICENSE](LICENSE).

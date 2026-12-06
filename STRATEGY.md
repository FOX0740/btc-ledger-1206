# STRATEGY.md — BTC Ledger trading bot

## The game

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY
against BTC on 15-minute candles. Every trade costs 0.3% and must be at
least 20% of total holdings; orders fill at the next candle's open. The
score is final BTC × (1 − worst drawdown), so losing less matters as much
as gaining more: a strategy that rides uptrends and sits in BTC through
downtrends beats one that trades often.

## What the practice data showed

On the practice window (2026-12-01 → 2026-12-04) all three assets drifted
+7–10% against BTC, but 15-minute returns are noisy (standard deviation
0.3–0.5% per bar, lag-1 autocorrelation slightly negative). A first fast
version (8/32 EMAs, tight 1.5–2% stops) made 46 trades and finished at
0.982 BTC — the 0.6% round-trip fees and whipsaw exits ate the whole
uptrend. Slow, sticky signals win on this data.

## Decisions

Per asset, the bot keeps the close history, a 24-period fast EMA, a
72-period slow EMA, and the 36-period (9-hour) return. It also keeps its
own exact-integer ledger (BTC balance, positions, pending orders)
mirroring the harness rules, so sizing is always based on true total
holdings E and never asks for more BTC than it has. Pending orders are
applied at the next candle's open, exactly as the harness fills them.

**Buy** (34% of total holdings; 20% fallback if the BTC balance cannot
cover 34%) when all of these hold:

- at least 48 candles of history for the asset (warm-up);
- fast EMA above slow EMA, and the close above the slow EMA;
- the 36-period return exceeds +1.0%;
- the close is not more than 3% above the slow EMA (do not chase an
  overextended move);
- no position in the asset already, at least 8 steps since its last exit,
  and fewer than 280 candles seen (no new buys in the last ~8 steps: an
  order decided on the last step never fills, and a late buy cannot earn
  back its fee).

**Sell** the whole position (pct 100) when any of these holds:

- fast EMA crosses back below slow EMA (trend reversed);
- the close falls 5% below the entry close (stop-loss);
- the close falls 4% below the highest close since entry (trailing stop).

Otherwise **hold**.

## Determinism

No randomness, no wall-clock, no network, no file I/O. Two runs on the
same candles give byte-identical decisions (verified on the practice
window: 864/864 answers identical).

## Practice result (kit grader, dev window)

Score 1.017932 BTC · final 1.044670 BTC · worst drawdown 2.559% ·
9 trades (ETH 1, SOL 3, RAY 5) · 0 of 864 decisions rejected.

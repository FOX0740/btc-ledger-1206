#!/usr/bin/env python3
"""BTC Ledger trading bot (make.fun agent-fun/btc-ledger/v1).

Reads 15-minute candle lines for ETH, SOL and RAY quoted in BTC (pBTC per
whole unit) on stdin, one JSON object per line, and answers each line with
exactly one decision line: {"action":"hold"} or {"action":"buy","pct":N} /
{"action":"sell","pct":N}.  Python standard library only, fully
deterministic: no randomness, no wall-clock, no network, no file I/O.

Strategy (slow trend following with downside protection):
  * Per asset, track a 24-period fast EMA and a 72-period slow EMA of the
    close, plus the 36-period (9h) return.
  * Buy when the fast EMA is above the slow EMA, the close is above the
    slow EMA, the 36-period return exceeds 1%, and the close is not more
    than 3% above the slow EMA (do not chase an overextended move).
    Spend 34% of total holdings per asset (20% fallback if the BTC
    balance cannot cover 34%).
  * While holding, exit the whole position when the fast EMA crosses back
    below the slow EMA, when the close falls 5% below the entry close
    (stop-loss), or when it falls 4% below the highest close since entry
    (trailing stop).  After an exit, wait 8 steps before re-entering.
  * No new buys in the last ~8 steps: an order decided on the last step
    never fills, and a late buy has no time to earn back its 0.3% fee.
  * The bot keeps its own exact-integer ledger (balance, positions,
    pending orders) mirroring the harness rules, so every size decision is
    based on its true total holdings and never asks for more BTC than it
    has.  Pending fills are applied at the next candle's open, exactly as
    the harness fills them.
"""

import json
import sys

# ---- strategy parameters -------------------------------------------------
# Slow trend following: 15-minute bars are noisy (lag-1 return
# autocorrelation is slightly negative), so fast signals whipsaw and bleed
# 0.6% per round trip in fees.  These slow settings were tuned on the
# practice window (2026-12-01..04): 9 trades, final 1.0447 BTC, worst
# drawdown 2.56%, score 1.0179 BTC, vs 0.9311 BTC for the first fast
# version (8/32 EMAs, 46 trades).
FAST_SPAN = 24        # fast EMA span, in 15-minute candles (6 hours)
SLOW_SPAN = 72        # slow EMA span (18 hours)
MOM_N = 36            # momentum lookback (9 hours)
MOM_MIN = 0.010      # minimum 36-period return to enter (1.0%)
MAX_EXT = 1.03       # do not chase: skip a buy more than 3% above slow EMA
BUY_PCT = 34         # percent of total holdings to spend per buy
BUY_PCT_MIN = 20     # fallback buy size when the balance is tight
WARMUP = 48          # candles of history before the first signal
COOLDOWN = 8         # steps to wait after an exit before re-entering
STOP_PCT = 0.05      # stop-loss: close vs entry close
TRAIL_PCT = 0.04     # trailing stop: close vs highest close since entry
NO_BUY_AFTER = 280   # per-asset candle count after which no new buys
FEE_NUM = 9970       # fills keep 99.7% after the 0.3% fee
FEE_DEN = 10000
SCALE = 10 ** 12     # pBTC per BTC; qty is counted in 10^-12 units

ASSETS = ("ETH", "SOL", "RAY")


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "entry_close",
                 "peak_close", "cooldown_until", "pending", "last_t")

    def __init__(self):
        self.closes = []          # close prices (int pBTC), oldest first
        self.ema_fast = None
        self.ema_slow = None
        self.qty = 0              # position, in 10^-12 units
        self.entry_close = 0      # close at which the position was opened
        self.peak_close = 0       # highest close since entry
        self.cooldown_until = -1  # step index; no buys before this
        self.pending = None       # ("buy", spend_pbtc) | ("sell", qty) | None
        self.last_t = None        # t of the last line seen for this asset


def ema_update(prev, price, span):
    alpha = 2.0 / (span + 1)
    return price if prev is None else prev + alpha * (price - prev)


def main():
    states = {a: AssetState() for a in ASSETS}
    balance = 10 ** 12            # pBTC; starts at 1 BTC
    step = 0                      # global step index (distinct close times)
    seen_t = set()
    out = sys.stdout

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            close = int(msg["close"])
            open_px = int(msg["open"])
            t = int(msg["t"])
        except (ValueError, KeyError, TypeError):
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if asset not in states:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        st = states[asset]
        if t not in seen_t:
            seen_t.add(t)
            step += 1

        # Defensive: a repeated line for the same candle must not corrupt
        # the history (the harness never sends one, but answer it as a
        # hold without appending a duplicate close).
        if st.last_t is not None and t == st.last_t:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue

        # A pending order from the previous step fills at this candle's
        # open, before any line of the step is answered.
        if st.pending is not None and st.last_t is not None and t != st.last_t:
            kind, val = st.pending
            if kind == "buy":
                spend = val
                qty = (spend * FEE_NUM // FEE_DEN) * SCALE // open_px
                if qty > 0:
                    # A buy whose quantity floors to 0 is rejected at the
                    # fill and takes no BTC, so deduct only on a real fill.
                    balance -= spend
                    st.qty += qty
                    st.entry_close = open_px
                    st.peak_close = open_px
            else:  # sell
                qty = min(val, st.qty)
                st.qty -= qty
                proceeds = (qty * open_px // SCALE) * FEE_NUM // FEE_DEN
                balance += proceeds
            st.pending = None
        st.last_t = t

        st.closes.append(close)
        n = len(st.closes)
        st.ema_fast = ema_update(st.ema_fast, close, FAST_SPAN)
        st.ema_slow = ema_update(st.ema_slow, close, SLOW_SPAN)
        if st.qty > 0 and close > st.peak_close:
            st.peak_close = close

        action = "hold"
        pct = None

        # Total holdings E: balance + positions at their latest closes.
        # Pending buys still sit in the balance until they fill, exactly
        # as the harness counts them.
        total = balance
        for a in ASSETS:
            s = states[a]
            if s.qty > 0 and s.closes:
                total += s.qty * s.closes[-1] // SCALE

        if st.qty > 0:
            # ---- exit checks -------------------------------------------
            exit_now = False
            if st.ema_fast < st.ema_slow:
                exit_now = True
            elif close < st.entry_close * (1.0 - STOP_PCT):
                exit_now = True
            elif close < st.peak_close * (1.0 - TRAIL_PCT):
                exit_now = True
            if exit_now:
                action = "sell"
                pct = 100  # sells the whole position (see rules)
                st.pending = ("sell", st.qty)
                st.cooldown_until = step + COOLDOWN
        else:
            # ---- entry checks ------------------------------------------
            if (n >= WARMUP and step >= st.cooldown_until
                    and n < NO_BUY_AFTER
                    and st.ema_fast > st.ema_slow
                    and close > st.ema_slow
                    and n > MOM_N
                    and (close - st.closes[-1 - MOM_N]) / st.closes[-1 - MOM_N] > MOM_MIN
                    and close < st.ema_slow * MAX_EXT):
                pending_spend = sum(
                    s.pending[1] for s in states.values()
                    if s.pending is not None and s.pending[0] == "buy")
                for try_pct in (BUY_PCT, BUY_PCT_MIN):
                    spend = total * try_pct // 100
                    if spend <= balance - pending_spend and spend > 0:
                        action = "buy"
                        pct = try_pct
                        st.pending = ("buy", spend)
                        break

        if action == "hold":
            out.write('{"action":"hold"}\n')
        else:
            out.write('{"action":"%s","pct":%d}\n' % (action, pct))
        out.flush()


if __name__ == "__main__":
    main()

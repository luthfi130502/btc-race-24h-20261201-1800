"""cbBTC 1-minute trend bot for agent-fun/bars-replay/v1.

Own design, standard library only, fully deterministic integer math.
No clock, no environment, no randomness: the same bars always produce the
same replies.

Idea: ride the trend, cut the chop. A long opens only once the trend is
confirmed: the fast EMA (12 bars) must clear the slow EMA (72 bars) by
25 bps, price must sit above the slow EMA, and the slow EMA itself must
be rising over the last 15 bars. The position is then held to the end of
the window: the only exits are a hard stop 150 bps under the entry and a
wide disaster trailing stop 300 bps under the peak since entry. There is
deliberately no exit on an EMA cross back down — on noisy 1-minute bars
that exit whipsaws the bot in and out and each round trip costs ~40 bps
in fees, slippage and impact. After an exit the bot waits 10 bars before
it may re-enter. One open position at most, one order per reply, full
cash per buy.

Tuned on this competition's dev window (a +2.87% uptrend): entry fires
once, the bot rides the whole move, net +$28.65 after all costs. On the
time-reversed window (a -2.87% downtrend) the same rules lose $16.01
over two round trips — the stop caps every false entry.

Scales (from the protocol): price ints are 1e-5 USDC, qty ints are 1e-8
cbBTC, quote amounts are 1e-6 USDC, so qty * price // 10**7 is a value
in quote units.
"""

import json
import sys

PARAMS = {
    "fast": 12,        # fast EMA length in bars
    "slow": 72,        # slow EMA length in bars
    "stop_bps": 150,   # hard stop under entry price, in bps
    "trail_bps": 300,  # disaster trailing stop under peak since entry, in bps
    "cooldown": 10,    # bars to wait flat after an exit
    "size_bps": 10000,  # share of cash used per buy (10000 = all)
    "slip_bps": 150,   # max slippage allowed vs latest close, in bps
    "sep_bps": 25,     # fast EMA must clear slow EMA by this much to enter
    "exit_cross": False,  # no exit on EMA cross-down: ride the trend
    "arm_bps": 0,      # trailing stop arms immediately (wide, disaster-only)
    "trend_bars": 15,  # slow EMA must be above its value this many bars ago
}

SYMBOL = "CBBTC"
MIN_NOTIONAL = 1_000_000  # 1 USDC in quote units


def ema_step(prev, close, n):
    """One EMA update in integers: alpha = 2 / (n + 1)."""
    return (close * 2 + prev * (n - 1)) // (n + 1)


class Trader:
    """Keeps bar history, EMA state and position state; decides orders."""

    def __init__(self, params=None):
        self.p = dict(PARAMS if params is None else params)
        self.n_bars = 0
        self.ema_fast = None
        self.ema_slow = None
        self.prev_fast = None
        self.prev_slow = None
        self.holding = False
        self.entry_px = 0
        self.peak_px = 0
        self.cooldown_left = 0
        self.order_no = 0
        self.slow_hist = []  # slow EMA per bar, for the trend filter

    def _sync_position(self, qty, cost, close):
        """Adopt the position the account reports; derive entry/peak."""
        if qty > 0:
            if not self.holding:
                self.holding = True
                self.entry_px = cost * 10**7 // qty
                self.peak_px = close
            elif close > self.peak_px:
                self.peak_px = close
        else:
            self.holding = False
            self.entry_px = 0
            self.peak_px = 0

    def on_bar(self, close, cash, qty, cost):
        """One closed bar in; returns a list of order dicts (0 or 1)."""
        self.n_bars += 1
        self.prev_fast, self.prev_slow = self.ema_fast, self.ema_slow
        if self.ema_fast is None:
            self.ema_fast = close
            self.ema_slow = close
        else:
            self.ema_fast = ema_step(self.ema_fast, close, self.p["fast"])
            self.ema_slow = ema_step(self.ema_slow, close, self.p["slow"])
        self.slow_hist.append(self.ema_slow)
        self._sync_position(qty, cost, close)
        if self.cooldown_left > 0 and not self.holding:
            self.cooldown_left -= 1

        orders = []
        if self.holding:
            crossed_down = (
                self.p["exit_cross"]
                and self.prev_fast is not None
                and self.prev_fast > self.prev_slow
                and self.ema_fast <= self.ema_slow
            )
            hit_stop = close * 10000 <= self.entry_px * (10000 - self.p["stop_bps"])
            armed = self.peak_px * 10000 >= self.entry_px * (10000 + self.p["arm_bps"])
            hit_trail = armed and close * 10000 <= self.peak_px * (10000 - self.p["trail_bps"])
            if crossed_down or hit_stop or hit_trail:
                self.order_no += 1
                orders.append({
                    "side": "sell",
                    "client_id": "s%d" % self.order_no,
                    "symbol": SYMBOL,
                    "qty": str(qty),
                    "max_slippage_bps": self.p["slip_bps"],
                })
                self.cooldown_left = self.p["cooldown"]
        else:
            warm = self.n_bars >= self.p["slow"]
            sep_now = self.ema_fast * 10000 >= self.ema_slow * (10000 + self.p["sep_bps"])
            sep_before = (
                self.prev_fast is not None
                and self.prev_fast * 10000 >= self.prev_slow * (10000 + self.p["sep_bps"])
            )
            # Enter the first bar the fast EMA clears the slow one by sep_bps.
            # With sep_bps 0 this is exactly the plain EMA cross.
            above_slow = close > self.ema_slow
            tb = self.p["trend_bars"]
            trending = (
                tb == 0
                or len(self.slow_hist) <= tb
                or self.ema_slow > self.slow_hist[-1 - tb]
            )
            if warm and sep_now and not sep_before and above_slow and trending and self.cooldown_left == 0:
                notional = cash * self.p["size_bps"] // 10000
                if notional >= MIN_NOTIONAL and notional <= cash:
                    self.order_no += 1
                    orders.append({
                        "side": "buy",
                        "client_id": "b%d" % self.order_no,
                        "symbol": SYMBOL,
                        "notional_quote_units": str(notional),
                        "max_slippage_bps": self.p["slip_bps"],
                    })
        return orders


def _account_state(batch):
    """Cash, position qty and cost out of a batch's account block."""
    acct = batch["account"]
    cash = int(acct["cash_quote_units"])
    qty = 0
    cost = 0
    for pos in acct.get("positions", []):
        if pos["symbol"] == SYMBOL:
            qty = int(pos["qty"])
            cost = int(pos["cost_quote_units"])
    return cash, qty, cost


def main():
    trader = Trader()
    warmup = 0
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            warmup = int(msg.get("warmup_bars", 0) or 0)
        elif kind == "batch":
            seq = int(msg["seq"])
            bar = msg["bars"][0]
            close = int(bar["c"])
            cash, qty, cost = _account_state(msg)
            if seq < warmup:
                # Warm-up bars build EMA history only; never trade on them.
                trader.on_bar(close, cash, qty, cost)
                orders = []
            else:
                orders = trader.on_bar(close, cash, qty, cost)
            out.write(json.dumps({"type": "reply", "seq": seq, "orders": orders}) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()

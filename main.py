"""Pump.fun 6H paper sprint bot (deterministic, stdlib only).

Idea: most launches die; a few catch broad early demand. Wait for proof
instead of sniping the create: creator skin-in-game, many distinct buyers,
buy volume dominating sells, reserve already meaningful. Buy at the size
cap (1% of real reserve), add once if the curve keeps growing, and leave
fast on creator selling, sell-pressure flips, a hard stop, or a trailing
stop once the trade has paid. Positions are recycled quickly so at least
20 coins get a >=0.01 SOL round trip while capital stays mostly in cash.
"""
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = 1_000_000_000

# entry gates (tuned on the dev window: strict proof, many small round trips)
MIN_REAL = 5 * SOL            # reserve proof before first buy
MAX_REAL = 25 * SOL           # beyond this the easy multiple is gone
MIN_BUYERS = 20               # distinct buyers seen
MIN_CREATOR_BUY = 8 * SOL // 10   # creator skin in the game
MIN_BUY_SELL_RATIO = 2.2
MAX_AGE_SLOTS = 900           # only young curves (~6 min)
MAX_SELL_SHARE = 0.30
# exits: bank small wins fast, cut losers at -7%, recycle the slot
STOP = 0.93
TRAIL_ARM = 1.15
TRAIL_GIVEBACK = 0.97
TAKE_PROFIT = 1.10            # +10% gross already clears both curve fees
TIME_STOP_SLOTS = 900
ADD_GROWTH = 999.0            # adds tested negative on dev: never add


class Coin:
    __slots__ = ("mint", "creator", "created", "buyers", "buy_vol", "sell_vol",
                 "creator_buy", "creator_sold", "trades", "recent",
                 "entry_real", "peak_price", "entered_slot", "adds",
                 "done", "last_price")

    def __init__(self, mint, creator, slot):
        self.mint = mint
        self.creator = creator
        self.created = slot
        self.buyers = set()
        self.buy_vol = 0
        self.sell_vol = 0
        self.creator_buy = 0
        self.creator_sold = False
        self.trades = 0
        self.recent = deque()          # (slot, is_buy, sol)
        self.entry_real = 0
        self.peak_price = 0.0
        self.entered_slot = -1
        self.adds = 0
        self.done = False              # traded and closed: no re-entry
        self.last_price = 0.0


coins = {}


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe(batch):
    slot = batch["slot"]
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            if mint not in coins:
                coins[mint] = Coin(mint, e.get("creator", ""), e["slot"])
            continue
        c = coins.get(mint)
        if c is None:
            c = Coin(mint, e.get("creator", ""), e["slot"])
            coins[mint] = c
        if kind != "TradeEvent":
            continue
        sol = int(e.get("sol_amount") or 0)
        is_buy = bool(e.get("is_buy"))
        user = e.get("user", "")
        c.trades += 1
        if is_buy:
            c.buy_vol += sol
            c.buyers.add(user)
            if user == c.creator:
                c.creator_buy += sol
        else:
            c.sell_vol += sol
            if user == c.creator:
                c.creator_sold = True
        c.recent.append((e["slot"], is_buy, sol))
        while c.recent and c.recent[0][0] < slot - 150:
            c.recent.popleft()


def recent_flow(c, slot, window=100):
    buy = sell = 0
    for s, is_buy, sol in c.recent:
        if s >= slot - window:
            if is_buy:
                buy += sol
            else:
                sell += sol
    return buy, sell


def entry_ok(state, c, slot):
    if c.done or c.creator_sold or c.mint in state.positions:
        return False
    if slot - c.created > MAX_AGE_SLOTS:
        return False
    curve = state.curves.get(c.mint)
    if curve is None or curve.complete:
        return False
    real = curve.real_quote_reserves
    if real < MIN_REAL or real > MAX_REAL:
        return False
    if len(c.buyers) < MIN_BUYERS or c.creator_buy < MIN_CREATOR_BUY:
        return False
    total = c.buy_vol + c.sell_vol
    if total <= 0 or c.sell_vol / total > MAX_SELL_SHARE:
        return False
    if c.buy_vol < MIN_BUY_SELL_RATIO * max(c.sell_vol, 1):
        return False
    buy, sell = recent_flow(c, slot)
    if buy < SOL or buy < 1.2 * max(sell, 1):
        return False
    return True


def on_batch(state, batch):
    observe(batch)
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    pending_mints = {p.order["mint"] for p in state.pending.values()}

    # --- exits first: free the slot before considering entries ---
    for mint, holding in list(state.positions.items()):
        if mint in pending_mints:
            continue
        c = coins.get(mint)
        curve = state.curves.get(mint)
        price = price_of(curve)
        if price <= 0 or holding.token_amount <= 0:
            continue
        if c is not None:
            c.last_price = price
            if price > c.peak_price:
                c.peak_price = price
        avg_cost = holding.cost_lamports / holding.token_amount
        ratio = price / avg_cost if avg_cost > 0 else 1.0
        sell_all = False
        if c is not None and c.creator_sold:
            sell_all = True
        elif ratio <= STOP or ratio >= TAKE_PROFIT:
            sell_all = True
        elif c is not None and c.peak_price >= TRAIL_ARM * avg_cost \
                and price <= TRAIL_GIVEBACK * c.peak_price:
            sell_all = True
        elif c is not None and c.entered_slot >= 0 \
                and slot - c.entered_slot > TIME_STOP_SLOTS and ratio < 1.08:
            sell_all = True
        else:
            # sell-pressure flip while in profit: take it before the crowd
            if c is not None and ratio > 1.04:
                buy, sell = recent_flow(c, slot, 60)
                if sell > buy and sell > SOL:
                    sell_all = True
        if sell_all and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": 3000})
            if c is not None:
                c.done = True
            pending_mints.add(mint)

    # --- pyramid add: one add on proven growth ---
    for mint, holding in list(state.positions.items()):
        if mint in pending_mints or len(orders) >= caps["max_orders_per_batch"]:
            continue
        c = coins.get(mint)
        curve = state.curves.get(mint)
        if c is None or curve is None or c.adds >= 1 or c.creator_sold:
            continue
        if curve.real_quote_reserves >= ADD_GROWTH * max(c.entry_real, 1):
            cap = state.max_buy_lamports(mint)
            amount = min(cap, 35 * SOL // 100)
            if amount >= SOL // 100 and free >= amount + tx:
                orders.append({"side": "buy", "mint": mint,
                               "quote_lamports": amount,
                               "max_slippage_bps": 2500})
                c.adds += 1
                free -= amount + tx
                pending_mints.add(mint)

    # --- entries: strongest recent flow first ---
    slots_open = caps["max_open_positions"] - state.committed_position_count()
    if slots_open > 0:
        cands = []
        for c in coins.values():
            if c.mint in pending_mints:
                continue
            if entry_ok(state, c, slot):
                buy, sell = recent_flow(c, slot)
                cands.append((buy - 2 * sell, c))
        cands.sort(key=lambda t: -t[0])
        for _score, c in cands:
            if slots_open <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            cap = state.max_buy_lamports(c.mint)
            amount = min(cap, 20 * SOL // 100)
            if amount < SOL // 100:      # round-trip guardrail minimum
                continue
            if free < amount + tx:
                break
            orders.append({"side": "buy", "mint": c.mint,
                           "quote_lamports": amount,
                           "max_slippage_bps": 2500})
            curve = state.curves.get(c.mint)
            c.entry_real = curve.real_quote_reserves if curve else 0
            c.entered_slot = slot
            c.peak_price = price_of(curve)
            free -= amount + tx
            slots_open -= 1
            pending_mints.add(c.mint)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)

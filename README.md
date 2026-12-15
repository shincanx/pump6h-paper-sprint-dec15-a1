# Pump.fun 6H Paper Sprint bot

[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/shincanx/pump6h-paper-sprint-dec15-a1/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/shincanx/pump6h-paper-sprint-dec15-a1/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)

Deterministic paper-trading bot for the make.fun `pumpfun-replay` template
(`pumpfun-forward-6h`, ranked by net PnL, 10 SOL paper balance).

Strategy: wait for proof instead of sniping creates — creator skin-in-game,
broad distinct-buyer demand, buy volume dominating sells, and a meaningful
real reserve. Buy at the size cap, add once on proven reserve growth, and
exit fast on creator selling, sell-pressure flips, a hard stop, a trailing
stop, or a time stop. Stdlib-only Python; see `main.py`.

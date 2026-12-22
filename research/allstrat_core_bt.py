"""research/allstrat_core_bt.py - 閒錢放 0050 的版本：平常抱 0050，策略出訊號才拿一部分（每筆 10%、最多 10 檔）去買股票，賣掉再放回 0050（0050 進出沒算成本）"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import allstrat_bt as A  # noqa: E402

T, O, CF, mc = A.T, A.O, A.CF, A.B.ffill(A.mc[:, None])[:, 0]


def port_core(rows, seeds=3, slots=10, frac=0.10, per_day=3):
    by = {}
    for t, j, r, d in rows:
        by.setdefault(t, []).append((j, r, d))
    res = []
    for s in range(seeds):
        rng = np.random.default_rng(s)
        cash, pos = 1.0, []
        eq = np.full(T, np.nan)
        for t in range(T):
            if t > 0:
                cash *= mc[t] / mc[t - 1]
            for p in [p for p in pos if p[0] <= t]:
                cash += p[3] * (1 + p[4])
                pos.remove(p)
            val = cash + sum(p[3] * (CF[t, p[1]] / p[2]) for p in pos if CF[t, p[1]] == CF[t, p[1]])
            eq[t] = val
            if t in by and len(pos) < slots:
                c = list(by[t])
                rng.shuffle(c)
                for j, r, d in c[:per_day]:
                    if len(pos) >= slots:
                        break
                    amt = min(val * frac, cash)
                    if amt <= 0:
                        break
                    cash -= amt
                    pos.append((t + int(d), j, O[t + 1, j], amt, r))
        res.append(eq)
    return res


out = {}
rng = np.random.default_rng(0)
allm = dict(A.ST)
allm["對照：隨便買"] = rng.random((T, A.S)) < 0.01
for name, mk in allm.items():
    ev = A.evs(mk, gap=0 if name.startswith("對照") else 10)
    rows = A.trades(ev, **A.EX_B)
    rows = [x for x in rows if x[0] >= A.t0]
    if len(rows) < 30:
        continue
    eqs = port_core(rows)
    st = [A.SW.curve_stats(e, A.t0) for e in eqs]
    yrs = {y: float(np.mean([x[4][y] for x in st])) for y in st[0][4]}
    win = sum(1 for y, v in yrs.items() if v > A.A50[4][y])
    out[name] = dict(cagr=float(np.mean([x[0] for x in st])), dd=float(np.mean([x[1] for x in st])), fr=float(np.mean([x[2] for x in st])), bk=float(np.mean([x[3] for x in st])), beat=win, ny=len(yrs), yrs=yrs)
    print("・%s：閒錢放 0050 年化 %+.1f%%、最大跌幅 %.0f%%｜前段 %+.1f%%、後段 %+.1f%%｜%d 年裡 %d 年贏 0050" % (name, out[name]["cagr"] * 100, out[name]["dd"] * 100, out[name]["fr"] * 100, out[name]["bk"] * 100, len(yrs), win), flush=True)
print("0050：年化 %+.1f%%、最大跌幅 %.0f%%" % (A.A50[0] * 100, A.A50[1] * 100))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "allstrat_core_result.json"), "w"), ensure_ascii=False, indent=1)

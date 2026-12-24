"""
research/weekly_core_bt.py - 強勢股週名單加「獲利主要來自本業」條件前後比較（2026-12-24 使用者要求）
本業條件：最新一季營業利益 > 0 且占稅前淨利過半。歷史資料沒有稅前淨利，用稅後淨利 ÷0.8 估（稅率約 20%），即 營業利益 ≥ 稅後淨利×0.625
另列幾種寬嚴不同的定義做穩定度比較。方法同 weekly_mom_bt.py（週內任一天符合、下週開盤買、只算前兩週沒列過的、每週取贏 0050 最多的前 5 支）
用法：python research/weekly_core_bt.py hist資料夾 輸出資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weekly_mom_bt as M  # noqa: E402
import momweek as MW  # noqa: E402

W, S7 = M.W, M.S7
T, S, D, OK = S7.T, S7.S, S7.D, S7.OK


big = np.zeros((T, S), bool)
for t in range(60, T):
    v = np.where(OK[t], S7.TV60[t], np.nan)
    idx = np.where(~np.isnan(v))[0]
    big[t, idx[np.argsort(-v[idx])][:300]] = True
core_mask = MW.core_mask
BASE = W.F & (M.rs[120] > 0) & ~big
VAR = {"沒加（原版）": None, "本業過半（最新一季）": (0.625, 1), "本業利益≥稅後淨利（最新一季）": (1.0, 1), "本業≥稅後淨利4成（最新一季）": (0.5, 1),
       "本業過半（近四季合計）": (0.625, 4), "只要本業有賺（最新一季）": (-1e18, 1)}


def run(name, mask, xn):
    L = W.lists(mask, "week")
    a = np.array([len(x[1]) for x in L])
    nn = np.array([len(x[2]) for x in L])
    rows, allrows = [], []
    for t, js, new in L:
        ex = M.rs[120][t]
        for j in sorted(new, key=lambda j: -ex[j])[:5]:
            r = W.trade(t, j, xn)
            if r:
                rows.append(r)
        for j in js:
            if j not in new:
                r = W.trade(t, j, xn)
                if r:
                    allrows.append(r[2])
    r = np.array([x[2] for x in rows])
    yr = [int(D[x[0]][:4]) for x in rows]
    f = np.array([v for v, y in zip(r, yr) if y <= 2020])
    bk = np.array([v for v, y in zip(r, yr) if y > 2020])
    p = S7.port(rows, core=True, seeds=10)
    a50 = W.a50
    beat = sum(p["yrs"][y] >= a50["yrs"][y] - 0.005 for y in p["yrs"])
    ys = {y: float(np.mean([v > 0 for v, yy in zip(r, yr) if yy == y])) for y in sorted(set(yr))}
    print("%s｜%s：%d筆 勝%.0f%%（前%.0f/後%.0f）每筆%+.2f%% 賠均%.0f%% 最慘%.0f%%｜閒錢0050 %+.1f%%（前%+.1f/後%+.1f、跌%.0f）%d/%d年贏｜有3支以上：含重複 %.0f%%（近一年%.0f）、只算新 %.0f%%（近一年%.0f）、0支 %.0f%%、中位 %.0f｜重複勝 %.0f%%｜最差年勝率 %.0f%%" % (
        name, xn, len(r), (r > 0).mean() * 100, (f > 0).mean() * 100, (bk > 0).mean() * 100, r.mean() * 100, r[r <= 0].mean() * 100, r.min() * 100,
        p["cagr"] * 100, p["fr"] * 100, p["bk"] * 100, p["dd"] * 100, beat, len(p["yrs"]), (a >= 3).mean() * 100, (a[-52:] >= 3).mean() * 100,
        (nn >= 3).mean() * 100, (nn[-52:] >= 3).mean() * 100, (a == 0).mean() * 100, np.median(a), np.mean(np.array(allrows) > 0) * 100, min(ys.values()) * 100), flush=True)


for name, v in VAR.items():
    m = BASE if v is None else BASE & core_mask(*v)
    for xn in ("停損15", "停損20"):
        run(name, m, xn)

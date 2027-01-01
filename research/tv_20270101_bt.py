"""
research/tv_20270101_bt.py - 錢線百分百 12/31 兩個說法（hist-data 2014 年起全市場含已下市；均量 500 張以上、非 ETF、扣成本 0.585%）
①明哲「人氣股不等於賺錢股，隔年打敗大盤的比例只有三成」：沒有搜尋排行的歷史，用「全年成交金額最大」代替人氣
②建承「月線連三黑，下個月容易反彈」：0050 與個股都測
除權息、減資用 full_bt 的跳空標記（期間有單日 11% 以上跳空就不算）；0050 沒含配息
用法：python research/tv_20270101_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402

C, O, V, D, T = B.C, B.O, B.V, B.D, B.T
COST = 0.00585
J50 = B.CODES.index("0050")
C50, O50 = B.market()  # 已還原 2025-06 一拆四


def ret(t, j, x):
    """t 收盤知道、t+1 開盤買、x 收盤賣"""
    if x >= T or not O[t + 1, j] > 0 or not C[x, j] > 0 or B.JC[x + 1, j] != B.JC[t + 1, j]:
        return np.nan
    return C[x, j] / O[t + 1, j] - 1 - COST


def ends(n):
    return [t for t in range(T - 1) if D[t][:n] != D[t + 1][:n]] + [T - 1]


def part1():
    Y = ends(4)
    amt = np.nan_to_num(C * V)
    for k in (10, 20, 50):
        A, E, yrs = [], [], []
        for a, b, c in zip([-1] + Y, Y, Y[1:]):
            ok = B.BASE_OK[b]
            s = np.where(ok, amt[a + 1:b + 1].sum(axis=0), -1)
            r = np.array([ret(b, j, c) for j in np.argsort(-s)[:k]])
            m = np.nanmean([ret(b, j, c) for j in np.nonzero(ok)[0]])
            z = C50[c] / O50[b + 1] - 1
            r = r[np.isfinite(r)]
            A += list(r)
            E += [(x - m, x - z) for x in r]
            yrs.append((D[c][:4], r.mean() * 100, m * 100, z * 100))
        A, E = np.array(A), np.array(E)
        print("成交金額前 %d 名，隔年抱一年：%d 檔次、上漲 %.0f%%、平均 %+.1f%%、中位數 %+.1f%%；贏全部股票平均的比例 %.0f%%（平均差 %+.1f%%）；贏 0050 的比例 %.0f%%（平均差 %+.1f%%）" % (
            k, len(A), (A > 0).mean() * 100, A.mean() * 100, np.median(A) * 100, (E[:, 0] > 0).mean() * 100, E[:, 0].mean() * 100, (E[:, 1] > 0).mean() * 100, E[:, 1].mean() * 100))
        print("　各年（前 %d 名／全部／0050）：" % k + "、".join("%s %+.0f／%+.0f／%+.0f" % y for y in yrs), flush=True)


def part2():
    M = ends(7)
    op = [0] + [t + 1 for t in M[:-1]]
    blk = np.array([C[e] < O[s] for s, e in zip(op, M)])
    blk[:, J50] = [C50[e] < O50[s] for s, e in zip(op, M)]
    full = np.array([B.JC[e + 1] == B.JC[s + 1] for s, e in zip(op, M)])
    r50 = [C50[M[i + 1]] / O50[M[i] + 1] - 1 for i in range(len(M) - 1)]
    for n in (2, 3):
        h = [(D[M[i]][:7], r50[i]) for i in range(n, len(M) - 1) if blk[i - n + 1:i + 1, J50].all()]
        print("0050 月線連 %d 黑：%d 次，下個月上漲 %.0f%%、平均 %+.1f%%（任何月 %.0f%%、%+.1f%%）：%s" % (
            n, len(h), np.mean([x[1] > 0 for x in h]) * 100, np.mean([x[1] for x in h]) * 100, np.mean(np.array(r50) > 0) * 100, np.mean(r50) * 100, "、".join("%s %+.1f" % (a, b * 100) for a, b in h)))
    print("最近三個月 0050 月線：" + "、".join("%s %+.1f%%" % (D[M[i]][:7], (C50[M[i]] / O50[op[i]] - 1) * 100) for i in range(len(M) - 3, len(M))))
    for n in (3, 4, 5):
        ev = [(M[i], j) for i in range(n, len(M) - 1) for j in np.nonzero(blk[i - n + 1:i + 1].all(axis=0) & full[i - n + 1:i + 1].all(axis=0) & B.BASE_OK[M[i]])[0]]
        I.stat("個股月線連 %d 黑，月初買 → 現行賣法" % n, ev, lambda t, j: I.exit_sim(t, j, "half"))
        I.stat("個股月線連 %d 黑，月初買 → 抱 20 天" % n, ev, lambda t, j: I.hold_ret(t, j, 20))
        x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
        print("　　抱 20 天比同一天全部股票多賺 %+.1f%%" % (np.nanmean(x) * 100), flush=True)


if __name__ == "__main__":
    B.header()
    part1()
    part2()

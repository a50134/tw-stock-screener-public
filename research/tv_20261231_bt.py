"""
research/tv_20261231_bt.py - 錢線百分百 12/30 蜀芳「今年的飆股明年還能不能抱」
（hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、扣成本 0.585%）
她的說法：第四季才開始漲的飆股，隔年第一季還有機會；上半年漲完已經拉回的，要等突破頸線
定義：年底最後一個交易日，全年漲幅 ≥ 100%（中間沒有單日 11% 以上的除權息／減資跳空）
・第四季才漲＝前三季漲幅 < 30%　・早漲已拉回＝年高點在 9 月底以前、年底離年高點 30% 以上　・其他＝一路漲
隔年第一個交易日開盤買：現行賣法、抱 20 天、抱到 3 月底；對照＝同一天全部股票
用法：python research/tv_20261231_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402

C, O, D, T = B.C, B.O, B.D, B.T
COST = 0.00585


def to_q1(t, j):
    y = str(int(D[t][:4]) + 1)
    ds = [k for k in range(t + 1, min(T, t + 70)) if D[k] <= y + "-03-31"]
    e, x = t + 1, ds[-1]
    if D[x] < y + "-03-2" or not O[e, j] > 0 or not C[x, j] > 0 or B.JC[x + 1, j] != B.JC[e, j]:
        return np.nan
    return C[x, j] / O[e, j] - 1 - COST


def main():
    B.header()
    ends = [t for t in range(200, T - 1) if D[t][:4] != D[t + 1][:4]]
    G = {k: [] for k in ("第四季才漲", "早漲已拉回", "一路漲（其他）", "全部股票（對照）")}
    base = {}
    for t in ends:
        y = D[t][:4]
        s = next(k for k in range(t, -1, -1) if D[k][:4] != y) if D[0][:4] != y else 0
        q3 = max(k for k in range(s, t) if D[k] <= y + "-09-30")
        ok = B.BASE_OK[t] & (C[s] > 0) & (C[q3] > 0)
        base[t] = np.nanmean([to_q1(t, j) for j in np.nonzero(ok)[0]])
        ok2 = ok & (B.JC[t + 1] == B.JC[s + 1])
        yr, r3 = C[t] / C[s] - 1, C[q3] / C[s] - 1
        w = np.nan_to_num(C[s + 1:t + 1], nan=-1)
        pk, hi = w.argmax(axis=0) + s + 1, w.max(axis=0)
        for j in np.nonzero(ok)[0]:
            G["全部股票（對照）"].append((t, j))
            if ok2[j] and yr[j] >= 1:
                k = "第四季才漲" if r3[j] < 0.3 else "早漲已拉回" if pk[j] <= q3 and C[t, j] <= hi[j] * 0.7 else "一路漲（其他）"
                G[k].append((t, j))
    for k, ev in G.items():
        print("【%s】%d 檔次" % (k, len(ev)))
        for n, f in (("現行賣法", lambda t, j: I.exit_sim(t, j, "half")), ("抱 20 天", lambda t, j: I.hold_ret(t, j, 20)), ("抱到 3 月底", to_q1)):
            r = np.array([(int(D[t][:4]), f(t, j)) for t, j in ev], float)
            r = r[np.isfinite(r[:, 1])]
            if len(r) < 5:
                continue
            x = r[:, 1]
            ys = [x[r[:, 0] == y].mean() for y in sorted(set(r[:, 0]))]
            print("　%s：%d 筆、勝率 %.0f%%、平均 %+.1f%%、中位數 %+.1f%%、最差 %.0f%%、%d/%d 年賺" % (n, len(x), (x > 0).mean() * 100, x.mean() * 100, np.median(x) * 100, x.min() * 100, sum(v > 0 for v in ys), len(ys)))
        ex = np.array([to_q1(t, j) - base[t] for t, j in ev], float)
        print("　抱到 3 月底比全部股票多賺 %+.1f%%" % (np.nanmean(ex) * 100), flush=True)


if __name__ == "__main__":
    main()

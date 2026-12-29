"""
research/tv_20261229_bt.py - 錢線百分百 12/28 兩個說法（正華；hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買、扣成本）
①「當年跌最兇的股票，年底被賣來節稅，隔年 1 月大漲」：每個月最後一個交易日買近 240 天跌最深的 10%，比 12 月底買跟其他月底買
②「題材股漲一倍後第一次拉回 10 日線、量縮、沒有跌停，會再攻」
用法：python research/tv_20261229_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

C, LO, V, T, S, D = B.C, B.LO, B.V, B.T, B.S, B.D


def show(name, ev):
    I.stat(name + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat(name + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))
    x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
    x = x[np.isfinite(x)]
    if len(x) >= 30:
        print("　　抱 20 天比同一天全部股票多賺 %+.1f%%" % (x.mean() * 100), flush=True)


def part1():
    ends = [t for t in range(240, T - 1) if D[t][:7] != D[t + 1][:7]]
    amt = B.ma(np.nan_to_num(C * V), 20)
    for lab, big in (("全部股票", 0), ("成交金額前 150 大", 150)):
        dec, oth, yrs = [], [], []
        for t in ends:
            r = C[t] / C[t - 240] - 1
            ok = B.BASE_OK[t] & np.isfinite(r)
            if big:
                a = np.where(ok, amt[t], -1)
                ok &= a >= np.sort(a)[-big]
            if ok.sum() < 50:
                continue
            pick = [(t, j) for j in np.nonzero(ok & (r <= np.nanquantile(r[ok], 0.1)))[0]]
            if D[t][5:7] == "12":
                dec += pick
                x = np.array([B.R20[t, j] for _, j in pick], float)
                yrs.append("%s %+.1f%%（全部 %+.1f%%）" % (D[t][:4], np.nanmean(x) * 100, B.BASE20[t] * 100))
            else:
                oth += pick
        show("%s：12 月底買一年跌最深 10%%" % lab, dec)
        show("%s：其他月底買一年跌最深 10%%" % lab, oth)
        print("　　各年底：" + "、".join(yrs), flush=True)


def part2():
    m10, m5v = B.ma(C, 10), B.ma(V, 5)
    lo40 = -B.rmax(-C, 40)
    dbl = B.rmax(C, 5) >= lo40 * 2
    touch = (LO <= m10) & (B.lag(C, 1) > B.lag(m10, 1))
    above = (C > m10).astype(float)
    cs = np.vstack([np.zeros((1, S)), np.cumsum(above, axis=0)])
    a10 = np.zeros((T, S))
    a10[10:] = cs[10:T] - cs[:T - 10]
    first = dbl & touch & (a10 >= 10)
    nolim = C > B.lag(C, 1) * 0.905
    shrink = V < m5v
    for name, m in (("近 40 天漲一倍（對照，不管拉回）", dbl),
                    ("漲一倍後第一次碰 10 日線", first),
                    ("＋量縮、沒跌停", first & shrink & nolim),
                    ("＋量縮、沒跌停、收盤守住 10 日線", first & shrink & nolim & (C >= m10)),
                    ("＋沒有量縮", first & ~shrink),
                    ("＋當天跌停", first & ~nolim)):
        show(name, I.onsets(KL.thin(m & B.BASE_OK, 10)))


if __name__ == "__main__":
    B.header()
    part1()
    part2()

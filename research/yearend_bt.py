"""
research/yearend_bt.py - 年底作帳季怎麼提高勝率（2026-12-02 使用者：「最近要作帳了，提高勝率」）
資料：hist-data 2014～2026 全市場含已下市；只算均量 500 張以上、非 ETF；隔天開盤買，扣成本 0.585%
問題：①12 月買比其他月份好嗎 ②哪些條件在 12 月初買、抱到年底最容易賺 ③年底前賣還是抱到 1 月
用法：python research/yearend_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V, FI, IT, D = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.FI, B.IT, B.D
COST = 0.00585
MON = np.array([int(d[5:7]) for d in D])
DAY = np.array([int(d[8:10]) for d in D])
YR = B.YR
MA20, MA60 = B.ma(C, 20), B.ma(C, 60)
nn = B.nn
# 每年最後一個交易日的位置
YE = {}
for t, d in enumerate(D):
    YE[int(d[:4])] = t


def rsum(x, n):
    cs = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(nn(x), axis=0)])
    out = np.full(x.shape, np.nan)
    out[n - 1:] = cs[n:] - cs[:-n]
    return out


IT5, IT20, V5, V20 = rsum(IT, 5), rsum(IT, 20), rsum(V, 5), rsum(V, 20)
R5 = IT5 / np.maximum(V5, 1)
R20c = IT20 / np.maximum(V20, 1)
streak = np.zeros((T, S))
for t in range(1, T):
    streak[t] = np.where(nn(IT[t]) > 0, streak[t - 1] + 1, 0)
HI60 = B.rmax(C, 60)
RET20 = C / B.lag(C, 20) - 1
MG5 = np.vstack([np.full((5, S), np.nan), (B.MG[5:] / B.MG[:-5] - 1)]) if B.MG is not None else None


def ret_to(t, j, ex):
    """t 訊號 → t+1 開盤買、ex（交易日位置）收盤賣；中間有除權息跳空就不算"""
    e = t + 1
    if e >= T or ex >= T or ex <= e or not (O[e, j] > 0) or not (C[ex, j] > 0):
        return np.nan
    if B.JC[ex + 1, j] - B.JC[e, j] > 0:
        return np.nan
    return C[ex, j] / O[e, j] - 1 - COST


def collect(sig, dates, exitf, dedupe=15):
    rows, last = [], np.full(S, -10 ** 9)
    for t in dates:
        for j in np.nonzero(sig[t] & B.BASE_OK[t])[0]:
            if t - last[j] < dedupe:
                continue
            last[j] = t
            r = ret_to(t, j, exitf(t))
            if not np.isnan(r):
                rows.append((t, j, r))
    return rows


def show(name, rows, base_rows=None):
    if not rows:
        print("・%s：0 筆" % name)
        return
    r = np.array([x[2] for x in rows])
    by = {}
    for t, j, x in rows:
        by.setdefault(YR[t], []).append(x)
    good = sum(1 for v in by.values() if np.mean(v) > 0)
    extra = ""
    if base_rows:
        bb = {}
        for t, j, x in base_rows:
            bb.setdefault(YR[t], []).append(x)
        beat = sum(1 for y, v in by.items() if y in bb and np.mean(v) > np.mean(bb[y]))
        extra = "；比同期全部股票好的年份 %d/%d" % (beat, len(by))
    print("・%s：%d 筆（%d 檔）：勝率 %d%%、平均 %+.1f%%、中位數 %+.1f%%、最差 %.0f%%；%d 年裡 %d 年平均賺錢%s" % (
        name, len(r), len({x[1] for x in rows}), round((r > 0).mean() * 100), r.mean() * 100, np.median(r) * 100, r.min() * 100, len(by), good, extra), flush=True)


def main():
    B.header()
    allsig = np.ones((T, S), bool)
    # 窗口：12 月 1～12 日的交易日（不含 2026，還沒走完）
    early = [t for t in range(T) if MON[t] == 12 and DAY[t] <= 12 and YR[t] <= 2025]
    late_nov = [t for t in range(T) if MON[t] == 11 and DAY[t] >= 20 and YR[t] <= 2025]
    exit_ye = lambda t: YE[YR[t]]  # noqa: E731
    exit_j10 = lambda t: min(T - 1, YE[YR[t]] + 7)  # 隔年 1 月 10 日左右（年底後再 7 個交易日）  # noqa: E731
    exit_20 = lambda t: t + 20  # noqa: E731
    print("=== ① 隨便買：哪個月份進場比較好（全部股票，抱 20 天）===")
    for m in range(1, 13):
        dates = [t for t in range(T) if MON[t] == m and DAY[t] <= 10 and YR[t] <= 2025 and t % 3 == 0]
        rr = collect(allsig, dates, exit_20, dedupe=10 ** 6 if False else 3)
        if rr:
            r = np.array([x[2] for x in rr])
            print("　%2d 月上旬進場：%d 筆、勝率 %d%%、平均 %+.1f%%" % (m, len(r), round((r > 0).mean() * 100), r.mean() * 100))
    print()
    base_e = collect(allsig, early[::2], exit_ye)
    print("=== ② 12 月 1～12 日進場 → 抱到年底最後一個交易日 ===")
    show("全部股票（對照）", base_e)
    sigs = {
        "投信 5 天買超佔成交量 3% 以上": R5 >= 0.03,
        "投信 5 天買超佔成交量 5% 以上": R5 >= 0.05,
        "投信連買 3 天以上、站上月線": (streak >= 3) & (C > MA20),
        "投信連買 5 天以上、站上月線": (streak >= 5) & (C > MA20),
        "投信 20 天買超佔成交量 5% 以上、站上月線": (R20c >= 0.05) & (C > MA20),
        "強勢股（離 60 天高點 5% 內、月線>季線）": (C >= HI60 * 0.95) & (MA20 > MA60),
        "漲幅前 10%（20 天）": RET20 >= np.array([np.nanpercentile(RET20[t][B.BASE_OK[t]], 90) if B.BASE_OK[t].any() else np.nan for t in range(T)])[:, None],
        "投信買超＋強勢股": (R5 >= 0.03) & (C >= HI60 * 0.95) & (MA20 > MA60),
        "投信買超＋站上月線": (R5 >= 0.03) & (C > MA20),
        "融資 5 天減 5% 以上＋投信買超": (R5 >= 0.02) & (MG5 <= -0.05),
    }
    res = {}
    for nm, sg in sigs.items():
        rr = collect(sg, early, exit_ye)
        res[nm] = rr
        show(nm, rr, base_e)
    print()
    print("=== ③ 同一批條件，不在 12 月（其他月份上旬進場、抱 12 個交易日）＝是不是只有 12 月有效 ===")
    other = [t for t in range(T) if MON[t] in (2, 3, 5, 6, 8, 9, 10) and DAY[t] <= 12 and YR[t] <= 2025]
    ex12 = lambda t: t + 12  # noqa: E731
    show("全部股票（對照）", collect(allsig, other[::2], ex12))
    for nm in ("投信 5 天買超佔成交量 3% 以上", "投信連買 3 天以上、站上月線", "強勢股（離 60 天高點 5% 內、月線>季線）", "投信買超＋強勢股"):
        show(nm, collect(sigs[nm], other, ex12))
    print()
    print("=== ④ 賣在年底前，還是抱到隔年 1 月 10 日 ===")
    for nm in ("投信 5 天買超佔成交量 3% 以上", "投信買超＋強勢股", "強勢股（離 60 天高點 5% 內、月線>季線）"):
        show(nm + " → 年底賣", collect(sigs[nm], early, exit_ye))
        show(nm + " → 隔年 1 月 10 日賣", collect(sigs[nm], early, exit_j10))
    print()
    print("=== ⑤ 11 月 20 日以後進場（提早卡位）→ 年底賣 ===")
    show("全部股票（對照）", collect(allsig, late_nov[::2], exit_ye))
    for nm in ("投信 5 天買超佔成交量 3% 以上", "投信買超＋強勢股"):
        show(nm, collect(sigs[nm], late_nov, exit_ye))
    print()
    print("=== ⑥ 大盤 0050 在月線上／下，12 月初進場（投信買超＋強勢股、投信 5 天買超）→ 年底賣 ===")
    MM = B.ma(B.MC[:, None], 20)[:, 0]
    for nm in ("投信 5 天買超佔成交量 3% 以上", "投信買超＋強勢股"):
        for fn, f in (("0050 月線上", B.MC > MM), ("0050 月線下", B.MC <= MM)):
            show("%s｜%s" % (nm, fn), [x for x in res[nm] if f[x[0]]])


if __name__ == "__main__":
    main()

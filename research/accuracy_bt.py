"""
research/accuracy_bt.py - 怎麼提高準確度：全面搜尋勝率高又穩的條件組合（2026-12-03 使用者：「提高準確度」）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、抱 20 天、扣成本 0.585%
做法：17 個條件，試所有 1～3 個一組的組合（約 800 組），要求：
  ① 2014～2020 與 2021～2026 兩段各至少 150 次、勝率都 ≥55%、平均都 >0
  ② 訊號分散：至少出現在 60 個不同月份；每月平均勝率（一個月算一票，避免被少數暴跌日撐起來）≥55%
  ③ 13 年裡至少 9 年平均賺錢
組合越多越可能碰巧好看，所以只列出同時過這三關的
用法：python research/accuracy_bt.py hist資料夾
"""
import itertools
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402  (借用營收、EPS、融資、外資等條件)
import full_bt as B  # noqa: E402
import improve_bt as I  # noqa: E402

T, S, C, V, YR, D = B.T, B.S, B.C, B.V, B.YR, B.D
nn = B.nn
COST = 0.00585
MA5, MA20, MA60 = K.MA5, K.MA20, K.MA60
MA120 = B.ma(C, 120)
MON = np.array([d[:7] for d in D])
MONI = {m: i for i, m in enumerate(sorted(set(MON)))}
MONX = np.array([MONI[m] for m in MON])


def rsi(c, n=14):
    d = np.diff(c, axis=0, prepend=np.nan)
    up, dn = np.where(d > 0, d, 0), np.where(d < 0, -d, 0)
    a, b = B.ma(up, n), B.ma(dn, n)
    return 100 - 100 / (1 + a / np.maximum(b, 1e-9))


RSI = rsi(C)
vr = K.vr
mkt = np.repeat(B.MC[:, None], S, axis=1)
M60 = np.repeat(B.ma(B.MC[:, None], 60), S, axis=1)
M20 = np.repeat(B.ma(B.MC[:, None], 20), S, axis=1)
FEAT = {
    "離半年線40%以上": C <= MA120 / 1.4,
    "離半年線25%以上": C <= MA120 / 1.25,
    "RSI<30": RSI < 30,
    "站上月線": C > MA20,
    "月線上揚": K.rise20b,
    "季線上揚": K.rise60,
    "離60天高點5%內": K.f_near,
    "離一年高點≥20%": K.f_low,
    "外資連買3天": K.f_fi,
    "投信買超": K.f_it,
    "融資5天減3%": K.f_mg,
    "營收創新高＋年增20%": K.f_rev,
    "EPS年增20%": K.f_eps,
    "量增1.5倍": K.f_vol,
    "相對強度前20%": K.f_rs,
    "大盤在月線下": mkt < M20,
    "大盤在月線上": mkt >= M20,
}
R = B.R20 - COST
VALID = B.BASE_OK & ~np.isnan(R)


def test(names):
    m = VALID.copy()
    for n in names:
        m &= FEAT[n]
    if m.sum() < 400:
        return None
    r = R[m]
    yr = np.broadcast_to(YR[:, None], m.shape)[m]
    a, b = yr <= 2020, yr >= 2021
    if a.sum() < 150 or b.sum() < 150:
        return None
    wa, wb = (r[a] > 0).mean(), (r[b] > 0).mean()
    if wa < 0.55 or wb < 0.55 or r[a].mean() <= 0 or r[b].mean() <= 0:
        return None
    mi = np.broadcast_to(MONX[:, None], m.shape)[m]
    cnt = np.bincount(mi, minlength=len(MONI))
    if (cnt > 0).sum() < 60:
        return None
    ok = cnt >= 3
    mw = np.mean([(r[mi == k] > 0).mean() for k in np.nonzero(ok)[0]])
    ys = [r[yr == y].mean() for y in sorted(set(yr)) if (yr == y).sum() >= 10]
    good = sum(1 for v in ys if v > 0)
    if mw < 0.55 or good < 9:
        return None
    return dict(n=int(m.sum()), win=(r > 0).mean(), avg=r.mean(), wa=wa, wb=wb, mw=mw, months=int((cnt > 0).sum()), good=good, years=len(ys),
                ex=float(np.nanmean(r - np.broadcast_to(B.BASE20[:, None], m.shape)[m] + COST)))


def main():
    B.header()
    names = list(FEAT)
    res = []
    tried = 0
    for k in (1, 2, 3):
        for cb in itertools.combinations(names, k):
            if "大盤在月線下" in cb and "大盤在月線上" in cb:
                continue
            tried += 1
            x = test(cb)
            if x:
                res.append((cb, x))
    print("共試了 %d 組，同時通過三關的有 %d 組\n" % (tried, len(res)))
    res.sort(key=lambda t: -min(t[1]["wa"], t[1]["wb"]))
    for cb, x in res[:30]:
        print("・%s：%d 次、勝率 %d%%、平均 %+.1f%%、多賺 %+.1f%%｜前段 %d%%、後段 %d%%、每月平均勝率 %d%%｜%d 個月有訊號、%d/%d 年賺" % (
            "＋".join(cb), x["n"], x["win"] * 100, x["avg"] * 100, x["ex"] * 100, x["wa"] * 100, x["wb"] * 100, x["mw"] * 100, x["months"], x["good"], x["years"]))


if __name__ == "__main__":
    main()

"""
research/f_fail_bt.py - F 訊號賠錢的共同點（2026-12-18 使用者：名單不準，需要補強）
F＝營收創新高＋年增 20%＋EPS 年增 20%＋站上月線；hist-data 2014～2026、2,598 檔含已下市；現行賣法（停損 12%、漲 10% 先賣一半、回落 10%、40 天）、隔天開盤買、扣成本
做法：每筆 F 事件算進場前的特徵（前 20 日漲幅、月線乖離、5 日漲跌、量比、離 60 日高、融資 5 日變化、同日訊號檔數、大盤狀態、價位），分成 5 等分看勝率／平均／前後段（2014～2020 vs 2021～2026）
再看 2026-09 以後的近期事件：哪些特徵讓它們賠
用法：python research/f_fail_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as BC  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as K  # noqa: E402
import ret_bt as R  # noqa: E402

T, S, C = B.T, B.S, B.C
sig = BC.f_rev & BC.f_eps & (C > R.MA20)
ev = I.onsets(K.thin(sig & B.BASE_OK))
by = {}
for t, j in ev:
    by[t] = by.get(t, 0) + 1
MA20, MA60 = B.ma(C, 20), B.ma(C, 60)
VR = B.V / np.maximum(B.ma(B.V, 20), 1)
hi60 = B.rmax(B.HI, 60)
mc = B.MC
mc20, mc60 = B.ma(mc[:, None], 20)[:, 0], B.ma(mc[:, None], 60)[:, 0]
rows = []
for t, j in ev:
    if t < 60:
        continue
    r, d = R.sim(t, j)
    if np.isnan(r):
        continue
    mg5 = (B.MG[t, j] / B.MG[t - 5, j] - 1) if B.MG[t, j] == B.MG[t, j] and B.MG[t - 5, j] == B.MG[t - 5, j] and B.MG[t - 5, j] > 0 else np.nan
    rows.append(dict(t=t, j=j, r=r, yr=int(B.D[t][:4]), run20=C[t, j] / C[t - 20, j] - 1, dev=C[t, j] / MA20[t, j] - 1, d5=C[t, j] / C[t - 5, j] - 1,
                     d1=C[t, j] / C[t - 1, j] - 1, vr=VR[t, j], h60=C[t, j] / hi60[t, j] - 1, mg5=mg5, nsame=by[t], px=C[t, j],
                     m_ma60=mc[t] / mc60[t] - 1, m_ma20=mc[t] / mc20[t] - 1, m5=mc[t] / mc[t - 5] - 1))
r = np.array([x["r"] for x in rows])
print("F 事件 %d 筆、勝率 %d%%、平均 %+.2f%%" % (len(r), round((r > 0).mean() * 100), r.mean() * 100))
FE = [("run20", "前 20 日漲幅"), ("dev", "月線乖離"), ("d5", "5 日漲跌"), ("d1", "當天漲跌"), ("vr", "量比（今天÷20 日均量）"), ("h60", "離 60 日高（0＝創高）"),
      ("mg5", "融資 5 日變化"), ("nsame", "同日 F 檔數"), ("px", "股價"), ("m_ma60", "0050 對季線乖離"), ("m_ma20", "0050 對月線乖離"), ("m5", "0050 5 日漲跌")]
for k, nm in FE:
    v = np.array([x[k] for x in rows], float)
    ok = ~np.isnan(v)
    qs = np.nanquantile(v[ok], [0, .2, .4, .6, .8, 1])
    print("\n【%s】" % nm)
    for a in range(5):
        lo, hi = qs[a], qs[a + 1]
        m = ok & (v >= lo) & ((v <= hi) if a == 4 else (v < hi))
        if m.sum() < 50:
            continue
        yr = np.array([x["yr"] for x in rows])
        e, l = m & (yr <= 2020), m & (yr >= 2021)
        print("　%10.3f～%-10.3f：%5d 筆 勝率 %2d%% 平均 %+5.2f%%｜前段 %+5.2f%%／後段 %+5.2f%%" % (
            lo, hi, m.sum(), round((r[m] > 0).mean() * 100), r[m].mean() * 100, r[e].mean() * 100 if e.any() else 0, r[l].mean() * 100 if l.any() else 0))
print("\n=== 2026-09 以後的近期事件（已結算）===")
rec = [x for x in rows if B.D[x["t"]] >= "2026-09-01"]
rr = np.array([x["r"] for x in rec])
print("%d 筆、勝率 %d%%、平均 %+.2f%%" % (len(rec), round((rr > 0).mean() * 100), rr.mean() * 100))
for k, nm in FE:
    v = np.array([x[k] for x in rec], float)
    ok = ~np.isnan(v)
    if ok.sum() < 20:
        continue
    cor = np.corrcoef(v[ok], rr[ok])[0, 1]
    print("　%s：與報酬的相關 %+.2f（近期）" % (nm, cor))

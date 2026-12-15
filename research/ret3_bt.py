"""research/ret3_bt.py - 「同日訊號多＋賣法稍放寬」組合測試（2026-12-15 使用者要求測試）。用法：python research/ret3_bt.py hist資料夾"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402
import ret_bt as R  # noqa: E402
import idea_bt as I  # noqa: E402
import full_bt as B  # noqa: E402
import kline_bt as K  # noqa: E402
import boll_combo_bt as BC  # noqa: E402

sig = BC.f_rev & BC.f_eps & (R.C > R.MA20)
ev = I.onsets(K.thin(sig & B.BASE_OK))
by = {}
for t, j in ev:
    by.setdefault(t, []).append(j)
dom = lambda t: int(B.D[t][8:10])  # noqa: E731
EXITS = (("現行（停損12、先賣一半10、回落10、40天）", {}),
         ("放寬A（回落15、90天）", dict(trail=0.15, maxd=90)),
         ("放寬B（回落20、先賣一半20、90天）", dict(trail=0.20, half=0.20, maxd=90)),
         ("放寬C（停損15、回落20、不先賣、120天）", dict(stop=0.15, trail=0.20, half=None, maxd=120)))
for th, dm in ((1, False), (8, False), (8, True), (12, False), (12, True)):
    sel = [(t, j) for t, js in by.items() if len(js) >= th and (not dm or 8 <= dom(t) <= 23) for j in js]
    days = len({t for t, _ in sel})
    print("\n=== 同日訊號 ≥%d 檔%s：%d 筆、%d 個日子 ===" % (th, "＋訊號日在月內 8～23 日" if dm else "", len(sel), days))
    for nm, kw in EXITS:
        R.rep(nm, sel, **kw)
# 每年穩定度（同日≥8＋放寬A）
sel = [(t, j) for t, js in by.items() if len(js) >= 8 for j in js]
yy = {}
for t, j in sel:
    r, d = R.sim(t, j, trail=0.15, maxd=90)
    if not np.isnan(r):
        yy.setdefault(B.D[t][:4], []).append(r)
print("\n同日≥8＋放寬A 各年（筆數、勝率%、平均%）：", {y: (len(v), round(float(np.mean(np.array(v) > 0)) * 100), round(float(np.mean(v)) * 100, 1)) for y, v in sorted(yy.items())})

"""
research/daytrade_daily_bt.py - 當沖可行嗎？用日線（開盤買、收盤賣）測 12 年（2026-12-03 使用者問）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；成本 0.25%（同 daytrade_bt.py）
限制：只有開高低收，不知道盤中先後，所以只測「開盤價進、收盤價出」；實際上看到開盤價才下單，進場價會比開盤價差
用法：python research/daytrade_daily_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V
COST = 0.0025
prev = B.lag(C, 1)
ok = B.BASE_OK & ~B.JUMP & (O > 0) & (C > 0) & (prev > 0)
oc = np.where(ok, C / O - 1, np.nan)          # 開盤買、收盤賣
gap = np.where(ok, O / prev - 1, np.nan)
rng = np.where(ok, (HI - LO) / prev, np.nan)
v20 = B.lag(B.ma(V, 20), 1)
vr = np.where(ok, V / np.maximum(v20, 1), np.nan)
r1 = np.where(ok, prev / B.lag(C, 2) - 1, np.nan)
def st(nm, mask, short=False):
    x = oc[mask & ~np.isnan(oc)]
    if short: x = -x
    g = x - COST
    yrs = B.YR[np.nonzero((mask & ~np.isnan(oc)).any(axis=1))[0]]
    by = {}
    for t in range(T):
        m = mask[t] & ~np.isnan(oc[t])
        if m.any():
            v = oc[t][m]; v = -v if short else v
            by.setdefault(B.YR[t], []).append((v - COST).mean())
    good = sum(1 for v in by.values() if np.mean(v) > 0)
    print("%s：%d 次、勝率 %d%%、扣成本後平均 %+.2f%%、中位數 %+.2f%%；%d 年裡 %d 年平均賺錢（不含成本平均 %+.2f%%）" % (nm, len(g), round((g > 0).mean() * 100), g.mean() * 100, np.median(g) * 100, len(by), good, (g.mean() + COST) * 100))
B.header()
allm = ok
st("全部股票 開盤買收盤賣", allm)
st("全部股票 開盤放空收盤回補", allm, True)
for lo, hi, nm in ((-1, -0.05, "開盤跳空跌 5% 以上"), (-0.05, -0.03, "跳空跌 3～5%"), (0.03, 0.05, "跳空漲 3～5%"), (0.05, 1, "跳空漲 5% 以上")):
    m = ok & (gap > lo) & (gap <= hi)
    st(nm + " → 做多", m); st(nm + " → 放空", m, True)
m = ok & (r1 >= 0.09)
st("前一天大漲 9% 以上（近漲停）→ 開盤做多", m); st("前一天大漲 9% 以上 → 開盤放空", m, True)
m = ok & (r1 <= -0.07)
st("前一天大跌 7% 以上 → 開盤做多", m)
m = ok & (vr >= 3) & (r1 > 0.03)
st("前一天爆量（3 倍以上）大漲 3% 以上 → 開盤做多", m); st("同上 → 放空", m, True)
print("平均每天可操作的波動（最高−最低）/昨收：%.1f%%（成本 0.25%% 佔它的 %.0f%%）" % (np.nanmean(rng[ok]) * 100, COST / np.nanmean(rng[ok]) * 100))

"""research/lowvol_bt.py - 低波動因子回測（2026-12-05 每週策略搜尋）。用法：python research/lowvol_bt.py hist資料夾"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B
import boll_combo_bt as X
C, T, S = B.C, B.T, B.S
r = np.full((T, S), np.nan)
r[1:] = C[1:] / C[:-1] - 1
def rstd(x, n):
    m = B.ma(x, n); m2 = B.ma(x * x, n)
    return np.sqrt(np.maximum(m2 - m * m, 0))
vol = rstd(np.nan_to_num(r), 60)
low = np.zeros((T, S), bool)
for t in range(60, T):
    m = B.BASE_OK[t] & (vol[t] > 0)
    if m.sum() > 50:
        low[t] = m & (vol[t] <= np.percentile(vol[t][m], 20))
trend = (C > X.MA60) & X.rise60 & X.rise20b
B.header()
B.stat_stock("低波動（60天波動最低20%）", low)
B.stat_stock("低波動＋季線上揚多頭", low & trend)
B.stat_stock("低波動＋營收創高＋年增20%", low & X.f_rev)
B.stat_stock("低波動＋多頭＋營收創高", low & trend & X.f_rev)
B.stat_stock("低波動＋多頭＋投信買超", low & trend & X.f_it)
B.stat_stock("低波動＋大盤月線上＋多頭", low & trend & X.f_mkt)
B.stat_stock("（對照）營收創高＋年增20%", X.f_rev)

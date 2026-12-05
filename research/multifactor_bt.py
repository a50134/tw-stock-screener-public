"""
research/multifactor_bt.py - 多因子計分回測（2026-12-05 使用者要「網路上別人的策略有什麼可以改進」）
來源想法：FinLab「營收＋動能＋ROE＋低波動」四因子合成（https://finlab.finance/blog/multi-factor-stock-selection-beat-0050）
做法：每天給每檔股票的 5 個條件各算 1 分（營收創新高＋年增 20%、EPS 年增 20%、60 天漲幅前 20%、60 天波動最低 40%、站上月線並季線上揚），
      分數 ≥ k 的第一天算一次訊號，隔天開盤買；賣法＝漲 10% 先賣一半；期間 2014～2020 找、2021～2026 驗證
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上；扣成本 0.585%
用法：python research/multifactor_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import entry_bt as E  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as ID  # noqa: E402

T, S, C = B.T, B.S, B.C
r = np.full((T, S), np.nan)
r[1:] = C[1:] / C[:-1] - 1
m1, m2 = B.ma(np.nan_to_num(r), 60), B.ma(np.nan_to_num(r) ** 2, 60)
vol = np.sqrt(np.maximum(m2 - m1 * m1, 0))
low = np.zeros((T, S), bool)
for t in range(60, T):
    m = B.BASE_OK[t] & (vol[t] > 0)
    if m.sum() > 50:
        low[t] = m & (vol[t] <= np.percentile(vol[t][m], 40))
trend = (C > K.MA20) & K.rise60 & K.rise20b
FAC = {"營收": K.f_rev, "EPS": K.f_eps, "動能": K.f_rs, "低波動": low, "趨勢": trend}
score = sum(v.astype(int) for v in FAC.values())


def main():
    B.header()
    for k in (2, 3, 4, 5):
        ev = [(t, j) for t, j in ID.onsets(score >= k) if t + 8 < T]
        print("=== 5 項條件至少符合 %d 項（新出現）：%d 筆 ===" % (k, len(ev)))
        ID.stat("抱 20 天", ev, lambda t, j: ID.hold_ret(t, j, 20))
        ID.stat("賣一半賣法", ev, lambda t, j: E.run(t + 1, j, B.O[t + 1, j]))
    print("=== 對照：只用營收＋EPS＋站上月線（現在的做法）===")
    ev = [(t, j) for t, j in ID.onsets(K.f_rev & K.f_eps & (C > K.MA20)) if t + 8 < T]
    ID.stat("賣一半賣法", ev, lambda t, j: E.run(t + 1, j, B.O[t + 1, j]))
    print("=== 營收＋EPS＋再加一項 ===")
    for nm in ("動能", "低波動", "趨勢"):
        ev = [(t, j) for t, j in ID.onsets(K.f_rev & K.f_eps & FAC[nm]) if t + 8 < T]
        ID.stat("營收＋EPS＋%s 賣一半賣法" % nm, ev, lambda t, j: E.run(t + 1, j, B.O[t + 1, j]))


if __name__ == "__main__":
    main()

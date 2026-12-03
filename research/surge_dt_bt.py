"""
research/surge_dt_bt.py - 飆股要當沖才划算嗎？（2026-12-03 使用者問）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF
「飆股」：收盤時 5 天漲幅 ≥25%（另分：當天漲停附近 ≥9%、連續兩天都漲 ≥7%）。隔天怎麼做比較好：
  當沖做多（開盤買、收盤賣，成本 0.25%）、當沖放空（開盤賣、收盤買回，0.25%）、
  波段（隔天開盤買、抱 5／20 天，成本 0.585%）；另外看隔天的波動大小（最高−最低）、開盤跳空
限制：只有日線，當沖用「開盤價進、收盤價出」（實際成交會更差）；漲停鎖死買不到的情況沒有扣掉
用法：python research/surge_dt_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V
YR = B.YR
DT, SW = 0.0025, 0.00585
prev = B.lag(C, 1)
g5 = C / B.lag(C, 5) - 1
g1 = C / prev - 1
ok1 = B.BASE_OK & ~B.JUMP
nxt = lambda x: np.vstack([x[1:], np.full((1, x.shape[1]), np.nan)])  # noqa: E731
O1, C1, H1, L1 = nxt(O), nxt(C), nxt(HI), nxt(LO)
oc = np.where((O1 > 0) & (C1 > 0), C1 / O1 - 1, np.nan)
gap = np.where((O1 > 0) & (C > 0), O1 / C - 1, np.nan)
rng = np.where((H1 > 0) & (L1 > 0) & (C > 0), (H1 - L1) / C, np.nan)
oh = np.where(O1 > 0, H1 / O1 - 1, np.nan)
ol = np.where(O1 > 0, L1 / O1 - 1, np.nan)
sw5, sw20 = B.R5, B.R20


def line(nm, m, with_swing=True):
    m = m & ok1 & ~np.isnan(oc)
    n = int(m.sum())
    if n < 50:
        print("・%s：%d 次（太少）" % (nm, n))
        return
    x = oc[m]
    byy = {}
    for t in range(T):
        mm = m[t]
        if mm.any():
            byy.setdefault(YR[t], []).append(oc[t][mm].mean())
    yl = sum(1 for v in byy.values() if np.mean(v) - DT > 0)
    ys = sum(1 for v in byy.values() if -np.mean(v) - DT > 0)
    s = "・%s：%d 次｜隔天跳空平均 %+.1f%%、當天最高比開盤高 %+.1f%%、最低比開盤低 %.1f%%、振幅 %.1f%%｜" % (
        nm, n, np.nanmean(gap[m]) * 100, np.nanmean(oh[m]) * 100, np.nanmean(ol[m]) * 100, np.nanmean(rng[m]) * 100)
    s += "當沖做多：勝率 %d%%、平均 %+.2f%%（%d/%d 年賺）｜當沖放空：勝率 %d%%、平均 %+.2f%%（%d/%d 年賺）" % (
        round(((x - DT) > 0).mean() * 100), (x.mean() - DT) * 100, yl, len(byy), round(((-x - DT) > 0).mean() * 100), (-x.mean() - DT) * 100, ys, len(byy))
    if with_swing:
        for k, R in (("抱 5 天", sw5), ("抱 20 天", sw20)):
            r = R[m]
            r = r[~np.isnan(r)] - SW
            if len(r) > 30:
                s += "｜波段%s：勝率 %d%%、平均 %+.2f%%" % (k, round((r > 0).mean() * 100), r.mean() * 100)
    print(s, flush=True)


def main():
    B.header()
    base = B.BASE_OK
    print("=== 飆股（5 天漲 25% 以上）隔天：當沖 vs 波段 ===")
    line("全部股票（對照）", base)
    line("5 天漲幅 ≥25%", g5 >= 0.25)
    line("5 天漲幅 ≥25%、當天漲 ≥9%（接近漲停）", (g5 >= 0.25) & (g1 >= 0.09))
    line("5 天漲幅 ≥25%、當天漲 <3%（已經過熱、漲不動）", (g5 >= 0.25) & (g1 < 0.03) & (g1 > -0.03))
    line("5 天漲幅 ≥25%、當天跌 >3%（大漲後轉跌）", (g5 >= 0.25) & (g1 <= -0.03))
    line("連兩天各漲 ≥7%", (g1 >= 0.07) & (B.lag(g1, 1) >= 0.07))
    line("5 天漲幅 ≥40%", g5 >= 0.40)
    print()
    print("=== 同一批飆股，再看有沒有放量 ===")
    vr = V / np.maximum(B.lag(B.ma(V, 20), 1), 1)
    line("5 天漲幅 ≥25%＋爆量 3 倍以上", (g5 >= 0.25) & (vr >= 3))
    line("5 天漲幅 ≥25%＋量縮（1 倍以下）", (g5 >= 0.25) & (vr <= 1))
    print()
    print("=== 飆股『之前』的位置：低位階起漲 vs 已經高檔 ===")
    hi250 = B.rmax(C, 250)
    line("5 天漲 ≥25%、起漲前離一年高點還有 30% 以上（低位階）", (g5 >= 0.25) & (B.lag(C, 5) <= hi250 * 0.7))
    line("5 天漲 ≥25%、已經接近一年高點（高檔）", (g5 >= 0.25) & (C >= hi250 * 0.95))


if __name__ == "__main__":
    main()

"""
research/tv_20261224c_bt.py - 「0050 當核心＋F 訊號小額衛星」混合回測（2026-12-24 使用者：兩個都做）
核心＝0050 買進持有（拆股還原）；衛星＝rules_bt 的規則 E（出手日＋放寬賣法、每筆 10%、最多 10 檔，5 個種子平均資金曲線）
混合＝每天把資金依權重（衛星 w、核心 1-w）再平衡；w 取 0、10、20、30、50、100%
注意：衛星資金曲線只在賣出當天入帳（沒算持有中的浮動虧損），所以衛星與混合的回撤、波動都偏低；0050 資料 %s 起（用 0050 有收盤的期間）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上；隔天開盤買、扣成本 0.585%
用法：python research/tv_20261224c_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import rules_bt as RB  # noqa: E402


def main():
    B.header()
    mc = B.MC
    ok = ~np.isnan(mc)
    f0, l0 = np.nonzero(ok)[0][0], np.nonzero(ok)[0][-1]
    core = np.array(mc[f0:l0 + 1], dtype=float)
    for i in range(1, len(core)):
        if np.isnan(core[i]):
            core[i] = core[i - 1]
    days = B.D[f0:l0 + 1]
    go = [(t, j) for t, j in RB.ev if RB.cnt[t] >= 8 and 8 <= RB.dom(t) <= 23]
    wide = dict(trail=0.15, maxd=90)
    curves = []
    for s in range(5):
        c, tr = RB.run(go, wide, s)
        curves.append(c[f0:l0 + 1])
    sat = np.mean(curves, axis=0)
    r_core = core[1:] / core[:-1] - 1
    r_sat = sat[1:] / sat[:-1] - 1
    yrs = len(r_core) / 250
    yr = np.array([d[:4] for d in days[1:]])
    print("期間 %s～%s（%.1f 年）；衛星是出手日的 F 訊號（5 個種子平均）\n" % (days[0], days[-1], yrs))
    print("權重（衛星／核心）｜年化｜最大回撤（衛星只算賣出入帳，偏低）｜年化報酬÷年化波動｜賺錢的年數")
    for w in (0.0, 0.1, 0.2, 0.3, 0.5, 1.0):
        r = w * r_sat + (1 - w) * r_core
        eq = np.concatenate([[1.0], np.cumprod(1 + r)])
        ann = eq[-1] ** (1 / yrs) - 1
        dd = (eq / np.maximum.accumulate(eq) - 1).min()
        vol = r.std() * np.sqrt(250)
        ys = [np.prod(1 + r[yr == y]) - 1 for y in sorted(set(yr)) if (yr == y).sum() > 100]
        print("・衛星 %3d%%／核心 %3d%%｜年化 %+.1f%%｜最大回撤 %.0f%%｜報酬÷波動 %.2f｜%d/%d 年賺" % (
            round(w * 100), round((1 - w) * 100), ann * 100, dd * 100, ann / vol if vol else 0, sum(1 for v in ys if v > 0), len(ys)))
    print("\n=== 各年：核心 0050、衛星 F、混合 20%／80% ===")
    for y in sorted(set(yr)):
        m = yr == y
        if m.sum() < 100:
            continue
        a = np.prod(1 + r_core[m]) - 1
        b = np.prod(1 + r_sat[m]) - 1
        c = np.prod(1 + 0.2 * r_sat[m] + 0.8 * r_core[m]) - 1
        print("　%s：0050 %+.1f%%、衛星 %+.1f%%、混合 %+.1f%%" % (y, a * 100, b * 100, c * 100))


if __name__ == "__main__":
    main()

"""
research/tv_20261230_bt.py - 57股市同學會 12/29 蕭又銘「跌深股看季線負乖離：還在擴大不能接，開始收斂才買，會回到季線」
（hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買、扣成本）
定義：季線乖離＝收盤 ÷ 60 日均線 − 1；近 60 天最深乖離 ≤ −30%（他舉的例子是 −45%～−53%）
・擴大＝今天是近 60 天最深　・收斂＝最深點已過 5 天以上、近 5 天最深比前面最深淺 10 個百分點以上、今天乖離仍 ≤ −10%
用法：python research/tv_20261230_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

C = B.C


def show(name, m):
    ev = I.onsets(KL.thin(m & B.BASE_OK, 10))
    if len(ev) < 30:
        print("・%s：只有 %d 筆，太少" % (name, len(ev)))
        return
    I.stat(name + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat(name + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))
    x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
    x = x[np.isfinite(x)]
    hit = n = 0
    for t, j in ev:
        w = C[t + 1:t + 61, j] >= M60[t + 1:t + 61, j]
        if len(w) == 60:
            n += 1
            hit += bool(w.any())
    print("　　抱 20 天比同一天全部股票多賺 %+.1f%%；60 天內回到季線 %.0f%%（%d 筆）" % (x.mean() * 100, hit / max(n, 1) * 100, n), flush=True)


M60 = B.ma(C, 60)


def main():
    B.header()
    bias = C / M60 - 1
    low60 = -B.rmax(-bias, 60)
    low5 = -B.rmax(-bias, 5)
    old = B.lag(-B.rmax(-bias, 55), 5)
    up = C > B.lag(C, 1)
    F = K.f_rev & K.f_eps
    for th in (-0.30, -0.40):
        deep = low60 <= th
        wide = deep & (bias <= low60)
        conv = (old <= th) & (low5 >= old + 0.10) & (bias <= -0.10)
        lab = "最深 %d%% 以上" % (th * 100)
        show(lab + "：乖離還在擴大", wide)
        show(lab + "：乖離已收斂", conv)
        show(lab + "：收斂＋今天漲 5% 以上", conv & up & (C >= B.lag(C, 1) * 1.05))
        show(lab + "：收斂＋營收獲利都創高", conv & F)
    show("擴大＋營收獲利都創高（最深 -30%）", (low60 <= -0.3) & (bias <= low60) & F)


def regime():
    """股災（全市場季線乖離中位數 ≤ −10%）與平時分開看；idea_bt.onsets 會略過最近 45 個交易日，所以最近這段另外算帳面"""
    bias = C / M60 - 1
    low60, low5 = -B.rmax(-bias, 60), -B.rmax(-bias, 5)
    old = B.lag(-B.rmax(-bias, 55), 5)
    wide = (low60 <= -0.3) & (bias <= low60)
    conv = (old <= -0.3) & (low5 >= old + 0.10) & (bias <= -0.10)
    med = np.nanmedian(np.where(B.BASE_OK, bias, np.nan), axis=1)
    crash = (med <= -0.10)[:, None]
    show("擴大（股災時）", wide & crash)
    show("擴大（平時）", wide & ~crash)
    show("收斂（股災時）", conv & crash)
    show("收斂（平時）", conv & ~crash)
    for name, m in (("擴大", wide), ("收斂", conv)):
        mm, g = KL.thin(m & B.BASE_OK, 10), {}
        for t in range(B.T - 45, B.T - 1):
            for j in np.nonzero(mm[t])[0]:
                if B.O[t + 1, j] > 0 and C[-1, j] > 0 and B.JC[-1, j] == B.JC[t + 1, j]:
                    g.setdefault(B.D[t][:7], []).append(C[-1, j] / B.O[t + 1, j] - 1)
        for k, q in sorted(g.items()):
            print("　最近 45 天 %s %s：%d 筆、到 %s 帳面 %+.1f%%、賺 %.0f%%" % (name, k, len(q), B.D[-1], np.mean(q) * 100, np.mean(np.array(q) > 0) * 100))


if __name__ == "__main__":
    main()
    regime()

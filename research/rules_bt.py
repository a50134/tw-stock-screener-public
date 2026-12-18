"""
research/rules_bt.py - 「投資人固定規則」整套回測（2026-12-18 使用者：先回測看看勝率）
規則：營收獲利訊號 F（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線）＋ 同日 F ≥8 檔且訊號日在月內 8～23 日（出手日）＋ 放寬賣法（停損 12%、漲 10% 先賣一半、從最高收盤回落 15%、最多 90 天）
資金控管：每筆固定占「進場當時資金」的 10%、最多同時 10 檔（滿檔 100%）、一天最多新進 3 檔、候選用固定隨機種子隨機挑（不靠沒驗證的排序）；大盤 0050 近 5 天跌 6% 以上時，新進場的金額減半
資料：hist-data 2014～2026、2,598 檔含已下市；均量 500 張以上；隔天開盤買、扣成本 0.585%
注意：資金曲線只在「賣出那天」才入帳（沒算持有中的浮動虧損），所以最大回撤偏低；多種子取平均
用法：python research/rules_bt.py hist資料夾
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

T, C = B.T, B.C
sig = BC.f_rev & BC.f_eps & (R.C > R.MA20)
ev = I.onsets(K.thin(sig & B.BASE_OK))
cnt = {}
for t, j in ev:
    cnt[t] = cnt.get(t, 0) + 1
mc = B.MC
m5 = np.full(T, np.nan)
m5[5:] = mc[5:] / mc[:-5] - 1
dom = lambda t: int(B.D[t][8:10])  # noqa: E731
RES = {}


def res(t, j, kw):
    k = (t, j, tuple(sorted(kw.items())))
    if k not in RES:
        RES[k] = R.sim(t, j, **kw)
    return RES[k]


def run(cands, kw, seed, slots=10, frac=0.10, per_day=3, half_on_crash=True):
    rng = np.random.default_rng(seed)
    by = {}
    for t, j in cands:
        by.setdefault(t, []).append(j)
    eq, open_, trades = 1.0, [], []
    curve = np.full(T, np.nan)
    for t in range(T):
        done = [p for p in open_ if p[0] <= t]
        for p in done:
            eq += p[1] * p[2]
            open_.remove(p)
        curve[t] = eq
        if t in by and len(open_) < slots:
            js = list(by[t])
            rng.shuffle(js)
            for j in js[:per_day]:
                if len(open_) >= slots:
                    break
                r, d = res(t, j, kw)
                if np.isnan(r):
                    continue
                f = frac * (0.5 if (half_on_crash and m5[t] == m5[t] and m5[t] <= -0.06) else 1.0)
                open_.append((t + 1 + int(d), eq * f, r))
                trades.append((t, r))
    return curve, trades


def stats(name, cands, kw, seeds=5, **kg):
    out = []
    for s in range(seeds):
        curve, tr = run(cands, kw, s, **kg)
        c = curve[~np.isnan(curve)]
        yrs = (len(c)) / 250
        rr = np.array([x[1] for x in tr])
        dd = (c / np.maximum.accumulate(c) - 1).min()
        out.append((len(tr), (rr > 0).mean(), rr.mean(), c[-1] ** (1 / yrs) - 1, dd, c[-1]))
    o = np.mean(out, axis=0)
    print("・%s：每種子約 %d 筆、勝率 %d%%、平均每筆 %+.2f%%、資金年化 %+.1f%%、最大回撤 %.0f%%（只算賣出入帳）、最後資金 ×%.2f" % (name, o[0], round(o[1] * 100), o[2] * 100, o[3] * 100, o[4] * 100, o[5]), flush=True)


def main():
    B.header()
    ok = ~np.isnan(mc)
    f0, l0 = np.nonzero(ok)[0][0], np.nonzero(ok)[0][-1]
    print("0050 買進持有 %s→%s：年化 %.1f%%\n" % (B.D[f0], B.D[l0], ((mc[l0] / mc[f0]) ** (250 / (l0 - f0)) - 1) * 100))
    cur = {}
    allc = list(ev)
    go = [(t, j) for t, j in ev if cnt[t] >= 8 and 8 <= dom(t) <= 23]
    go8 = [(t, j) for t, j in ev if cnt[t] >= 8]
    cur_kw = {}
    wide = dict(trail=0.15, maxd=90)
    print("=== 整套規則（每筆 10%、最多 10 檔、一天最多 3 檔、隨機挑、5 個種子平均）===")
    stats("A 全部 F 訊號＋現行賣法（停損12、漲10賣半、回落10、40天）", allc, cur_kw)
    stats("B 全部 F 訊號＋放寬賣法（回落15、90天）", allc, wide)
    stats("C 同日≥8 檔＋現行賣法", go8, cur_kw)
    stats("D 出手日（同日≥8 檔且 8～23 日）＋現行賣法", go, cur_kw)
    stats("E 出手日＋放寬賣法（這就是投資人規則）", go, wide)
    stats("F 出手日＋放寬賣法，大盤急跌時不減半（對照）", go, wide, half_on_crash=False)
    print("\n=== 各年（規則 E，5 個種子合併）===")
    ys = {}
    for s in range(5):
        _, tr = run(go, wide, s)
        for t, r in tr:
            ys.setdefault(B.D[t][:4], []).append(r)
    for y in sorted(ys):
        v = np.array(ys[y])
        print("　%s：%d 筆（5 種子合計）勝率 %d%%、平均 %+.1f%%" % (y, len(v), round((v > 0).mean() * 100), v.mean() * 100))


if __name__ == "__main__":
    main()

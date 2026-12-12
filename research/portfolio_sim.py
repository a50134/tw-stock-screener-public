"""
research/portfolio_sim.py - 組合層級的月報酬模擬（2026-12-12 使用者要求：每月 KPI +3～5%、月虧上限 5%，要用「多階段篩選」做組合）
資料：hist-data 2014～2026 全市場含已下市、均量 500 張以上；訊號＝營收獲利訊號（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線）
      ＋跌深晨星／早晨十字星（大盤在月線下）；賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣、最多 40 天，扣成本）
做法：每個月的進場訊號當候選池，隨機抽 N 檔等權（每檔 100%/N 的資金，最多 30%），把每檔交易報酬算在進場那個月
      （比真實樂觀：實際要抱 1～2 個月才實現；用來看「如果這樣挑，月報酬長什麼樣」）；重複抽 300 次看分布
輸出：平均月報酬、月報酬 ≥3%／≥5% 的比例、月虧超過 5% 的比例、最差月、虧損月比例，以及依年度的平均
用法：python research/portfolio_sim.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402
import tv_20261211_bt as TV  # noqa: E402,F401

T, S, D = B.T, B.S, B.D
C, O = B.C, B.O


def events(mask):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, 10))
    out = []
    for t, j in ev:
        r = I.exit_sim(t, j, "half")
        if r == r:
            out.append((D[t][:7], r, t, j))
    return out


def sim(name, ev, n_pick, rng, draws=300):
    by = {}
    for m, r, *_ in ev:
        by.setdefault(m, []).append(r)
    months = sorted(m for m, v in by.items() if len(v) >= 1)
    res = []
    for m in months:
        v = np.array(by[m])
        k = min(n_pick, len(v))
        for _ in range(draws):
            res.append((m, v[rng.choice(len(v), k, replace=False)].sum() / n_pick))  # 沒有訊號的資金放著不動
    # 所有月份（含沒有訊號的月份＝0）
    all_months = sorted({d[:7] for d in D})
    got = {m for m, _ in res}
    for m in all_months:
        if m not in got:
            res.extend((m, 0.0) for _ in range(draws))
    x = np.array([r for _, r in res])
    mo = {}
    for m, r in res:
        mo.setdefault(m, []).append(r)
    mm = np.array([np.mean(v) for v in mo.values()])
    print("・%s（每月最多 %d 檔、每檔 %d%% 資金）：平均月報酬 %+.2f%%、月報酬≥3%% %d%%、≥5%% %d%%、月虧超過 5%% %d%%、虧損月 %d%%、最差月 %.1f%%（%d 個月，每月候選平均 %.0f 檔）" % (
        name, n_pick, 100 // n_pick, x.mean() * 100, round((x >= 0.03).mean() * 100), round((x >= 0.05).mean() * 100),
        round((x <= -0.05).mean() * 100), round((x < 0).mean() * 100), min(mm) * 100, len(mm), np.mean([len(v) for v in by.values()])), flush=True)


def rank_sim(name, ev, key, n_pick):
    """每個月在候選池裡依 key 由大到小挑前 n_pick 檔（第二階段篩選），沒有訊號的月份＝0"""
    by = {}
    for m, r, t, j in ev:
        by.setdefault(m, []).append((key(t, j), r))
    mm = []
    for m in sorted({d[:7] for d in D}):
        v = by.get(m)
        if not v:
            mm.append(0.0)
            continue
        v = sorted((x for x in v if x[0] == x[0]), key=lambda z: -z[0])[:n_pick]
        mm.append(sum(r for _, r in v) / n_pick)
    x = np.array(mm)
    mons = sorted({d[:7] for d in D})
    early = x[[i for i, m in enumerate(mons) if m < "2021"]]
    late = x[[i for i, m in enumerate(mons) if m >= "2021"]]
    print("　　前段 2014～2020 平均 %+.2f%%（≥3%% %d%%）／後段 2021～2026 平均 %+.2f%%（≥3%% %d%%）" % (early.mean() * 100, round((early >= 0.03).mean() * 100), late.mean() * 100, round((late >= 0.03).mean() * 100)), flush=True)
    print("・%s（每月前 %d 檔）：平均月報酬 %+.2f%%、≥3%% %d%%、≥5%% %d%%、月虧超過 5%% %d%%、虧損月 %d%%、最差月 %.1f%%" % (
        name, n_pick, x.mean() * 100, round((x >= 0.03).mean() * 100), round((x >= 0.05).mean() * 100),
        round((x <= -0.05).mean() * 100), round((x < 0).mean() * 100), x.min() * 100), flush=True)


def main():
    B.header()
    rng = np.random.default_rng(7)
    A = K.f_rev & K.f_eps & (C > K.MA20)
    mk = K.f_mkt
    ms = (KL.morning | TV.KL.morning_doji_mask()) & KL.low_zone & ~mk
    evA, evM = events(A), events(ms)
    print("事件數：營收獲利 %d、跌深晨星 %d" % (len(evA), len(evM)))
    for name, ev in (("營收獲利訊號", evA), ("跌深晨星（大盤弱）", evM), ("兩個合併", evA + evM)):
        for n in ((5,) if len(sys.argv) > 2 else (3, 5, 8)):
            sim(name, ev, n, rng)
    # 第二階段：每月在候選池裡用規則排名挑（對照上面的隨機抽）
    ret = C / B.lag(C, 1) - 1
    vol60 = np.sqrt(np.nanmean(np.stack([ret ** 2] + [B.lag(ret, k) ** 2 for k in range(1, 60)]), axis=0))
    inst = (B.ma(B.nn(B.FI), 5) + B.ma(B.nn(B.IT), 5)) / np.maximum(B.ma(B.V, 20), 1)
    mom = C / B.lag(C, 60) - 1
    hi120 = C / np.maximum(B.rmax(C, 120), 1)
    z = lambda a: (a - np.nanmean(a)) / np.nanstd(a)  # noqa: E731
    keys = (("低波動優先", lambda t, j: -vol60[t, j]), ("法人買超力道優先", lambda t, j: inst[t, j]),
            ("60 日動能優先", lambda t, j: mom[t, j]), ("離 120 日高點近優先", lambda t, j: hi120[t, j]),
            ("綜合（低波動＋法人＋離高點）", lambda t, j: -vol60[t, j] / 0.03 + inst[t, j] / 0.05 + hi120[t, j] * 2))
    ev = evA + evM
    for n in (3, 5):
        for nm, k in keys:
            rank_sim("兩個合併｜" + nm, ev, k, n)


if __name__ == "__main__":
    main()

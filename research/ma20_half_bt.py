"""
research/ma20_half_bt.py - 0050 在月線下：營收獲利訊號 F「全部擋掉」vs「部位減半」vs「不管」（2026-12-20 使用者同意晚報改用 F、月線下改部位減半）
另外看：每晚「可買」只留前 8 檔、用月營收年增排序，有沒有比隨便挑 8 檔好
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、扣成本 0.585%
賣法＝放寬賣法（停損 12%、漲 10% 先賣一半、從最高收盤回落 15%、最多 90 天），跟 research/fsignal.py、exits.py 一樣
資金模擬沿用 research/rules_bt.py：每筆 10%、最多 10 檔、一天最多新進 3 檔、隨機挑、5 個種子平均；只在賣出那天入帳（回撤偏低）
用法：python research/ma20_half_bt.py hist資料夾
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as BC  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as K  # noqa: E402
import ret_bt as R  # noqa: E402

T, C, D, S = B.T, B.C, B.D, B.S
WIDE = dict(trail=0.15, maxd=90)
base = BC.f_rev & BC.f_eps & (R.C > R.MA20) & B.BASE_OK
ev = I.onsets(K.thin(base))
cnt = {}
for t, j in ev:
    cnt[t] = cnt.get(t, 0) + 1
mc = B.MC
mma = np.full(T, np.nan)
for t in range(19, T):
    w = mc[t - 19:t + 1]
    if not np.isnan(w).any():
        mma[t] = w.mean()
BELOW = mc < mma  # 0050 收盤在月線下（nan 當作不在下面）
m5 = np.full(T, np.nan)
m5[5:] = mc[5:] / mc[:-5] - 1
dom = lambda t: int(D[t][8:10])  # noqa: E731
RES = {}


def res(t, j):
    if (t, j) not in RES:
        RES[(t, j)] = R.sim(t, j, **WIDE)
    return RES[(t, j)]


def per_trade(name, evs):
    rr = np.array([res(t, j)[0] for t, j in evs])
    tt = np.array([t for t, j in evs])
    ok = ~np.isnan(rr)
    rr, tt = rr[ok], tt[ok]
    if not len(rr):
        print("・%s：沒有樣本" % name)
        return
    mid = np.searchsorted(np.array(D), "2020-07-01")
    a, b = rr[tt < mid], rr[tt >= mid]
    yrs = sorted({D[t][:4] for t in tt})
    yw = sum(1 for y in yrs if rr[np.array([D[t][:4] == y for t in tt])].mean() > 0)
    print("・%s：%d 筆、勝率 %d%%、平均 %+.2f%%（前段 %s／後段 %s）；%d 年裡 %d 年平均賺" % (
        name, len(rr), round((rr > 0).mean() * 100), rr.mean() * 100,
        "%d%%／%+.1f%%" % (round((a > 0).mean() * 100), a.mean() * 100) if len(a) else "—",
        "%d%%／%+.1f%%" % (round((b > 0).mean() * 100), b.mean() * 100) if len(b) else "—", len(yrs), yw), flush=True)


def run(cands, seed, mode, slots=10, frac=0.10, per_day=3):
    """mode：none＝不管大盤、block＝0050 月線下不進場、half＝0050 月線下金額減半"""
    rng = np.random.default_rng(seed)
    by = {}
    for t, j in cands:
        by.setdefault(t, []).append(j)
    eq, open_, trades = 1.0, [], []
    curve = np.full(T, np.nan)
    for t in range(T):
        for p in [p for p in open_ if p[0] <= t]:
            eq += p[1] * p[2]
            open_.remove(p)
        curve[t] = eq
        if t in by and len(open_) < slots:
            if mode == "block" and BELOW[t]:
                continue
            js = list(by[t])
            rng.shuffle(js)
            for j in js[:per_day]:
                if len(open_) >= slots:
                    break
                r, d = res(t, j)
                if np.isnan(r):
                    continue
                f = frac * (0.5 if (mode == "half" and BELOW[t]) else 1.0)
                open_.append((t + 1 + int(d), eq * f, r))
                trades.append((t, r))
    return curve, trades


def port(name, cands, mode, seeds=5):
    out = []
    for s in range(seeds):
        curve, tr = run(cands, s, mode)
        c = curve[~np.isnan(curve)]
        rr = np.array([x[1] for x in tr])
        out.append((len(tr), (rr > 0).mean(), rr.mean(), c[-1] ** (250 / len(c)) - 1, (c / np.maximum.accumulate(c) - 1).min(), c[-1]))
    o = np.mean(out, axis=0)
    print("・%s：每種子約 %d 筆、勝率 %d%%、平均每筆 %+.2f%%、資金年化 %+.1f%%、最大回撤 %.0f%%、最後資金 ×%.2f" % (
        name, o[0], round(o[1] * 100), o[2] * 100, o[3] * 100, o[4] * 100, o[5]), flush=True)


def yoy_matrix():
    """每天每檔「最新月營收年增率」（每月 11 日起換新月份，跟 F 的營收條件同一個時間點）"""
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    Y = np.full((T, S), np.nan)
    months = sorted(rev)
    starts = []
    for ym in months:
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
        starts.append(next((i for i, d in enumerate(D) if d >= "%04d-%02d-11" % (ny, nm)), None))
    for k, ym in enumerate(months):
        t0 = starts[k]
        if t0 is None:
            continue
        t1 = next((s for s in starts[k + 1:] if s is not None), T)
        y, mo = int(ym[:4]), int(ym[5:])
        for c, v in rev[ym].items():
            j = ix.get(c)
            ly = (rev.get("%04d-%02d" % (y - 1, mo)) or {}).get(c)
            if j is not None and v and ly and ly > 0:
                Y[t0:t1, j] = v / ly - 1
    return Y


def ranking():
    """每晚全部符合 F 的股票（不只新出現的），每 5 個交易日取一天：前 8 名（月營收年增最大）vs 隨便挑 8 檔 vs 全部"""
    Y = yoy_matrix()
    rng = np.random.default_rng(0)
    top, rnd, allr, rest = [], [], [], []
    for t in range(250, T - 92, 5):
        js = np.nonzero(base[t])[0]
        if len(js) < 9:
            continue
        order = sorted(js, key=lambda j: -(Y[t, j] if Y[t, j] == Y[t, j] else -9))
        pick = rng.choice(js, 8, replace=False)
        for lst, sel in ((top, order[:8]), (rest, order[8:]), (rnd, pick), (allr, js)):
            for j in sel:
                r = res(t, int(j))[0]
                if r == r:
                    lst.append(r)
    for nm, v in (("月營收年增前 8 名", top), ("排在第 9 名以後", rest), ("隨便挑 8 檔", rnd), ("當天全部", allr)):
        v = np.array(v)
        print("・%s：%d 筆、勝率 %d%%、平均 %+.2f%%" % (nm, len(v), round((v > 0).mean() * 100), v.mean() * 100), flush=True)


def main():
    B.header()
    go = [(t, j) for t, j in ev if cnt[t] >= 8 and 8 <= dom(t) <= 23]
    print("\n=== 每筆結果（F 新出現的訊號，放寬賣法）：0050 在月線上 vs 月線下 ===")
    per_trade("全部 F，0050 月線上", [(t, j) for t, j in ev if not BELOW[t]])
    per_trade("全部 F，0050 月線下", [(t, j) for t, j in ev if BELOW[t]])
    per_trade("出手日，0050 月線上", [(t, j) for t, j in go if not BELOW[t]])
    per_trade("出手日，0050 月線下", [(t, j) for t, j in go if BELOW[t]])
    per_trade("全部 F，0050 月線下且 5 天跌 6% 以上（急跌）", [(t, j) for t, j in ev if BELOW[t] and m5[t] <= -0.06])
    print("\n=== 資金模擬（每筆 10%、最多 10 檔、一天最多 3 檔、隨機挑、5 個種子平均）===")
    for nm, cands in (("全部 F", ev), ("出手日", go)):
        port(nm + "＋月線下全部擋掉（舊規則）", cands, "block")
        port(nm + "＋月線下部位減半（新規則）", cands, "half")
        port(nm + "＋不管大盤（對照）", cands, "none")
    print("\n=== 「可買」只留前 8 檔的排序（每晚全部 F 名單，每 5 天取一天）===")
    ranking()


if __name__ == "__main__":
    main()

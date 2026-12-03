"""
research/boll_combo_bt.py - 布林通道＋哪些條件會提高勝率（2026-12-03 使用者問）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、抱 20 天、扣成本
基底訊號（布林）：A 突破布林上軌＋月線上揚　B 沿上軌（%b>0.8）＋月線季線上揚　C 跌破下軌後收回下軌（均值回歸）＋季線上揚
搭配條件：投信買超、外資連買、融資減少、營收創新高＋年增、EPS 年增、大盤在月線上、不追高（5 天漲幅小）、
          量增、相對強度前 20%、離一年高點遠（低位階）、離 60 天高點近
防「試很多組合找到好看的」：把 2014～2020 當找規則的期間、2021～2026 當驗證期間，兩段都要好才算數
用法：python research/boll_combo_bt.py hist資料夾
"""
import gzip
import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import improve_bt as I  # noqa: E402

T, S, C, V, FI, IT, D, YR = B.T, B.S, B.C, B.V, B.FI, B.IT, B.D, B.YR
nn = B.nn
COST = 0.00585
MA5, MA10, MA20, MA60 = B.ma(C, 5), B.ma(C, 10), B.ma(C, 20), B.ma(C, 60)
SD = np.sqrt(np.maximum(B.ma(C * C, 20) - MA20 ** 2, 0))
UP, LOW = MA20 + 2 * SD, MA20 - 2 * SD
PB = np.where(UP > LOW, (C - LOW) / (UP - LOW), np.nan)
rise20b = MA20 > B.lag(MA20, 3)
rise60 = MA60 > B.lag(MA60, 3)
HI250, HI60 = B.rmax(C, 250), B.rmax(C, 60)


def rsum(x, n):
    cs = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(nn(x), axis=0)])
    out = np.full(x.shape, np.nan)
    out[n - 1:] = cs[n:] - cs[:-n]
    return out


def streak(x):
    out = np.zeros(x.shape)
    for t in range(1, T):
        out[t] = np.where(nn(x[t]) > 0, out[t - 1] + 1, 0)
    return out


IT5, V5, FI5 = rsum(IT, 5), rsum(V, 5), rsum(FI, 5)
f_it = (IT5 / np.maximum(V5, 1) >= 0.03)
f_fi = (streak(FI) >= 3) & (FI5 > 0)
MG = B.MG
MG5 = np.full((T, S), np.nan)
MG5[5:] = MG[5:] / np.where(MG[:-5] > 0, MG[:-5], np.nan) - 1
f_mg = MG5 <= -0.03
g5 = C / B.lag(C, 5) - 1
f_nochase = g5 <= 0.10
vr = V / np.maximum(B.lag(B.ma(V, 20), 1), 1)
f_vol = vr >= 1.5
R60 = C / B.lag(C, 60) - 1
rs = np.full((T, S), np.nan)
for t in range(60, T):
    m = B.BASE_OK[t] & ~np.isnan(R60[t])
    if m.sum() > 50:
        thr = np.nanpercentile(R60[t][m], 80)
        rs[t] = np.where(m, R60[t] >= thr, False)
f_rs = rs == 1
f_low = C <= HI250 * 0.8
f_near = C >= HI60 * 0.95
f_mkt = np.repeat((B.MC > I.M20)[:, None], S, axis=1)


def rev_masks():
    """營收：每個月 11 日起用最新一個月的營收判斷（創 12 個月新高、年增 20% 以上）"""
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    m = np.zeros((T, S), bool)
    months = sorted(rev)
    starts = []
    for ym in months:
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
        t = next((i for i, d in enumerate(D) if d >= "%04d-%02d-11" % (ny, nm)), None)
        starts.append(t)
    for k, ym in enumerate(months):
        t0 = starts[k]
        if t0 is None:
            continue
        t1 = next((s for s in starts[k + 1:] if s is not None), T)
        y, mo = int(ym[:4]), int(ym[5:])
        for c, v in rev[ym].items():
            j = ix.get(c)
            if j is None or v is None:
                continue
            prev = [(rev.get("%04d-%02d" % ((y * 12 + mo - 1 - q) // 12, (y * 12 + mo - 1 - q) % 12 + 1)) or {}).get(c) for q in range(1, 12)]
            ly = (rev.get("%04d-%02d" % (y - 1, mo)) or {}).get(c)
            if None in prev or not ly or ly <= 0:
                continue
            if v > max(prev) and v / ly - 1 >= 0.2:
                m[t0:t1, j] = True
    return m


def eps_mask():
    """EPS：最新公布的一季 EPS 為正、比去年同季多 20% 以上（Q1 5/16、Q2 8/15、Q3 11/15、Q4 隔年 3/31 公布）"""
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    pub = {"Q1": "05-16", "Q2": "08-15", "Q3": "11-15"}
    m = np.zeros((T, S), bool)
    for c, qs in fin.items():
        j = ix.get(c)
        if j is None:
            continue
        ev = []
        for q, v in qs.items():
            y, qq = int(q[:4]), q[5:]
            d = "%04d-%s" % (y, pub[qq]) if qq in pub else "%04d-03-31" % (y + 1)
            e, ly = v.get("eps"), (qs.get("%d-%s" % (y - 1, qq)) or {}).get("eps")
            ok = e is not None and ly is not None and e > 0 and ly > 0 and e >= ly * 1.2
            ev.append((d, ok))
        ev.sort()
        for k, (d, ok) in enumerate(ev):
            t0 = next((i for i, x in enumerate(D) if x >= d), None)
            if t0 is None:
                continue
            t1 = next((i for i, x in enumerate(D) if k + 1 < len(ev) and x >= ev[k + 1][0]), T)
            if ok:
                m[t0:t1, j] = True
    return m


f_rev = rev_masks()
f_eps = eps_mask()
FILTERS = {"投信買超": f_it, "外資連買": f_fi, "融資減少": f_mg, "營收創新高＋年增20%": f_rev, "EPS年增20%": f_eps, "大盤在月線上": f_mkt,
           "不追高(5天漲≤10%)": f_nochase, "量增1.5倍": f_vol, "相對強度前20%": f_rs, "離一年高點≥20%(低位階)": f_low, "離60天高點5%內": f_near}
BASES = {
    "A 突破布林上軌＋月線上揚": (C > UP) & (B.lag(C, 1) <= B.lag(UP, 1)) & rise20b,
    "B 沿上軌(%b>0.8)＋月線季線上揚": (PB > 0.8) & rise20b & rise60 & (C > MA60),
    "C 跌破下軌後收回＋季線上揚": (B.lag(C, 1) < B.lag(LOW, 1)) & (C > LOW) & rise60,
}
R = B.R20
BASE20 = B.BASE20


def events(sig):
    sig = sig & B.BASE_OK
    rows, last = [], np.full(S, -10 ** 9)
    for t in range(T):
        for j in np.nonzero(sig[t])[0]:
            if t - last[j] >= 20 and not np.isnan(R[t, j]):
                last[j] = t
                rows.append((t, j))
    return rows


def stats(ev, lo=None, hi=None):
    r = [R[t, j] - COST + 0.0 for t, j in ev if (lo is None or YR[t] >= lo) and (hi is None or YR[t] <= hi)]
    ex = [R[t, j] - BASE20[t] for t, j in ev if (lo is None or YR[t] >= lo) and (hi is None or YR[t] <= hi) and not np.isnan(BASE20[t])]
    if len(r) < 30:
        return None
    r = np.array(r)
    return len(r), (r > 0).mean(), r.mean(), float(np.nanmean(ex))


def main():
    B.header()
    print("說明：報酬已扣成本 0.585%%；全部股票隨便買抱 20 天勝率 %.0f%%（沒扣成本）\n" % 46)
    out = []
    for bn, bs in BASES.items():
        e0 = events(bs)
        s = stats(e0)
        print("【%s】基底：%d 次、勝率 %d%%、平均 %+.1f%%、多賺 %+.1f%%" % (bn, s[0], s[1] * 100, s[2] * 100, s[3] * 100))
        names = list(FILTERS)
        combos = [(n,) for n in names] + list(itertools.combinations(names, 2))
        for cb in combos:
            m = bs.copy()
            for n in cb:
                m &= FILTERS[n]
            ev = events(m)
            a, b = stats(ev, None, 2020), stats(ev, 2021, None)
            al = stats(ev)
            if not (a and b and al):
                continue
            out.append((min(a[1], b[1]), bn, cb, al, a, b))
    out.sort(key=lambda x: -x[0])
    print("\n=== 兩段期間（2014～2020、2021～2026）勝率都高的組合（每段至少 30 次），依較低的那段勝率排序 前 25 名 ===")
    for mn, bn, cb, al, a, b in out[:25]:
        print("・%s ＋ %s：全期 %d 次、勝率 %d%%、平均 %+.1f%%、多賺 %+.1f%%｜2014～2020：%d 次 %d%%、%+.1f%%｜2021～2026：%d 次 %d%%、%+.1f%%" % (
            bn[:1], "＋".join(cb), al[0], al[1] * 100, al[2] * 100, al[3] * 100, a[0], a[1] * 100, a[2] * 100, b[0], b[1] * 100, b[2] * 100))
    print("\n=== 全期次數 300 次以上，依勝率排序 前 15 名 ===")
    big = [x for x in out if x[3][0] >= 300]
    for mn, bn, cb, al, a, b in sorted(big, key=lambda x: -x[3][1])[:15]:
        print("・%s ＋ %s：全期 %d 次、勝率 %d%%、平均 %+.1f%%、多賺 %+.1f%%｜前段 %d%%、後段 %d%%" % (bn[:1], "＋".join(cb), al[0], al[1] * 100, al[2] * 100, al[3] * 100, a[1] * 100, b[1] * 100))
    print("\n共試了 %d 個組合（組合越多，越可能碰巧有好看的；所以才分兩段驗證）" % len(out))


if __name__ == "__main__":
    main()

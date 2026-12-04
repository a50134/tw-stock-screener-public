"""
research/idea_bt.py - 提高勝率想法回測（2026-12-04 使用者回「全」）
7 賣出方式（分批、移動停利）　8 財報公布後 EPS 驚喜　9 族群輪動（用股票代號前兩碼近似產業）　10 營收連續加速成長
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、扣成本 0.585%
驗證：前段 2014～2020／後段 2021～2026 勝率；每月平均勝率（一個月一票，避免被少數幾個大反彈月份撐高）
用法：python research/idea_bt.py hist資料夾
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V, YR, D = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.YR, B.D
COST = 0.00585
MA20 = K.MA20
MON = np.array([d[:7] for d in D])
BASE20 = B.BASE20


def hold_ret(t, j, n):
    e = t + 1
    if e + n - 1 >= T or not (O[e, j] > 0) or not (C[e + n - 1, j] > 0) or B.JC[e + n, j] - B.JC[e, j] > 0:
        return np.nan
    return C[e + n - 1, j] / O[e, j] - 1 - COST


def exit_sim(t, j, kind):
    """kind: fix20／sl12tp20／trail／half。回傳報酬（扣成本）或 nan。收盤條件隔天開盤執行"""
    e = t + 1
    if e + 1 >= T or not (O[e, j] > 0):
        return np.nan
    buy = O[e, j]
    n = 20 if kind in ("fix20", "sl12tp20") else 40
    if e + n - 1 >= T:
        return np.nan
    if kind == "fix20":
        return hold_ret(t, j, 20)
    stop = buy * 0.88
    peak, armed = buy, False
    half_done, half_px = False, 0.0
    for k in range(e, e + n):
        if k > e and B.JUMP[k, j]:
            px = C[k - 1, j]
            return fin(kind, buy, px, half_done, half_px)
        if k > e and C[k - 1, j] < stop:
            return fin(kind, buy, O[k, j] or C[k - 1, j], half_done, half_px)
        if kind == "sl12tp20":
            tg = buy * 1.2
            if HI[k, j] >= tg:
                return fin(kind, buy, max(O[k, j] if k > e else tg, tg), half_done, half_px)
        if kind == "half" and not half_done and HI[k, j] >= buy * 1.10:
            half_done, half_px = True, max(O[k, j] if k > e else buy * 1.10, buy * 1.10)
            stop = max(stop, buy)  # 賣一半後剩下的停損拉到成本
        if C[k, j] > peak:
            peak = C[k, j]
        if peak >= buy * 1.10 and kind in ("trail", "half"):
            armed = True
        if armed:
            stop = max(stop, peak * 0.90)
    return fin(kind, buy, C[e + n - 1, j], half_done, half_px)


def fin(kind, buy, px, half_done, half_px):
    if kind == "half" and half_done:
        return 0.5 * (half_px / buy - 1) + 0.5 * (px / buy - 1) - COST
    return px / buy - 1 - COST


def stat(name, ev, fn):
    rows = [(t, j, fn(t, j)) for t, j in ev]
    rows = [x for x in rows if not np.isnan(x[2])]
    if len(rows) < 100:
        print("・%s：%d 筆（太少）" % (name, len(rows)))
        return
    r = np.array([x[2] for x in rows])
    yr = np.array([YR[x[0]] for x in rows])
    mm = np.array([MON[x[0]] for x in rows])
    a, b = yr <= 2020, yr >= 2021
    mw = np.mean([(r[mm == k] > 0).mean() for k in set(mm) if (mm == k).sum() >= 3])
    ys = [r[yr == y].mean() for y in sorted(set(yr)) if (yr == y).sum() >= 10]
    print("・%s：%d 筆、勝率 %d%%、平均 %+.1f%%、中位數 %+.1f%%、最差 %.0f%%｜前段 %d%%／後段 %d%%、每月平均勝率 %d%%、%d/%d 年賺" % (
        name, len(r), round((r > 0).mean() * 100), r.mean() * 100, np.median(r) * 100, r.min() * 100,
        round((r[a] > 0).mean() * 100) if a.any() else 0, round((r[b] > 0).mean() * 100) if b.any() else 0, mw * 100, sum(1 for v in ys if v > 0), len(ys)), flush=True)


def onsets(mask):
    m = mask & B.BASE_OK
    pm = np.vstack([np.zeros((1, S), bool), m[:-1]])
    on = m & ~pm
    return [(t, j) for t in range(T - 45) for j in np.nonzero(on[t])[0]]


def main():
    B.header()
    # ---- 基礎事件：營收創新高＋年增 20% 且 EPS 年增 20%、站上月線 ----
    base = onsets(K.f_rev & K.f_eps & (C > MA20))
    print("=== 7 賣出方式（訊號：營收創新高＋年增 20%%＋EPS 年增 20%%＋站上月線，每次新出現算一次；%d 筆）===" % len(base))
    for nm, kind in (("抱 20 天不停損", "fix20"), ("停損 12%＋目標 20%（20 天）", "sl12tp20"),
                     ("停損 12%＋漲 10% 後從最高點回落 10% 出場（最多 40 天）", "trail"),
                     ("漲到 10% 先賣一半、剩下停損拉到成本＋回落 10% 出場（最多 40 天）", "half")):
        stat(nm, base, lambda t, j, k=kind: exit_sim(t, j, k))
    print()
    # ---- 8 EPS 驚喜 ----
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    pub = {"Q1": "05-16", "Q2": "08-15", "Q3": "11-15"}
    ev_s, ev_a, ev_all = [], [], []
    for c, qs in fin.items():
        j = ix.get(c)
        if j is None:
            continue
        for q, v in qs.items():
            y, qq = int(q[:4]), q[5:]
            d = "%04d-%s" % (y, pub[qq]) if qq in pub else "%04d-03-31" % (y + 1)
            t = next((i for i, x in enumerate(D) if x >= d), None)
            e, ly = v.get("eps"), (qs.get("%d-%s" % (y - 1, qq)) or {}).get("eps")
            if t is None or e is None or ly is None or t >= T - 45 or not B.BASE_OK[t, j]:
                continue
            ev_all.append((t, j))
            if e > 0 and ly > 0 and e >= ly * 1.5:
                ev_s.append((t, j))
                # 加速：前一季年增率更低
                pq = "%d-Q%d" % ((y, int(qq[1]) - 1) if qq != "Q1" else (y - 1, 4))
                pe, ply = (qs.get(pq) or {}).get("eps"), (qs.get("%d-%s" % (int(pq[:4]) - 1, pq[5:])) or {}).get("eps")
                if pe is not None and ply and ply > 0 and pe / ply < e / ly:
                    ev_a.append((t, j))
    print("=== 8 財報公布後 EPS 驚喜（公布日當天或之後第一個交易日訊號，隔天開盤買）===")
    for nm, ev in (("所有財報公布（對照）", ev_all), ("單季 EPS 為正、比去年同季多 50% 以上", ev_s), ("同上＋比前一季年增率更高（加速）", ev_a)):
        stat(nm + " → 抱 20 天", ev, lambda t, j: hold_ret(t, j, 20))
        stat(nm + " → 抱 40 天", ev, lambda t, j: hold_ret(t, j, 40))
    print()
    # ---- 9 族群輪動（代號前兩碼近似產業）----
    grp = np.array([c[:2] for c in B.CODES])
    ret60 = C / B.lag(C, 60) - 1
    gs = sorted(set(grp))
    strength = np.full((T, len(gs)), np.nan)
    for gi, g in enumerate(gs):
        cols = np.nonzero((grp == g) & B.ETF == False)[0] if False else np.nonzero((grp == g) & ~B.ETF)[0]  # noqa: E712
        if len(cols) >= 8:
            sub = np.where(B.LIQ[:, cols], ret60[:, cols], np.nan)
            cnt = (~np.isnan(sub)).sum(axis=1)
            with np.errstate(all="ignore"):
                strength[:, gi] = np.where(cnt >= 5, np.nanmedian(sub, axis=1), np.nan)
    top = np.zeros((T, S), bool)
    for t in range(60, T):
        row = strength[t]
        if (~np.isnan(row)).sum() >= 6:
            thr = np.nanpercentile(row, 75)
            ok = {gs[gi] for gi in range(len(gs)) if not np.isnan(row[gi]) and row[gi] >= thr}
            top[t] = np.isin(grp, list(ok))
    print("=== 9 族群輪動（用股票代號前兩碼當產業的近似；族群 60 天漲幅中位數排前 25%）===")
    f20 = lambda t, j: hold_ret(t, j, 20)  # noqa: E731
    e_all = onsets(top & K.f_near)
    stat("強勢族群＋個股離 60 天高點 5% 內（新出現）", e_all, f20)
    e_g = onsets(top & K.f_rev & K.f_eps)
    stat("強勢族群＋營收創新高＋EPS 年增 20%", e_g, f20)
    e_n = onsets(~top & K.f_rev & K.f_eps)
    stat("不在強勢族群＋營收創新高＋EPS 年增 20%（對照）", e_n, f20)
    e_r = onsets(top & K.f_rev & K.f_eps & (C > MA20))
    stat("強勢族群＋營收＋EPS＋站上月線", e_r, f20)
    print()
    # ---- 10 營收連續加速 ----
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    months = sorted(rev)
    ev_acc, ev_hi = [], []
    for k, ym in enumerate(months):
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
        t = next((i for i, d in enumerate(D) if d >= "%04d-%02d-11" % (ny, nm)), None)
        if t is None or t >= T - 45:
            continue

        def yoy(yy, mm_, c):
            a = (rev.get("%04d-%02d" % (yy, mm_)) or {}).get(c)
            b = (rev.get("%04d-%02d" % (yy - 1, mm_)) or {}).get(c)
            return a / b - 1 if a and b and b > 0 else None
        for c in rev[ym]:
            j = ix.get(c)
            if j is None or not B.BASE_OK[t, j]:
                continue
            p1 = (y, mo - 1) if mo > 1 else (y - 1, 12)
            p2 = (p1[0], p1[1] - 1) if p1[1] > 1 else (p1[0] - 1, 12)
            a, b, c2 = yoy(y, mo, c), yoy(p1[0], p1[1], c), yoy(p2[0], p2[1], c)
            if a is None or b is None or c2 is None:
                continue
            if a >= 0.2 and a > b > c2:
                ev_acc.append((t, j))
            if a >= 0.2 and b >= 0.2 and c2 >= 0.2:
                ev_hi.append((t, j))
    print("=== 10 營收連續加速成長（每月 11 日後判斷）===")
    stat("年增連 3 個月 ≥20%（對照）", ev_hi, f20)
    stat("年增連 3 個月加速（本月>上月>前月）且本月 ≥20%", ev_acc, f20)
    ev_acc2 = [(t, j) for t, j in ev_acc if C[t, j] > MA20[t, j]]
    stat("加速＋站上月線", ev_acc2, f20)
    ev_acc3 = [(t, j) for t, j in ev_acc if K.f_eps[t, j]]
    stat("加速＋EPS 年增 20%", ev_acc3, f20)


if __name__ == "__main__":
    main()

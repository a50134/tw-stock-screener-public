"""
research/tv_20261129_bt.py - 11/27～11/29 財經節目說法回測（資料已補齊：hist-data 2014 起全市場含已下市、期貨法人 2018-06 起、月營收 2014 起）
買法同 research/full_bt.py（隔天開盤買、均量 500 張以上、除權息跳空跳過、跟同一天全部股票比）
用法：python research/tv_20261129_bt.py hist資料夾
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V, FI, IT = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.FI, B.IT
MC, YR, D = B.MC, B.YR, B.D
M40, M120 = B.mfwd(40), B.mfwd(120)
IX = {c: i for i, c in enumerate(B.CODES)}
nn = B.nn


def ma1(x, n):
    return B.ma(x[:, None], n)[:, 0]


def kd(c, h, l, n=9):
    """台灣常用 KD（RSV 9 天、K/D 各 1/3 平滑）"""
    hh, ll = B.rmax(h, n), B.rmin(l, n)
    rsv = np.where(hh > ll, (c - ll) / (hh - ll) * 100, 50)
    K, Dd = np.full(c.shape, np.nan), np.full(c.shape, np.nan)
    k = np.full(c.shape[1], 50.0)
    d = np.full(c.shape[1], 50.0)
    for t in range(c.shape[0]):
        r = rsv[t]
        ok = ~np.isnan(r)
        k = np.where(ok, k * 2 / 3 + np.nan_to_num(r) / 3, k)
        d = np.where(ok, d * 2 / 3 + k / 3, d)
        K[t], Dd[t] = np.where(ok, k, np.nan), np.where(ok, d, np.nan)
    return K, Dd


def part_yearline():
    print("=== ① 週日趴：大盤跌破年線後 40／60／120 天都有不錯反彈（說 60 天 +10.9%、120 天 +26%）— 0050 2014 起 ===")
    m240 = ma1(MC, 240)
    below = MC < m240
    first = np.zeros(T, bool)
    first[1:] = below[1:] & ~below[:-1]  # 從年線上跌破的那一天
    for nm, R in (("40 天", M40), ("60 天", B.M60), ("120 天", M120)):
        B.stat_mkt("跌破年線當天 → %s" % nm, first, R)
        B.stat_mkt("  在年線下的所有日子 → %s" % nm, below & ~np.isnan(m240), R)
    print()


def part_fut_short():
    print("=== ② 外資台指期空單很大（10 萬口）不可怕；空單 9 萬口以下對行情比較有利 — 2018-06 起 ===")
    has = ~np.isnan(B.TXF)
    for lo, hi, nm in ((-1e9, -90000, "外資淨空單 9 萬口以上"), (-90000, -50000, "5～9 萬口"), (-50000, -20000, "2～5 萬口"), (-20000, 1e9, "2 萬口以下或淨多")):
        s = has & (B.TXF > lo) & (B.TXF <= hi)
        B.stat_mkt(nm + " → 20 天", s, B.M20, has)
        B.stat_mkt(nm + " → 60 天", s, B.M60, has)
    p = B.rank_past(B.TXF)
    hp = ~np.isnan(p)
    B.stat_mkt("外資淨空單一年來最多（後 5%）→ 20 天", hp & (p < 0.05), B.M20, hp)
    B.stat_mkt("外資淨空單一年來最多（後 5%）→ 60 天", hp & (p < 0.05), B.M60, hp)
    print("・目前外資淨未平倉 %s 口（%s）" % ("{:,}".format(int(B.TXF[has][-1])), D[np.nonzero(has)[0][-1]]))
    print()


def part_revhigh_count():
    print("=== ③ 王者：股價大跌但創營收新高的公司很多（171 家）＝基本面好 — 月營收 2014 起 ===")
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    months = sorted(rev)
    best = {}
    rows = []
    for ym in months:
        y, m = int(ym[:4]), int(ym[5:])
        n_hi = n_all = 0
        for c, v in rev[ym].items():
            if v is None:
                continue
            if c in best and y >= 2016:  # 有 2 年以上紀錄才算「創新高」
                n_all += 1
                if v > best[c]:
                    n_hi += 1
            best[c] = max(best.get(c, 0), v)
        if n_all:
            ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
            t = next((i for i, d in enumerate(D) if d >= "%04d-%02d-11" % (ny, nm)), None)
            if t is not None:
                rows.append((t, n_hi / n_all, ym))
    ratio = np.array([r[1] for r in rows])
    q = np.quantile(ratio, [1 / 3, 2 / 3])
    for nm, f in (("創新高家數比例高（前 1/3）", lambda x: x >= q[1]), ("中間", lambda x: q[0] <= x < q[1]), ("比例低（後 1/3）", lambda x: x < q[0])):
        s = np.zeros(T, bool)
        for t, x, _ in rows:
            if f(x):
                s[t] = True
        B.stat_mkt(nm + " → 60 天", s, B.M60)
    s = np.zeros(T, bool)
    for t, x, _ in rows:
        if x >= q[1] and B.M60H[t] <= -0.10:
            s[t] = True
    B.stat_mkt("大盤離高點 −10% 以上，但創新高比例高 → 60 天", s, B.M60)
    s = np.zeros(T, bool)
    for t, x, _ in rows:
        if x < q[1] and B.M60H[t] <= -0.10:
            s[t] = True
    B.stat_mkt("  對照：大盤離高點 −10% 以上，創新高比例不高 → 60 天", s, B.M60)
    print("・最近：%s 創新高比例 %.0f%%（全部月份 1/3、2/3 分界 %.0f%%、%.0f%%）" % (rows[-1][2], rows[-1][1] * 100, q[0] * 100, q[1] * 100))
    print()


def part_fin_kd():
    print("=== ④ 彥均：金融股（以銀行為主的金控）不追高，KD 低檔黃金交叉買 ===")
    banks = [c for c in ("2880", "2881", "2882", "2883", "2884", "2885", "2886", "2887", "2888", "2889", "2890", "2891", "2892", "5880", "2801", "2834", "2836", "2838", "2845", "2849", "2897", "5876") if c in IX]
    mask = np.zeros(S, bool)
    mask[[IX[c] for c in banks]] = True
    K, Dd = kd(C, HI, LO)
    gc = (K > Dd) & (B.lag(K, 1) <= B.lag(Dd, 1))
    B.stat_stock("金融股 KD 黃金交叉、K<20", gc & (B.lag(K, 1) < 20) & mask[None, :])
    B.stat_stock("金融股 KD 黃金交叉、K<30", gc & (B.lag(K, 1) < 30) & mask[None, :])
    B.stat_stock("  金融股 KD 黃金交叉（不限位置）", gc & mask[None, :])
    B.stat_stock("  金融股隨便買", B.BASE_OK & mask[None, :], dedupe=20)
    B.stat_stock("  全部股票 KD 低檔（K<20）黃金交叉", gc & (B.lag(K, 1) < 20))
    print()


def part_trust_first():
    print("=== ⑤ 黃豐凱：股災後「投信先回頭買的」第一批漲，「投信賣、外資買的」第二批 — 大盤離高點 −10% 以上 ===")
    it5 = B.ma(nn(IT) * 1.0, 5) * 5
    it20p = B.lag(B.ma(nn(IT) * 1.0, 20) * 20, 5)
    fi5 = B.ma(nn(FI) * 1.0, 5) * 5
    deep = (B.M60H <= -0.10)[:, None]
    turn = (it5 > 0) & (it20p < 0)
    B.stat_stock("投信 5 天轉買（之前 20 天賣）", deep & turn)
    B.stat_stock("投信 5 天賣、外資 5 天買", deep & (it5 < 0) & (fi5 > 0))
    B.stat_stock("投信沒動作、外資 5 天買", deep & (np.abs(it5) < 1) & (fi5 > 0))
    B.stat_stock("  對照：投信、外資 5 天都賣", deep & (it5 < 0) & (fi5 < 0))
    print()


def part_bigvol():
    print("=== ⑥ 黃豐凱：大量 K 的低點是支撐，站上大量 K 的高點就安全 ===")
    big = V >= 2.5 * B.AV20
    bh = np.full((T, S), np.nan)
    bl = np.full((T, S), np.nan)
    age = np.full((T, S), 999)
    lh, ll, la = np.full(S, np.nan), np.full(S, np.nan), np.full(S, 999)
    for t in range(T):
        la = la + 1
        b = big[t]
        lh, ll, la = np.where(b, HI[t], lh), np.where(b, LO[t], ll), np.where(b, 0, la)
        bh[t], bl[t], age[t] = lh, ll, la
    recent = (age >= 1) & (age <= 20)
    cross_up = recent & (C > bh) & (B.lag(C, 1) <= B.lag(bh, 1))
    B.stat_stock("20 天內的大量 K，今天收盤站上它的高點", cross_up)
    B.stat_stock("  跌破 20 天內大量 K 的低點", recent & (C < bl) & (B.lag(C, 1) >= B.lag(bl, 1)))
    print()


def part_reclaim():
    print("=== ⑦ 維泰：跌深後率先反彈 20% 以上、站上月線的，拉回比較不會破前低（跌深＝離 120 天高點 −30% 以上）===")
    m20 = B.ma(C, 20)
    h120, l60 = B.rmax(C, 120), B.rmin(LO, 60)
    deep = C / h120 - 1 <= -0.20
    fell = B.rmin(C / h120 - 1, 60) <= -0.30
    up20 = C / l60 - 1 >= 0.20
    cross = (C > m20) & (B.lag(C, 1) <= B.lag(m20, 1))
    s = fell & up20 & cross
    B.stat_stock("跌深 30% 後反彈 20% 以上、站上月線", s)
    B.stat_stock("  同上，抱 60 天", s, R=B.R60, dedupe=60)
    s2 = fell & ~up20 & cross
    B.stat_stock("  對照：跌深後站上月線但反彈不到 20%", s2)
    B.stat_stock("  對照：跌深還在月線下", fell & (C < m20) & deep)
    # 拉回不易破前低：訊號後 20 天內最低價跌破 60 天低點的比例
    for nm, sg in (("反彈 20%＋站上月線", s), ("反彈不到 20%＋站上月線", s2)):
        brk, n = 0, 0
        for t, j in zip(*np.nonzero(sg & B.BASE_OK)):
            if t + 20 < T and not np.isnan(l60[t, j]):
                n += 1
                brk += np.nanmin(LO[t + 1:t + 21, j]) < l60[t, j]
        print("・%s：之後 20 天跌破前低的比例 %.0f%%（%d 次）" % (nm, brk * 100 / max(1, n), n))
    print()


def part_cht():
    print("=== ⑧ 博傑：外資賣中華電（避險股）＝外資轉偏多的訊號 ===")
    j = IX.get("2412")
    if j is None:
        print("沒有 2412")
        return
    f5 = np.array([np.nansum(FI[max(0, t - 4):t + 1, j]) for t in range(T)])
    weak = MC < ma1(MC, 60)
    p = B.rank_past(f5)
    hp = ~np.isnan(p)
    B.stat_mkt("大盤在季線下＋外資 5 天大賣中華電（一年來後 10%）", hp & weak & (p < 0.1), B.M20, hp & weak)
    B.stat_mkt("  大盤在季線下＋外資 5 天大買中華電（前 10%）", hp & weak & (p >= 0.9), B.M20, hp & weak)
    print()


def part_month():
    print("=== ⑨ 外資 12 月不大賣、可能有元月行情：0050 各月份表現（2014 起，每月第一天買、月底賣）＋外資每月買賣超 ===")
    mon = np.array([int(d[5:7]) for d in D])
    first = np.zeros(T, bool)
    first[1:] = mon[1:] != mon[:-1]
    out = []
    for m in range(1, 13):
        rs, fs = [], []
        for t in np.nonzero(first & (mon == m))[0]:
            e = t + 1
            while e < T and mon[e] == m:
                e += 1
            if e < T:
                rs.append(MC[e - 1] / MC[t - 1] - 1 if t else np.nan)
                fs.append(np.nansum(B.MKT_FI[t:e]))
        rs = np.array([x for x in rs if not np.isnan(x)])
        out.append("%d 月 %d 年：上漲 %d%%、平均 %+.1f%%、外資平均 %+.0f 萬張" % (m, len(rs), round((rs > 0).mean() * 100), rs.mean() * 100, np.mean(fs) / 1e4))
    print("\n".join("・" + x for x in out))
    print()


def part_vacuum():
    print("=== ⑩ 週日趴：上方「套牢量少」（過去 2 年在現價到 2 倍之間成交很少）比較容易漲 ===")
    res = {"low": [], "high": [], "all": []}
    for t in range(500, T - 21, 20):
        ok = B.BASE_OK[t] & ~np.isnan(B.R20[t])
        js = np.nonzero(ok)[0]
        if len(js) < 100:
            continue
        cc, vv = C[t - 499:t + 1, js], nn(V[t - 499:t + 1, js])
        now = C[t, js]
        above = ((cc > now) & (cc <= 2 * now)) * vv
        frac = above.sum(0) / np.maximum(vv.sum(0), 1)
        r = B.R20[t, js]
        q = np.quantile(frac, [0.2, 0.8])
        res["low"].append(np.mean(r[frac <= q[0]]))
        res["high"].append(np.mean(r[frac >= q[1]]))
        res["all"].append(np.mean(r))
    lo, hi, al = map(np.array, (res["low"], res["high"], res["all"]))
    print("每 20 天排一次、%d 期：上方套牢量最少的前 20%% 平均 %+.1f%%（贏全部 %d%% 的期數）、套牢量最多的 %+.1f%%、全部 %+.1f%%" % (
        len(lo), lo.mean() * 100, round((lo > al).mean() * 100), hi.mean() * 100, al.mean() * 100))
    print()


if __name__ == "__main__":
    B.header()
    for f in (part_yearline, part_fut_short, part_revhigh_count, part_fin_kd, part_trust_first, part_bigvol, part_reclaim, part_cht, part_month, part_vacuum):
        try:
            f()
        except Exception:
            import traceback
            traceback.print_exc()

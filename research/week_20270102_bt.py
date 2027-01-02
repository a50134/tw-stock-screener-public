"""
research/week_20270102_bt.py - 每週策略搜尋（2027-01-02）：三個沒測過的想法
資料：hist-data 2014 年起全市場含已下市；均量 500 張以上、非 ETF；每月 11 日後第一個交易日選股（營收已公布）、隔天開盤買、扣成本
①盤中／隔夜強弱（Ho 等 2023、成大 2024 論文）：隔夜＝開盤÷昨收、盤中＝收盤÷開盤；近 120 天累計，和「開高走低」天數比例
②營收驚喜（Chen & Yu 2022）：年增金額減過去 24 個月平均、除以標準差；論文說財報公布後就沒效，所以分財報前後看
③波動調整動能（TEJ）：近 21 天漲幅 ÷ 日報酬標準差
每個都取當月最高 10%／最低 10%，再搭配 F（營收創 12 個月新高＋年增 20%＋EPS 年增 20%＋月線上）
用法：python research/week_20270102_bt.py hist資料夾 [1|2|3]
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402

C, O, D, T, S = B.C, B.O, B.D, B.T, B.S
PART = sys.argv[2] if len(sys.argv) > 2 else "123"
DAYS = [t for t in range(1, T) if D[t][8:10] > "10" and (D[t - 1][8:10] <= "10" or D[t - 1][:7] != D[t][:7])]
F = K.f_rev & K.f_eps & (C > K.MA20)


def show(name, ev):
    for lab, f in (("現行賣法", lambda t, j: I.exit_sim(t, j, "half")), ("抱 20 天", lambda t, j: I.hold_ret(t, j, 20)), ("抱 60 天", lambda t, j: I.hold_ret(t, j, 60))):
        I.stat(name + " → " + lab, ev, f)
    x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
    print("　　抱 20 天比同一天全部股票多賺 %+.1f%%" % (np.nanmean(x) * 100), flush=True)


def top(x, hi=True, q=10):
    """每月選股日：可交易股票裡最高（低）q%"""
    ev = []
    for t in DAYS:
        m = B.BASE_OK[t] & np.isfinite(x[t])
        if m.sum() < 100:
            continue
        cut = np.percentile(x[t][m], 100 - q if hi else q)
        ev += [(t, j) for j in np.nonzero(m & ((x[t] >= cut) if hi else (x[t] <= cut)))[0]]
    return ev


def both(name, x):
    show(name + "最高 10%", top(x))
    show(name + "最低 10%", top(x, False))
    fh, fl = set(top(x, True, 50)), set(top(x, False, 50))
    fe = [(t, j) for t in DAYS for j in np.nonzero(F[t] & B.BASE_OK[t])[0]]
    show("F＋" + name + "高的一半", [e for e in fe if e in fh])
    show("F＋" + name + "低的一半", [e for e in fe if e in fl])


def rs(x, n):
    return K.rsum(np.nan_to_num(x), n)


def part1():
    pc = B.lag(C, 1)
    on, day = np.log(O / pc), np.log(C / O)
    on, day = np.where(np.abs(on) > 0.11, np.nan, on), np.where(np.abs(day) > 0.2, np.nan, day)
    print("\n=== ① 盤中／隔夜 ===")
    both("盤中累計漲幅（120 天）", rs(day, 120))
    both("隔夜累計漲幅（120 天）", rs(on, 120))
    both("開高走低天數（20 天）", rs(((on > 0) & (day < 0)).astype(float), 20))


def part2():
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ms, ix = sorted(rev), {c: i for i, c in enumerate(B.CODES)}
    R = np.full((len(ms), S), np.nan)
    for a, m in enumerate(ms):
        for c, v in rev[m].items():
            if c in ix and v:
                R[a, ix[c]] = v
    d = np.full_like(R, np.nan)
    d[12:] = R[12:] - R[:-12]
    sur = np.full((T, S), np.nan)
    for t in DAYS:
        y, mo = int(D[t][:4]), int(D[t][5:7])
        pm = "%d-%02d" % (y - (mo == 1), mo - 1 or 12)
        if pm not in ms:
            continue
        a = ms.index(pm)
        if a < 12 + 12:
            continue
        h = d[max(12, a - 24):a]
        ok = np.isfinite(h).sum(axis=0) >= 12
        sur[t] = np.where(ok, (d[a] - np.nanmean(h, axis=0)) / np.nanstd(h, axis=0), np.nan)
    print("\n=== ② 營收驚喜 ===")
    both("營收驚喜", sur)
    # 財報截止日 5/15、8/14、11/14、3/31：5、8、11、4 月選股日之後很快就有財報（財報前）；其餘月份已經公布（財報後）
    ev = top(sur)
    for lab, mm in (("財報快公布的月份（4、5、8、11 月）", (4, 5, 8, 11)), ("其他月份", (1, 2, 3, 6, 7, 9, 10, 12))):
        show("營收驚喜最高 10%・" + lab, [e for e in ev if int(D[e[0]][5:7]) in mm])
        show("F・" + lab, [(t, j) for t in DAYS if int(D[t][5:7]) in mm for j in np.nonzero(F[t] & B.BASE_OK[t])[0]])


def part3():
    r = C / B.lag(C, 1) - 1
    r = np.where(np.abs(r) > 0.11, np.nan, r)
    sd = np.sqrt(np.maximum(rs(r * r, 21) / 21 - (rs(r, 21) / 21) ** 2, 1e-8))
    print("\n=== ③ 波動調整動能 ===")
    both("波動調整動能（21 天）", rs(r, 21) / sd)
    fe = [(t, j) for t in DAYS for j in np.nonzero(F[t] & B.BASE_OK[t])[0]]
    show("F（基準，每月選一次）", fe)
    al = [(t, j) for t in DAYS for j in np.nonzero(B.BASE_OK[t])[0]]
    show("全部股票（基準，每月選一次）", [al[i] for i in sorted(np.random.default_rng(7).choice(len(al), 20000, replace=False))])


def part4():
    """F 在財報快公布的月份比較好：逐月、扣掉同一天全部股票、以「選股日」為單位重抽檢定（同一天的股票會一起漲跌，不能當成獨立的筆數）"""
    print("\n=== ④ F 逐月（現行賣法；差＝減同一天全部股票平均）===")
    per = []
    for t in DAYS:
        js = np.nonzero(F[t] & B.BASE_OK[t])[0]
        al = np.nonzero(B.BASE_OK[t])[0]
        if t >= T - 45 or len(js) < 3:
            continue
        a = np.array([I.exit_sim(t, j, "half") for j in al], float)
        b = np.array([I.exit_sim(t, j, "half") for j in js], float)
        b = b[np.isfinite(b)]
        a = a[np.isfinite(a)]
        per.append((int(D[t][5:7]), D[t][:4], b.mean(), a.mean(), (b > 0).mean(), (a > 0).mean(), len(b)))
    P = np.array([(m, int(y), b, a, w, v, n) for m, y, b, a, w, v, n in per], float)
    for m in range(1, 13):
        x = P[P[:, 0] == m]
        n = x[:, 6].sum()
        print("　%2d 月：%d 次 %d 筆、F 勝率 %.0f%%、平均 %+.1f%%；全部股票 %.0f%%、%+.1f%%；差 %+.1f%%（F 贏 %d/%d 年）" % (
            m, len(x), n, (x[:, 4] * x[:, 6]).sum() / n * 100, (x[:, 2] * x[:, 6]).sum() / n * 100, x[:, 5].mean() * 100, x[:, 3].mean() * 100, (x[:, 2] - x[:, 3]).mean() * 100, (x[:, 2] > x[:, 3]).sum(), len(x)))
    d = P[:, 2] - P[:, 3]
    for lab, mm in (("4、5、8、11 月", (4, 5, 8, 11)), ("5、8、11 月（財報截止前幾天）", (5, 8, 11))):
        k = np.isin(P[:, 0], mm)
        real = d[k].mean() - d[~k].mean()
        rng = np.random.default_rng(7)
        sim = np.array([(lambda q: d[q].mean() - d[~q].mean())(rng.permutation(k)) for _ in range(20000)])
        print("　%s：每次平均差 %+.1f%%，其他月份 %+.1f%%；隨機打散後有 %.1f%% 的機會出現一樣大的差距" % (lab, d[k].mean() * 100, d[~k].mean() * 100, (sim >= real).mean() * 100))
        for a, b in ((2014, 2020), (2021, 2026)):
            h = (P[:, 1] >= a) & (P[:, 1] <= b)
            print("　　%d～%d：%+.1f%% 對 %+.1f%%" % (a, b, d[k & h].mean() * 100, d[~k & h].mean() * 100))


if __name__ == "__main__":
    if PART == "123":
        B.header()
    for p in PART:
        {"1": part1, "2": part2, "3": part3, "4": part4}[p]()

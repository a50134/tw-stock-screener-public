"""
research/funnel3_bt.py - 基本面加嚴版本回測（2026-12-12 使用者要求「測基本面加嚴的版本」）
資料：hist-data 2014～2026 全市場含已下市（月營收 rev.json.gz、季財報 fin.json.gz：營收、毛利、營業利益、淨利、EPS）；均量 500 張以上；隔天開盤買；現行賣法
基準 F＝營收創 12 個月新高＋年增 20%＋最新一季 EPS 為正且年增 20%＋收盤在月線上（60%、+1.6%）
加嚴：營收年增門檻 30%／50%、連 3 個月年增 20%、年增加速、EPS 年增 50%、連 2／3 季 EPS 年增 20%、近四季 EPS 合計比前四季多 20%、
      毛利率比去年同季高、毛利率連 2 季改善、營益率比去年同季高、毛利率＋營益率同時改善、淨利年增 20%＋營業利益為正、各種組合
用法：python research/funnel3_bt.py hist資料夾
"""
import bisect
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

T, S, C, D = B.T, B.S, B.C, B.D
IX = {c: i for i, c in enumerate(B.CODES)}


def di(d):
    return bisect.bisect_left(D, d)


def ym_add(y, m, k):
    n = y * 12 + (m - 1) + k
    return n // 12, n % 12 + 1


def rev_mask(cond):
    """每個月 11 日起用最新一個月營收判斷；cond(特徵字典) → bool"""
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    months = sorted(rev)
    m = np.zeros((T, S), bool)
    starts = []
    for ym in months:
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = ym_add(y, mo, 1)
        t = di("%04d-%02d-11" % (ny, nm))
        starts.append(t if t < T else None)
    get = lambda y, mo, c: (rev.get("%04d-%02d" % (y, mo)) or {}).get(c)  # noqa: E731
    for k, ym in enumerate(months):
        t0 = starts[k]
        if t0 is None:
            continue
        t1 = next((s for s in starts[k + 1:] if s is not None), T)
        y, mo = int(ym[:4]), int(ym[5:])
        for c, v in rev[ym].items():
            j = IX.get(c)
            if j is None or not v:
                continue
            prev = [get(*ym_add(y, mo, -q), c) for q in range(1, 12)]
            ly = get(y - 1, mo, c)
            if None in prev or not ly or ly <= 0:
                continue
            yo = lambda q: (lambda a, b: a / b - 1 if a and b else None)(get(*ym_add(y, mo, -q), c), get(*ym_add(y - 1, mo, -q), c))  # noqa: E731
            f = {"v": v, "yoy": v / ly - 1, "hi12": v > max(prev), "hi6": v > max(prev[:5]), "y1": yo(1), "y2": yo(2)}
            if cond(f):
                m[t0:t1, j] = True
    return m


def fin_mask(cond):
    """每季財報公布日（Q1 5/16、Q2 8/15、Q3 11/15、Q4 隔年 3/31）起用最新一季判斷；cond(特徵字典) → bool"""
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    pub = {"Q1": "05-16", "Q2": "08-15", "Q3": "11-15"}
    m = np.zeros((T, S), bool)
    for c, qs in fin.items():
        j = IX.get(c)
        if j is None:
            continue

        def q(y, n, key):
            v = (qs.get("%d-Q%d" % (y, n)) or {}).get(key)
            return v

        def gm(y, n):
            r, g = q(y, n, "rev"), q(y, n, "gp")
            return g / r if r and g is not None and r > 0 else None

        def om(y, n):
            r, o = q(y, n, "rev"), q(y, n, "op")
            return o / r if r and o is not None and r > 0 else None

        ev = []
        for key in qs:
            y, n = int(key[:4]), int(key[6])
            d = "%04d-%s" % (y, pub["Q%d" % n]) if n < 4 else "%04d-03-31" % (y + 1)
            py, pn = (y, n - 1) if n > 1 else (y - 1, 4)
            ppy, ppn = (py, pn - 1) if pn > 1 else (py - 1, 4)
            e, ely = q(y, n, "eps"), q(y - 1, n, "eps")
            f = {"eps": e, "eps_ly": ely, "eps_p": q(py, pn, "eps"), "eps_p_ly": q(py - 1, pn, "eps"),
                 "eps_pp": q(ppy, ppn, "eps"), "eps_pp_ly": q(ppy - 1, ppn, "eps"),
                 "gm": gm(y, n), "gm_ly": gm(y - 1, n), "gm_p": gm(py, pn), "gm_pp": gm(ppy, ppn),
                 "om": om(y, n), "om_ly": om(y - 1, n), "op": q(y, n, "op"), "ni": q(y, n, "ni"), "ni_ly": q(y - 1, n, "ni")}
            def prevq(yy, nn, i):
                n2, y2 = nn - i, yy
                while n2 <= 0:
                    n2 += 4
                    y2 -= 1
                return y2, n2

            ttm = [q(*prevq(y, n, i), "eps") for i in range(4)]
            ttm_p = [q(*prevq(y - 1, n, i), "eps") for i in range(4)]
            f["ttm"] = sum(ttm) if None not in ttm else None
            f["ttm_ly"] = sum(ttm_p) if None not in ttm_p else None
            ev.append((d, cond(f)))
        ev.sort()
        for k, (d, ok) in enumerate(ev):
            if not ok:
                continue
            t0 = di(d)
            t1 = di(ev[k + 1][0]) if k + 1 < len(ev) else T
            if t0 < T:
                m[t0:t1, j] = True
    return m


def stat(name, mask):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, 10))
    I.stat(name, ev, lambda t, j: I.exit_sim(t, j, "half"))


def ok(a, b, r):
    """a 比 b 多 r 倍以上（都要是正的）"""
    return a is not None and b is not None and a > 0 and b > 0 and a >= b * (1 + r)


def main():
    B.header()
    up = C > K.MA20
    R = {"營收創高＋年增20%": rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.2),
         "營收創高＋年增30%": rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.3),
         "營收創高＋年增50%": rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.5),
         "營收創高＋連3個月年增20%": rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.2 and (f["y1"] or 0) >= 0.2 and (f["y2"] or 0) >= 0.2),
         "營收創高＋年增加速（本月>上月>前月）≥20%": rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.2 and f["y1"] is not None and f["y2"] is not None and f["yoy"] > f["y1"] > f["y2"])}
    E = {"EPS年增20%": fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.2)),
         "EPS年增50%": fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.5)),
         "連2季EPS年增20%": fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.2) and ok(f["eps_p"], f["eps_p_ly"], 0.2)),
         "連3季EPS年增20%": fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.2) and ok(f["eps_p"], f["eps_p_ly"], 0.2) and ok(f["eps_pp"], f["eps_pp_ly"], 0.2)),
         "近四季EPS合計比前四季多20%": fin_mask(lambda f: ok(f["ttm"], f["ttm_ly"], 0.2))}
    Q = {"毛利率比去年同季高": fin_mask(lambda f: f["gm"] is not None and f["gm_ly"] is not None and f["gm"] > f["gm_ly"]),
         "毛利率連2季改善": fin_mask(lambda f: None not in (f["gm"], f["gm_p"], f["gm_pp"]) and f["gm"] > f["gm_p"] > f["gm_pp"]),
         "營益率比去年同季高": fin_mask(lambda f: f["om"] is not None and f["om_ly"] is not None and f["om"] > f["om_ly"]),
         "毛利率＋營益率都比去年同季高": fin_mask(lambda f: None not in (f["gm"], f["gm_ly"], f["om"], f["om_ly"]) and f["gm"] > f["gm_ly"] and f["om"] > f["om_ly"]),
         "淨利年增20%＋營業利益為正": fin_mask(lambda f: ok(f["ni"], f["ni_ly"], 0.2) and (f["op"] or 0) > 0)}
    base = R["營收創高＋年增20%"] & E["EPS年增20%"] & up
    stat("基準 F（營收創高年增20%＋EPS年增20%＋站上月線）", base)
    print("=== 營收加嚴（EPS 條件不變）===")
    for nm, m in R.items():
        stat(nm + "＋EPS年增20%", m & E["EPS年增20%"] & up)
    print("=== EPS／獲利加嚴（營收條件不變）===")
    for nm, m in E.items():
        stat("營收創高年增20%＋" + nm, R["營收創高＋年增20%"] & m & up)
    print("=== 品質（毛利率、營益率、淨利）加在基準 F 上 ===")
    for nm, m in Q.items():
        stat("F＋" + nm, base & m)
    print("=== 組合 ===")
    stat("營收年增30%＋EPS年增50%", R["營收創高＋年增30%"] & E["EPS年增50%"] & up)
    stat("營收年增加速＋EPS年增20%＋毛利率＋營益率改善", R["營收創高＋年增加速（本月>上月>前月）≥20%"] & E["EPS年增20%"] & Q["毛利率＋營益率都比去年同季高"] & up)
    stat("營收連3個月年增20%＋連2季EPS年增20%", R["營收創高＋連3個月年增20%"] & E["連2季EPS年增20%"] & up)
    stat("營收年增30%＋近四季EPS多20%＋毛利率改善", R["營收創高＋年增30%"] & E["近四季EPS合計比前四季多20%"] & Q["毛利率比去年同季高"] & up)
    stat("營收年增30%＋EPS年增50%＋毛利率＋營益率改善", R["營收創高＋年增30%"] & E["EPS年增50%"] & Q["毛利率＋營益率都比去年同季高"] & up)


if __name__ == "__main__":
    main()

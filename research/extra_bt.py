"""
research/extra_bt.py - 借券、大盤融資維持率、季財報條件回測（2026-11-30；三種資料都補齊後）
資料：hist-data 分支 hist/（行情＋法人＋融資 2014 起含已下市；sbl_YYYY 借券賣出餘額、mkt_margin 上市融資金額 2014 起；fin.json.gz 季財報 FinMind 2013 起）
買法同 research/full_bt.py（隔天開盤買、均量 500 張以上、除權息跳空跳過、跟同一天全部股票比）
用法：python research/extra_bt.py hist資料夾
"""
import datetime as dt
import glob
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, V, MG, D, MC, YR = B.T, B.S, B.C, B.V, B.MG, B.D, B.MC, B.YR
IX = {c: i for i, c in enumerate(B.CODES)}
DIX = {d: i for i, d in enumerate(D)}


def load_sbl():
    X = np.full((T, S), np.nan, dtype=np.float32)
    for f in glob.glob(os.path.join(B.H, "sbl_*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            for d, rows in json.load(g).items():
                t = DIX.get(d)
                if t is None:
                    continue
                for c, v in rows.items():
                    j = IX.get(c)
                    if j is not None and v is not None:
                        X[t, j] = v
    return X


SB = load_sbl()
MK = json.load(open(os.path.join(B.H, "mkt_margin.json"), encoding="utf-8"))
SBT = np.array([(MK.get(d) or {}).get("sbl") or np.nan for d in D], dtype=float)  # 上市借券賣出餘額合計（張）
AMT = np.array([(MK.get(d) or {}).get("amt") or np.nan for d in D], dtype=float)  # 上市融資金額（仟元）
TWSE = np.array([(B.META["names"].get(c) or ["", ""])[1] == "上市" for c in B.CODES])


def part_sbl():
    print("=== ① 借券賣出餘額下降＝空單回補、軋空（錢線 11/27 陳龍）— 上市合計，2014 起 ===")
    has = ~np.isnan(SBT)
    print("・借券賣出餘額（上市）：%s 張（%s），一年前 %s 張" % ("{:,}".format(int(SBT[has][-1])), D[np.nonzero(has)[0][-1]], "{:,}".format(int(SBT[has][-250]))))
    hi60 = np.array([np.nanmax(SBT[max(0, t - 59):t + 1]) for t in range(T)])
    dd = SBT / hi60 - 1
    for x in (0.03, 0.05, 0.10):
        s = has & (dd <= -x)
        first = s & ~np.r_[False, s[:-1]]
        B.stat_mkt("借券餘額從 60 天高點下降 %d%% 以上（第一天）→ 20 天" % (x * 100), first, B.M20, has)
        B.stat_mkt("  同上 → 60 天", first, B.M60, has)
    c20 = SBT / B.lag(SBT[:, None], 20)[:, 0] - 1
    p = B.rank_past(c20)
    hp = ~np.isnan(p)
    B.stat_mkt("借券餘額 20 天減少最多（一年來後 10%）→ 20 天", hp & (p < 0.1), B.M20, hp)
    B.stat_mkt("借券餘額 20 天增加最多（前 10%）→ 20 天", hp & (p >= 0.9), B.M20, hp)
    weak = (B.M60H <= -0.10)
    B.stat_mkt("大盤離高點 −10% 以上＋借券餘額 20 天減少最多（後 20%）→ 20 天", hp & weak & (p < 0.2), B.M20, hp & weak)
    B.stat_mkt("  對照：大盤離高點 −10% 以上（全部）→ 20 天", hp & weak, B.M20, hp & weak)
    print("--- 個股：借券賣出餘額大減（空單回補）")
    sb10 = SB / B.lag(SB, 10) - 1
    big = B.lag(SB, 10) >= 2 * B.AV20  # 借券餘額至少是 2 天成交量，回補才有力道
    B.stat_stock("個股借券餘額 10 天減少 30% 以上（原本 ≥2 天量）", big & (sb10 <= -0.30))
    B.stat_stock("  同上＋股價站上月線", big & (sb10 <= -0.30) & (C > B.ma(C, 20)))
    B.stat_stock("  對照：個股借券餘額 10 天增加 30% 以上", big & (sb10 >= 0.30))
    print()


def part_maint():
    print("=== ② 大盤融資維持率掉到 120%／130%（斷頭完、籌碼乾淨）— 上市，2014 起；維持率≈融資餘額張數×收盤÷融資金額 ===")
    val = np.nansum(np.where(TWSE[None, :], np.nan_to_num(MG) * 1000 * np.nan_to_num(C), 0), axis=1)
    ratio = val / (AMT * 1000) * 100
    ok = ~np.isnan(ratio) & (AMT > 0)
    r = ratio[ok]
    print("・估算維持率：中位數 %.0f%%、最低 %.0f%%（%s）、最新 %.0f%%（%s）" % (
        np.median(r), r.min(), D[np.nonzero(ok)[0][np.argmin(r)]], ratio[ok][-1], D[np.nonzero(ok)[0][-1]]))
    for th in (150, 140, 130, 125, 120):
        s = ok & (ratio < th)
        B.stat_mkt("維持率 < %d%% → 20 天" % th, s, B.M20, ok)
        B.stat_mkt("  維持率 < %d%% → 60 天" % th, s, B.M60, ok)
    print()
    return ratio


def fin_events():
    """每季財報公布期限之後第一個交易日 → {t: {代號: 季度資料}}；Q1 5/15、Q2 8/14、Q3 11/14、Q4 隔年 3/31"""
    F = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    dead = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}
    ev = {}
    for y in range(2014, 2027):
        for q in (1, 2, 3, 4):
            m, d = dead[q]
            day = dt.date(y + (1 if q == 4 else 0), m, d) + dt.timedelta(days=1)
            t = next((i for i in range(T) if D[i] >= day.isoformat()), None)
            if t is not None:
                ev[t] = (y, q)
    return F, ev


def qv(F, c, y, q, k="eps"):
    x = (F.get(c) or {}).get("%d-Q%d" % (y, q))
    return None if not x else x.get(k)


def part_fin():
    print("=== ③ 季財報條件（公布期限隔天才判斷，2014 起；FinMind 2,146 檔有財報、8 檔沒有）===")
    F, ev = fin_events()
    m20 = B.ma(C, 20)
    h120, l60 = B.rmax(C, 120), B.rmin(B.LO, 60)
    fell = B.rmin(C / h120 - 1, 60) <= -0.30
    up20 = C / l60 - 1 >= 0.20
    rules = {
        "前三季 EPS 合計超越去年全年（11 月中判斷）": lambda c, y, q: q == 3 and None not in [qv(F, c, y, k) for k in (1, 2, 3)] + [qv(F, c, y - 1, k) for k in (1, 2, 3, 4)]
        and sum(qv(F, c, y, k) for k in (1, 2, 3)) > sum(qv(F, c, y - 1, k) for k in (1, 2, 3, 4)) > 0,
        "單季 EPS 年增 20% 以上、連 2 季": lambda c, y, q: all(
            (lambda a, b: a is not None and b is not None and b > 0 and a >= b * 1.2)(qv(F, c, *yq), qv(F, c, yq[0] - 1, yq[1]))
            for yq in ((y, q), (y if q > 1 else y - 1, q - 1 if q > 1 else 4))),
        "毛利率連 3 季上升": lambda c, y, q: (lambda g: None not in g and g[0] < g[1] < g[2])(
            [(lambda gp, rv: gp / rv if gp is not None and rv else None)(qv(F, c, yy, qq, "gp"), qv(F, c, yy, qq, "rev"))
             for yy, qq in [((y * 4 + q - 1 - k) // 4, (y * 4 + q - 1 - k) % 4 + 1) for k in (2, 1, 0)]]),
        "單季 EPS 創 8 季新高且 > 0": lambda c, y, q: (lambda e: None not in e and e[-1] > 0 and e[-1] >= max(e))(
            [qv(F, c, (y * 4 + q - 1 - k) // 4, (y * 4 + q - 1 - k) % 4 + 1) for k in range(7, -1, -1)]),
    }
    for nm, rule in rules.items():
        sig = np.zeros((T, S), bool)
        for t, (y, q) in ev.items():
            for c, j in IX.items():
                if c in F and B.BASE_OK[t, j]:
                    try:
                        if rule(c, y, q):
                            sig[t, j] = True
                    except (TypeError, ZeroDivisionError):
                        pass
        B.stat_stock(nm, sig)
        B.stat_stock("  ＋站上月線", sig & (C > m20))
        B.stat_stock("  同上，抱 60 天", sig & (C > m20), R=B.R60, dedupe=60)
        if nm.startswith("前三季"):
            # 維泰：跌深反彈 20% 站上月線＋前三季賺贏去年全年（之後 60 天內任一天出現都算）
            good = np.zeros((T, S), bool)
            for t in np.nonzero(sig.any(1))[0]:
                good[t:min(T, t + 90)] |= sig[t][None, :]
            cross = (C > m20) & (B.lag(C, 1) <= B.lag(m20, 1))
            B.stat_stock("  ＋跌深 30% 後反彈 20%、站上月線（理財 11/27 維泰）", good & fell & up20 & cross)
    print()


if __name__ == "__main__":
    B.header()
    for f in (part_sbl, part_maint, part_fin):
        try:
            f()
        except Exception:
            import traceback
            traceback.print_exc()

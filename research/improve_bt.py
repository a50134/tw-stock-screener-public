"""
research/improve_bt.py - 怎麼提高勝率（2026-12-02 使用者：「想辦法提高勝率和準確度」）
起因：自動模擬（autosim）10/15 起 159 筆只有 26% 賺錢，117 筆是碰停損出場，大多在大盤急跌時買進
用 10 年全市場資料（hist-data，2014 起含已下市）測兩件事：
  A. 出場方法：固定停損＋目標、ATR 停損、跌破月線出場、抱滿固定天數
  B. 大盤濾網：大盤（0050）在季線／月線上才買、期貨外資沒大減碼才買
訊號用已驗證有效的兩個：營收創 12 個月新高＋年增 20%＋站上月線（月營收公布後）、s28 帳上賺錢股（CGO 前 10 名）；另外附「全部股票」當對照
買法：隔天開盤買；同一檔 20 天內只算一次；扣手續費＋證交稅 0.585%
用法：python research/improve_bt.py hist資料夾
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V, D = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.D
COST = 0.00585
MA20, MA60 = B.ma(C, 20), B.ma(C, 60)
PREV = B.lag(C, 1)
TR = np.fmax(HI - LO, np.fmax(np.abs(HI - PREV), np.abs(LO - PREV)))
ATR = B.ma(TR, 14)
M60 = B.ma(B.MC[:, None], 60)[:, 0]
M20 = B.ma(B.MC[:, None], 20)[:, 0]


def signals():
    out = {}
    # s28：CGO≥20%、離 60 日高點 5% 內、CGO 前 10 名
    pv = np.vstack([np.zeros((1, S)), np.cumsum(B.nn(C) * B.nn(V), axis=0)])
    vv = np.vstack([np.zeros((1, S)), np.cumsum(B.nn(V), axis=0)])
    rp = np.full((T, S), np.nan)
    rp[250:] = (pv[251:] - pv[1:-250]) / np.maximum(vv[251:] - vv[1:-250], 1)
    cgo = C / rp - 1
    base = (cgo >= 0.2) & (C >= B.rmax(C, 60) * 0.95) & B.BASE_OK
    s = np.zeros((T, S), bool)
    for t in range(T):
        js = np.nonzero(base[t])[0]
        if len(js):
            s[t, js[np.argsort(-cgo[t, js])[:10]]] = True
    out["帳上賺錢股 s28"] = s
    # 營收創 12 個月新高＋年增 20%＋站上月線（營收月份下個月 11 日判斷）
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    s = np.zeros((T, S), bool)
    for ym in sorted(rev):
        y, m = int(ym[:4]), int(ym[5:])
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        t = next((i for i, d in enumerate(D) if d >= "%04d-%02d-11" % (ny, nm)), None)
        if t is None:
            continue
        for c, v in rev[ym].items():
            j = ix.get(c)
            if j is None or v is None or not B.BASE_OK[t, j] or not (C[t, j] > MA20[t, j]):
                continue
            prev = [(rev.get("%04d-%02d" % ((y * 12 + m - 1 - k) // 12, (y * 12 + m - 1 - k) % 12 + 1)) or {}).get(c) for k in range(1, 12)]
            ly = (rev.get("%04d-%02d" % (y - 1, m)) or {}).get(c)
            if None in prev or not ly or ly <= 0:
                continue
            if v > max(prev) and v / ly - 1 >= 0.2:
                s[t, j] = True
    out["營收創新高＋年增 20%＋月線上"] = s
    out["全部股票（對照）"] = B.BASE_OK.copy()
    return out


def events(sig, every=1):
    ev, last = [], np.full(S, -10 ** 9)
    for t in range(0, T - 2, every):
        for j in np.nonzero(sig[t])[0]:
            if t - last[j] >= 20:
                last[j] = t
                ev.append((t, j))
    return ev


def run_exit(t, j, rule):
    """回傳報酬（扣成本）或 None"""
    e = t + 1
    if e >= T or not (O[e, j] > 0):
        return None
    buy = O[e, j]
    kind, a, b, n = rule
    stop = buy * (1 - a) if kind == "pct" else buy - a * ATR[t, j] if kind == "atr" else None
    tgt = buy * (1 + b) if b else None
    for k in range(e, min(T, e + n)):
        if k > e and B.JUMP[k, j]:  # 除權息、減資跳空：用前一天收盤結算
            return C[k - 1, j] / buy - 1 - COST
        if k > e and stop is not None and C[k - 1, j] < stop:  # 收盤跌破停損，隔天開盤賣
            return (O[k, j] or C[k - 1, j]) / buy - 1 - COST
        if k > e and kind == "ma20" and C[k - 1, j] < MA20[k - 1, j]:
            return (O[k, j] or C[k - 1, j]) / buy - 1 - COST
        if tgt and HI[k, j] >= tgt:
            return max(O[k, j] if k > e else tgt, tgt) / buy - 1 - COST
    k = min(T - 1, e + n - 1)
    if e + n - 1 > T - 1:
        return None
    return C[k, j] / buy - 1 - COST if C[k, j] > 0 else None


RULES = [
    ("抱 20 天（不停損）", ("none", 0, 0, 20)),
    ("停損 8%＋目標 15%（20 天）", ("pct", 0.08, 0.15, 20)),
    ("停損 8%＋目標 25%（20 天）", ("pct", 0.08, 0.25, 20)),
    ("停損 5%＋目標 15%（20 天）", ("pct", 0.05, 0.15, 20)),
    ("停損 12%＋目標 20%（20 天）", ("pct", 0.12, 0.20, 20)),
    ("停損 2 倍 ATR＋目標 20%（20 天）", ("atr", 2.0, 0.20, 20)),
    ("跌破月線出場（最多 60 天）", ("ma20", 0, 0, 60)),
    ("停損 8%＋目標 25%（60 天）", ("pct", 0.08, 0.25, 60)),
    ("抱 60 天（不停損）", ("none", 0, 0, 60)),
]


def summ(rs, yrs):
    rs = np.array([x for x in rs if x is not None and not np.isnan(x)])
    if not len(rs):
        return "0 筆"
    by = {}
    for r, y in zip(rs, yrs):
        by.setdefault(y, []).append(r)
    good = sum(1 for v in by.values() if np.mean(v) > 0)
    return "%d 筆：勝率 %d%%、平均 %+.1f%%、中位數 %+.1f%%、最差 %.0f%%；%d 年裡 %d 年平均賺錢" % (
        len(rs), round((rs > 0).mean() * 100), rs.mean() * 100, np.median(rs) * 100, rs.min() * 100, len(by), good)


def main():
    B.header()
    sigs = signals()
    fd5 = B.TXF - B.lag(B.TXF[:, None], 5)[:, 0]
    fp = B.rank_past(fd5)
    filters = {
        "不濾": np.ones(T, bool),
        "0050 在季線上": B.MC > M60,
        "0050 在月線上": B.MC > M20,
        "0050 在月線和季線上": (B.MC > M20) & (B.MC > M60),
        "期貨外資沒大減碼（5 天變化不在一年來後 30%）": ~(fp < 0.3),
        "0050 季線上＋外資沒大減碼": (B.MC > M60) & ~(fp < 0.3),
    }
    for nm, sig in sigs.items():
        every = 5 if nm.startswith("全部") else 1
        ev = events(sig, every)
        if nm.startswith("全部"):
            ev = ev[::7]  # 對照組抽樣
        print("=== %s（%d 次訊號）===" % (nm, len(ev)))
        print("--- A. 出場方法（不加大盤濾網）")
        for rn, rule in RULES:
            rs = [run_exit(t, j, rule) for t, j in ev]
            print("・%s：%s" % (rn, summ(rs, [YR(t) for (t, j), r in zip(ev, rs) if r is not None and not np.isnan(r)])))
        print("--- B. 大盤濾網（出場：停損 8%＋目標 15%、20 天，跟現在的報告差不多）")
        for fn, f in filters.items():
            sub = [(t, j) for t, j in ev if f[t]]
            rs = [run_exit(t, j, RULES[1][1]) for t, j in sub]
            print("・%s：%s" % (fn, summ(rs, [YR(t) for (t, j), r in zip(sub, rs) if r is not None and not np.isnan(r)])))
        print()


def YR(t):
    return int(D[t][:4])


if __name__ == "__main__":
    main()

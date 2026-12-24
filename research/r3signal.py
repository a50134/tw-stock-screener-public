"""
research/r3signal.py - 每晚「營收連 3 個月成長」參考名單（2026-12-24 使用者選「本益比便宜停損15%」）
條件（全部要符合，回測 research/rev3_val2.py）：
  ① 最新 3 個月營收都比去年同月多 10% 以上 ② 最新 3 個月營收一個月比一個月多（本月＞上月＞前月＞再前一月）
  ③ 最新一季營益率為正、比去年同季高 ④ 收盤在近 60 天最高價 5% 以內 ⑤ 0050 收盤在月線上
  ⑥ 本益比（收盤 ÷ 已公布近四季 EPS）比這檔自己過去 2 年本益比的中位數低 ⑦ 20 日均量 500 張以上、非 ETF
回測（hist-data 2015～2026 全市場含已下市、扣成本）：520 筆、勝率 70%（2015～2020 72%、2021～2026 68%）、每筆平均 +6.3%；
  平常抱 0050、訊號才拿 10% 買，年化 +21.5%（一直抱 0050 +15.1%）
賣法：隔天開盤買（開盤比今天收盤高 3% 以上不追）；停損 15%（收盤跌破，隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；
  從最高收盤回落 15% 賣；最多抱 90 個交易日
只當參考名單（不列可買），輸出純文字給 send_report.py --discord-only；名單存進 R3TRACK 追蹤真實結果
用法：python research/r3signal.py hist資料夾 > 檔案
"""
import bisect
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fsignal as FS  # noqa: E402

B, FB = FS.B, FS.FB
T, S, C, D, CODES = B.T, B.S, B.C, B.D, B.CODES
IX = {c: i for i, c in enumerate(CODES)}
TRACK = os.environ.get("R3TRACK", "r3track.json")
STOP = 0.15
NOTE = ("回測 10 年 520 筆、勝率 70%、每筆平均 +6.3%；平常抱 0050、訊號才拿 10% 買，年化 +21.5%（一直抱 0050 +15.1%）。"
        "只當參考名單、不列可買，主要資金放 0050，要試只用小錢。")


def ym_add(y, m, k):
    n = y * 12 + (m - 1) + k
    return n // 12, n % 12 + 1


def rev_mask():
    """①＋②：每月 11 日起用最新一個月營收判斷（跟 research/rev3_bt.py 一樣）。回傳 (mask, {(月, 代號): 3 個月年增})"""
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    get = lambda y, mo, c: (rev.get("%04d-%02d" % (y, mo)) or {}).get(c)  # noqa: E731
    m = np.zeros((T, S), bool)
    info = {}
    months = sorted(rev)
    starts = []
    for ym in months:
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = ym_add(y, mo, 1)
        t = bisect.bisect_left(D, "%04d-%02d-11" % (ny, nm))
        starts.append(t if t < T else None)
    for k, ym in enumerate(months):
        t0 = starts[k]
        if t0 is None:
            continue
        t1 = next((s for s in starts[k + 1:] if s is not None), T)
        y, mo = int(ym[:4]), int(ym[5:])
        for c, v in rev[ym].items():
            j = IX.get(c)
            if j is None or not v or v <= 0:
                continue
            yo = []
            for q in range(3):
                a, b = get(*ym_add(y, mo, -q), c), get(*ym_add(y - 1, mo, -q), c)
                yo.append(a / b - 1 if a and b and a > 0 and b > 0 else None)
            if None in yo or min(yo) <= 0.10:
                continue
            p = [get(*ym_add(y, mo, -q), c) for q in range(1, 4)]
            if None in p or not (v > p[0] > p[1] > p[2]):
                continue
            m[t0:t1, j] = True
            info[(t0, j)] = (ym, yo)
    return m, info


def eps4():
    """每天：已公布的最近 4 季 EPS 合計（Q1 5/15、Q2 8/14、Q3 11/14、Q4 隔年 3/31 起用，跟 crash.qpub 一樣）"""
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    qs = sorted({q for v in fin.values() for q in v})
    qi = {q: k for k, q in enumerate(qs)}
    E = np.full((len(qs), S), np.nan)
    for c, d in fin.items():
        j = IX.get(c)
        if j is None:
            continue
        for q, v in d.items():
            if v.get("eps") is not None:
                E[qi[q], j] = v["eps"]
    pub = []
    for q in qs:
        y, n = int(q[:4]), int(q[-1])
        pub.append({1: "%d-05-15" % y, 2: "%d-08-14" % y, 3: "%d-11-14" % y, 4: "%d-03-31" % (y + 1)}[n])
    out = np.full((T, S), np.nan)
    k = -1
    for t, d in enumerate(D):
        while k + 1 < len(qs) and pub[k + 1] <= d:
            k += 1
        if k >= 3:
            out[t] = E[k - 3:k + 1].sum(axis=0)
    return out


def masks(days):
    """回傳 {t: 符合的 j 清單}，以及每天的本益比資料（只算 days 這幾天）"""
    R, info = rev_mask()
    OPM = FB.fin_mask(lambda f: f["om"] is not None and f["om_ly"] is not None and f["om"] > f["om_ly"] and f["om"] > 0)
    E4 = eps4()
    with np.errstate(invalid="ignore", divide="ignore"):
        PE = np.where(E4 > 0, C / E4, np.nan)
        HI60 = B.rmax(B.HI, 60)
        mc20 = np.array([np.nanmean(B.MC[max(0, t - 19):t + 1]) if t >= 19 else np.nan for t in range(T)])
    out, pe = {}, {}
    # 自己過去 2 年本益比中位數：跟回測一樣，每 20 個交易日（第 250 天起、t%20==0）重算一次、之後沿用
    for t in days:
        u = t - t % 20
        with np.errstate(invalid="ignore"):
            med = np.nanmedian(PE[max(0, u - 500):u:5], axis=0) if u >= 260 else np.full(S, np.nan)
            ok = B.BASE_OK[t] & ~np.isnan(C[t]) & R[t] & OPM[t] & (C[t] >= HI60[t] * 0.95) & (PE[t] < med) & bool(B.MC[t] > mc20[t])
        out[t] = [int(j) for j in np.nonzero(ok)[0]]
        pe[t] = (PE[t], med)
    return out, pe, R, info


def last_rev(R, info, t, j):
    """這天用的是哪個月營收、3 個月年增（最近一個生效的月份）"""
    best = None
    for (t0, jj), v in info.items():
        if jj == j and t0 <= t and (best is None or t0 > best[0]):
            best = (t0, v)
    return best[1] if best and R[t, j] else None


def main():
    t = T - 1
    if os.environ.get("R3DAY"):  # 測試用：指定資料日（預設最新一天）
        t = bisect.bisect_right(D, os.environ["R3DAY"]) - 1
    d = D[t]
    names = json.load(open(os.path.join(B.H, "meta.json"), encoding="utf-8"))["names"]
    days = list(range(max(0, t - 10), t + 1))
    hits, pe, R, info = masks(days)
    cand = hits[t]
    recent = {j for u in days[:-1] for j in hits[u]}  # 前 10 個交易日已經出現過的
    mc20 = np.nanmean(B.MC[t - 19:t + 1])
    L = ["📌 營收連 3 個月成長參考名單｜資料日 %s" % d,
         "條件：近 3 個月營收都年增 10% 以上、而且一個月比一個月多＋最新一季營益率比去年同季高＋離 60 天高點 5% 內＋本益比比自己過去 2 年便宜＋0050 在月線上＋均量 500 張以上",
         "（" + NOTE + "）"]
    J = {"date": d, "n": len(cand), "items": [], "dropped": [], "warn": []}
    if not B.MC[t] > mc20:
        L.append("⚪ 今天 0050 收在月線下（%.2f／月線 %.2f），照回測規則不出名單。" % (B.MC[t], mc20))
    bad, miss = FS.risk_lists()
    ind = FS.industries() if cand else {}
    kept = [j for j in cand if CODES[j] not in bad]
    dropped = [(CODES[j], bad[CODES[j]]) for j in cand if CODES[j] in bad]
    if dropped:
        L.append("已排除處置／注意股：" + "、".join("%s %s（%s）" % (c, (names.get(c) or ["?"])[0], k) for c, k in dropped))
        J["dropped"] = [{"code": c, "name": (names.get(c) or ["?"])[0], "why": k} for c, k in dropped]
    if miss:
        L.append("⚠️ 這些風險名單這次沒抓到（沒查到，不代表沒事）：" + "、".join(miss))
        J["warn"].append("風險名單沒抓到：" + "、".join(miss))
    if kept:
        L.append("符合的共 %d 檔（🆕＝前 10 個交易日沒出現過，回測就是算這種新訊號）：" % len(kept))
        for j in sorted(kept, key=lambda j: (j in recent, pe[t][0][j] / pe[t][1][j])):
            c = CODES[j]
            px = C[t, j]
            rv = last_rev(R, info, t, j)
            yo = "／".join("%+.0f%%" % (x * 100) for x in reversed(rv[1])) if rv else "—"
            p, med = pe[t][0][j], pe[t][1][j]
            new = j not in recent
            J["items"].append({"code": c, "name": (names.get(c) or ["?"])[0], "ind": FS.IND_NAME.get(ind.get(c, ""), ""), "close": round(float(px), 2),
                               "new": new, "rev_month": rv[0] if rv else None, "yoy3": [round(x * 100) for x in reversed(rv[1])] if rv else None,
                               "pe": round(float(p), 1), "pe_med": round(float(med), 1), "stop": round(float(px * (1 - STOP)), 2), "half": round(float(px * 1.10), 2)})
            L.append("・%s%s %s（%s）收 %.2f｜近 3 個月營收年增 %s（到 %s）｜本益比 %.1f（自己 2 年中位數 %.1f）｜停損約 %.2f、漲到約 %.2f 先賣一半" % (
                "🆕 " if new else "", c, (names.get(c) or ["?"])[0], FS.IND_NAME.get(ind.get(c, ""), "產業?"), px, yo, rv[0] if rv else "?", p, med,
                px * (1 - STOP), px * 1.10))
    elif B.MC[t] > mc20:
        L.append("今晚沒有股票符合。")
    L.append("賣法：隔天開盤買（開盤比今天收盤高 3% 以上不追）；停損 15%（收盤跌破，隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；從最高收盤回落 15% 賣；最多抱 90 個交易日。")
    L.append("提醒：新聞、重大訊息沒有歷史資料可以回測，下單前自己看一下有沒有壞消息（有就不買）。")
    try:
        tr = json.load(open(TRACK, encoding="utf-8")) if os.path.exists(TRACK) else {"picks": []}
        new_codes = [CODES[j] for j in kept if j not in recent]
        if not any(x["d"] == d for x in tr["picks"]):
            tr["picks"].append({"d": d, "codes": new_codes})
        json.dump(tr, open(TRACK, "w", encoding="utf-8"), ensure_ascii=False)
        di = {x: i for i, x in enumerate(D)}
        res = []
        for pk in tr["picks"]:
            t0 = di.get(pk["d"])
            for c in pk["codes"] if t0 is not None else []:
                if c in IX:
                    r = FS.track_sim(IX[c], t0, stop=STOP)
                    if r:
                        res.append(r)
        if res:
            done = [x[0] for x in res if x[2]]
            run = [x[0] for x in res if not x[2]]
            s = "📈 績效追蹤（只算 🆕 新訊號，是上線後的真實結果）：已出場 %d 筆" % len(done)
            if done:
                s += "（勝率 %d%%、平均 %+.1f%%）" % (round(sum(1 for x in done if x > 0) / len(done) * 100), sum(done) / len(done) * 100)
            s += "；進行中 %d 筆" % len(run)
            if run:
                s += "（帳面平均 %+.1f%%、賺的 %d 筆）" % (sum(run) / len(run) * 100, sum(1 for x in run if x > 0))
            L.append(s)
            J["track"] = s
    except Exception as e:
        print("績效追蹤失敗：", e, file=sys.stderr)
    try:
        json.dump(J, open(os.environ.get("R3JSON", "r3signal.json"), "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("輸出 JSON 失敗：", e, file=sys.stderr)
    print("\n".join(L))


if __name__ == "__main__":
    main()

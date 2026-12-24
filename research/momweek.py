"""
research/momweek.py - 每週強勢股動能名單（2026-12-24 使用者：強勢股動能版，挑勝率較強的策略，每週至少三支、勝率要高）
條件（全部要符合，回測 research/weekly_mom_bt.py）：
  ① F 營收獲利訊號：月營收創 12 個月新高且年增 20%＋最新一季 EPS 為正且年增 20%＋收盤在月線上
  ② 近 120 個交易日漲幅贏 0050
  ③ 中小型：60 日平均成交金額排在前 300 名以外（仍要 20 日均量 500 張以上、非 ETF）
  ④ 獲利主要來自本業（2026-12-24 使用者加）：最新一季營業利益 > 0 且占稅前淨利過半
     （歷史資料沒有稅前淨利，用稅後淨利 ÷0.8 估，即 營業利益 ≥ 稅後淨利×0.625）
名單＝這一週任一天收盤符合；🆕＝前兩週沒列過。下週第一個交易日開盤買（比上週最後收盤高 3% 以上不追）
回測 research/weekly_core_bt.py（2015～2026 全市場含已下市、扣成本、只算 🆕、每週取前 5 支、停損 15%）：870 筆、勝率 72%（2015～2020 75%、2021～2026 70%）、
  每筆 +5.6%、賠的時候平均 -14%、最慘 -30%；平常抱 0050、訊號才拿 10% 買，年化 +29%（一直抱 0050 +15.1%）
用法：python research/momweek.py hist資料夾 > 檔案（MWDAY=YYYY-MM-DD 指定資料日，測試用）
"""
import bisect
import datetime as dt
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r3signal as R3S  # noqa: E402

FS = R3S.FS
B, K = FS.B, FS.K
T, S, C, D, CODES = B.T, B.S, B.C, B.D, B.CODES
CF = B.ffill(C)
MC = B.ffill(B.MC[:, None])[:, 0]
STOP, TOPN, BIG = 0.15, 5, 300
START = "2026-12-21"  # 上線第一週，績效追蹤從這週算

CORE_RATIO = 0.625  # 營業利益 ≥ 稅後淨利×0.625 ≈ 占稅前淨利過半


def core_mask(ratio=CORE_RATIO, quarters=1):
    """最近 quarters 季合計：營業利益 > 0 且 ≥ ratio × 稅後淨利（生效日期跟 F 的 EPS 條件同一套）"""
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    pub = {1: "05-16", 2: "08-15", 3: "11-15"}
    ix = {c: i for i, c in enumerate(CODES)}
    m = np.zeros((T, S), bool)
    for c, qs in fin.items():
        j = ix.get(c)
        if j is None:
            continue
        ev = []
        for key in qs:
            y, n = int(key[:4]), int(key[6])
            d = "%04d-%s" % (y, pub[n]) if n < 4 else "%04d-03-31" % (y + 1)
            vals = []
            for i in range(quarters):
                yy, nn = y, n - i
                while nn <= 0:
                    yy, nn = yy - 1, nn + 4
                v = qs.get("%d-Q%d" % (yy, nn)) or {}
                vals.append((v.get("op"), v.get("ni")))
            good = all(o is not None and p is not None for o, p in vals)
            if good:
                op, ni = sum(o for o, _ in vals), sum(p for _, p in vals)
                good = op > 0 and op >= ratio * ni
            ev.append((d, good))
        ev.sort()
        for k, (d, good) in enumerate(ev):
            if good:
                t1 = bisect.bisect_left(D, ev[k + 1][0]) if k + 1 < len(ev) else T
                m[bisect.bisect_left(D, d):t1, j] = True
    return m


F = K.f_rev & K.f_eps & (C > K.MA20) & core_mask()
TV60 = B.ma(np.where((C > 0) & (B.V > 0), C * B.V, 0.0), 60)


def excess(t, n=120):
    """近 n 個交易日漲幅減 0050 漲幅"""
    with np.errstate(invalid="ignore", divide="ignore"):
        return (CF[t] / CF[t - n] - 1) - (MC[t] / MC[t - n] - 1)


def day_hits(t):
    v = np.where(B.BASE_OK[t], TV60[t], np.nan)
    idx = np.nonzero(~np.isnan(v))[0]
    big = np.zeros(S, bool)
    big[idx[np.argsort(-v[idx])][:BIG]] = True
    with np.errstate(invalid="ignore"):
        m = F[t] & B.BASE_OK[t] & ~np.isnan(C[t]) & (excess(t) > 0) & ~big
    return {int(j) for j in np.nonzero(m)[0]}


def week_of(t):
    return dt.date.fromisoformat(D[t]).isocalendar()[:2]


def weeks_upto(t):
    out = {}
    for u in range(260, t + 1):
        out.setdefault(week_of(u), []).append(u)
    return [out[k] for k in sorted(out)]


def week_hits(days):
    """{j: 這週最後一次符合的那天}"""
    out = {}
    for u in days:
        for j in day_hits(u):
            out[j] = u
    return out


def picks(t):
    """回傳 (本週天數, 本週名單 {j: 最後符合日}, 新的 j 清單（依贏 0050 幅度排序）, 仍符合的 j 清單)"""
    W = weeks_upto(t)
    cur = week_hits(W[-1])
    seen = set(week_hits(W[-2])) | set(week_hits(W[-3]))
    ex = excess(t)
    order = sorted(cur, key=lambda j: -ex[j])
    return W[-1], cur, [j for j in order if j not in seen], [j for j in order if j in seen]


def track(t):
    """上線後的真實結果：START 起每週的 🆕（前 5 支），照賣法模擬"""
    res = []
    for days in weeks_upto(t):
        u = days[-1]
        if D[days[0]] < START or u >= T - 1:
            continue
        W = weeks_upto(u)
        seen = set(week_hits(W[-2])) | set(week_hits(W[-3]))
        ex = excess(u)
        new = sorted((j for j in week_hits(days) if j not in seen), key=lambda j: -ex[j])[:TOPN]
        for j in new:
            if B.O[u + 1, j] > 0 and B.O[u + 1, j] / CF[u, j] - 1 < 0.03:
                r = FS.track_sim(j, u, stop=STOP)
                if r:
                    res.append(r)
    return res


def main():
    t = T - 1
    if os.environ.get("MWDAY"):
        t = bisect.bisect_right(D, os.environ["MWDAY"]) - 1
    names = json.load(open(os.path.join(B.H, "meta.json"), encoding="utf-8"))["names"]
    days, cur, new, old = picks(t)
    bad, miss = FS.risk_lists()
    ind = FS.industries() if cur else {}
    dropped = [j for j in new + old if CODES[j] in bad]
    new = [j for j in new if CODES[j] not in bad]
    old = [j for j in old if CODES[j] not in bad]
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    E4 = R3S.eps4()
    ex = excess(t)

    def nm(j):
        return "%s %s" % (CODES[j], (names.get(CODES[j]) or ["?"])[0])

    def yoy(j):
        for ym in sorted(rev, reverse=True)[:2]:
            a = rev[ym].get(CODES[j])
            b = (rev.get("%d-%s" % (int(ym[:4]) - 1, ym[5:])) or {}).get(CODES[j])
            if a and b and b > 0:
                return "%d 月營收年增 %+.0f%%" % (int(ym[5:]), (a / b - 1) * 100)
        return "月營收年增 —"

    def wk(j):
        return (CF[t, j] / CF[days[0] - 1, j] - 1) * 100

    L = ["📈 強勢股週名單｜%s～%s" % (D[days[0]][5:], D[t][5:]),
         "回測勝率 72%｜賠時平均 -14%",
         "買：下週開盤，超過不追價就不買",
         "賣：停損 15%；+10% 賣一半，剩下回落 15% 賣；最多 90 個交易日"]
    if MC[t] / MC[t - 5] - 1 <= -0.06:
        L.append("⚠️ 大盤急跌，金額減半")
    if miss:
        L.append("⚠️ 沒抓到：" + "、".join(miss) + "，下單前自己查")
    L += ["", "🆕 本週新上榜 %d 支" % len(new)]
    for i, j in enumerate(new[:TOPN], 1):
        px = CF[t, j]
        e = E4[t, j]
        L += ["",
              "**%d. %s**" % (i, nm(j)),
              "收 %.2f（週 %+.1f%%）｜半年贏大盤 %.0f%%" % (px, wk(j), ex[j] * 100),
              "%s｜本益比 %s" % (yoy(j).replace("月營收年增", "月營收"), "%.1f" % (px / e) if e > 0 else "—"),
              "不追價 %.2f｜停損 %.2f｜賣半 %.2f" % (px * 1.03, px * (1 - STOP), px * 1.10)]
    if new[TOPN:]:
        L += ["", "其他新上榜：" + "、".join(nm(j) for j in new[TOPN:])]
    if old:
        L += ["", "🔁 續留榜 %d 支（回測勝率約 63%%）" % len(old)]
        L += ["｜".join(nm(j) for j in old[i:i + 3]) for i in range(0, len(old), 3)]
    if dropped:
        L += ["", "已排除處置／注意股：" + "、".join(nm(j) for j in dropped)]
    res = track(t)
    if res:
        done = [x[0] for x in res if x[2]]
        run = [x[0] for x in res if not x[2]]
        s = "📊 上線後實際追蹤：已出場 %d 筆" % len(done)
        if done:
            s += "（勝率 %d%%、平均 %+.1f%%）" % (round(sum(x > 0 for x in done) / len(done) * 100), sum(done) / len(done) * 100)
        s += "；進行中 %d 筆" % len(run)
        if run:
            s += "（帳面平均 %+.1f%%）" % (sum(run) / len(run) * 100)
        L += ["", s]
    L += ["", "實際表現可能比回測差；下單前看一下新聞"]
    print("\n".join(L))


if __name__ == "__main__":
    main()

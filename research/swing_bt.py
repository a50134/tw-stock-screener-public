"""
research/swing_bt.py - 短線、長線價差各找一套候選規則，跟抱 0050 和現在晚報的 F（中期）比（2026-12-22 使用者：「選股目的：存股、賺價差，價差分短中長」「先做價差」）

持有期定義：短線＝最多 20 個交易日（約 4 週）；中期＝現在晚報的 F（最多 90 天）；長線＝至少半年（每半年換一次股）
資料：hist-data 2014-01～2026-12 全市場上市櫃含已下市；只算均量 500 張以上、非 ETF；扣成本 0.585%（手續費兩邊＋證交稅）
價格都只算股價、沒算股利（0050 也一樣只算股價）；拆股、減資這類單日漲跌超過 11% 的日子當成 0%

候選（都是有出處的規則，參數照原本的，沒有在這份資料上挑最好的）：
  短線 S1 飆股前兆（我們自己的 rocket.py，原本只用 1.5 年資料回測）：長紅 K（漲 5% 以上、收在高點附近）＋（月營收創 13 個月新高 或 投信連買 3 天）；
        隔天開盤跳空 3% 以上不買；收盤跌破買價 −12% 隔天賣；漲過 15% 後從最高收盤回落 12% 賣；最多抱 20 天（原本 40 天也一起列）
  短線 S2 RSI(2) 拉回（Larry Connors《Short Term Trading Strategies That Work》2008）：收盤在 200 日線上、2 日 RSI < 5 → 隔天開盤買；
        收盤站上 5 日線隔天開盤賣；最多抱 20 天；原書不設停損（另列 −12% 停損版對照）
  短線 S3 F 訊號只抱 20 天（停損 12%、漲 10% 先賣一半、回落 10%）：對照用
  長線 L1 12 個月動能（Jegadeesh & Titman 1993）：每半年把「過去 12 個月漲幅、扣掉最近 1 個月」最高的 10 檔等權買進，抱到下次換股
  長線 L2 成長股長抱（William O'Neil CAN SLIM 的 C、A、L）：近 4 季 EPS 都賺錢、近 4 季 EPS 合計比前 4 季多 20% 以上、近 12 個月營收年增 10% 以上、收盤在年線上，
        其中 12 個月動能最高 10 檔，每半年換一次
  長線 L3 F 訊號＋長抱賣法（停損 20%、從最高回落 25%、不先賣、最多 250 天）
  中期 M  現在晚報：F 訊號＋放寬賣法（停損 12%、漲 10% 先賣一半、回落 15%、最多 90 天）；另列「出手日」版
資金模擬（短線、中期、L3）：每筆用當時資金 10%、最多 10 檔、一天最多新進 3 檔、隨機挑（5 個種子平均）；每天用收盤價算持股市值（最大回撤有算持有中的虧損）
長線 L1、L2：每 120 個交易日換股一次，換股日錯開 4 種起點取平均（避免剛好挑到好日子）
用法：python research/swing_bt.py hist資料夾
"""
import bisect
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules_bt as RB  # noqa: E402  （載入時順便算好 F 訊號與出手日）

B, R, I = RB.B, RB.R, RB.I
T, S, D = B.T, B.S, B.D
O, HI, LO, C, V, IT = B.O, B.HI, B.LO, B.C, B.V, B.IT
COST = I.COST
CF = B.ffill(C)
YR = B.YR
FRONT = YR <= 2020
OK = B.BASE_OK


# ---------- 共用：價格指數（拆股、減資的日子當 0%）----------
def price_index():
    r = CF / np.vstack([np.full((1, S), np.nan), CF[:-1]])
    r = np.where(np.isnan(r) | B.JUMP | (r <= 0), 1.0, r)
    return np.cumprod(r, axis=0)


P = price_index()
MOM = np.full((T, S), np.nan)
MOM[250:] = P[230:-20] / P[:-250] - 1  # 過去 12 個月、扣掉最近 1 個月（約 20 天）
PMA250 = B.ma(P, 250)


# ---------- 0050 ----------
MC = B.MC


def cagr(a, b, n):
    return (b / a) ** (250 / n) - 1 if n > 0 and a > 0 else np.nan


def curve_stats(eq, t0):
    """eq：每天資金；回傳 年化、最大回撤、前段年化、後段年化、各年報酬 dict"""
    e = eq[t0:]
    tt = np.arange(t0, T)
    dd = (e / np.maximum.accumulate(e) - 1).min()
    out = [cagr(e[0], e[-1], len(e) - 1), dd]
    for msk in (FRONT[tt], ~FRONT[tt]):
        idx = tt[msk]
        out.append(cagr(eq[idx[0]], eq[idx[-1]], len(idx) - 1) if len(idx) > 20 else np.nan)
    yrs = {}
    for y in sorted(set(YR[tt])):
        idx = tt[YR[tt] == y]
        prev = idx[0] - 1 if idx[0] > t0 else idx[0]
        yrs[int(y)] = eq[idx[-1]] / eq[prev] - 1
    out.append(yrs)
    return out


# ---------- 短線訊號 ----------
def rev13_mask():
    """最新已公布的月營收（下個月 11 日起）≥ 前 12 個月每一個月（飆股前兆用的「創 13 個月新高」）"""
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    m = np.zeros((T, S), bool)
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
            if j is None or not v or v <= 0:
                continue
            prev = [(rev.get("%04d-%02d" % ((y * 12 + mo - 1 - q) // 12, (y * 12 + mo - 1 - q) % 12 + 1)) or {}).get(c) for q in range(1, 13)]
            if None in prev:
                continue
            if v >= max(prev):
                m[t0:t1, j] = True
    return m


def rsi2():
    d = np.vstack([np.zeros((1, S)), np.diff(CF, axis=0)])
    d = np.where(B.JUMP, 0.0, np.nan_to_num(d))
    up, dn = np.maximum(d, 0), np.maximum(-d, 0)
    au, ad = np.zeros((T, S)), np.zeros((T, S))
    for t in range(1, T):
        au[t] = au[t - 1] * 0.5 + up[t] * 0.5
        ad[t] = ad[t - 1] * 0.5 + dn[t] * 0.5
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + au / ad)
    r = np.where(ad == 0, 100.0, r)
    return r


prevC = B.prevC
long_red = (C / prevC > 1.05) & ((HI - C) <= 0.25 * (HI - LO + 1e-9)) & (C >= 10)
def shb(x, k):
    """布林陣列往後移 k 天（前面補 False）"""
    out = np.zeros_like(x)
    out[k:] = x[:-k]
    return out


itp = np.nan_to_num(IT) > 0
it3 = itp & shb(itp, 1) & shb(itp, 2)
R13 = rev13_mask()
ROCKET = long_red & (R13 | it3) & OK
MA200 = B.ma(C, 200)
MA5 = B.ma(C, 5)
RSI2 = rsi2()
jump3 = B.JUMP | shb(B.JUMP, 1) | shb(B.JUMP, 2)
CONNORS = (C > MA200) & (RSI2 < 5) & ~jump3 & OK


def sim_rocket(t, j, maxd=20):
    e = t + 1
    if e + maxd - 1 >= T or not (O[e, j] > 0) or not (C[t, j] > 0) or O[e, j] / C[t, j] - 1 >= 0.03:
        return np.nan, 0
    buy = O[e, j]
    st, peak = buy * 0.88, buy
    for k in range(e, e + maxd):
        if k > e and B.JUMP[k, j]:
            return C[k - 1, j] / buy - 1 - COST, k - e + 1
        if k > e and C[k - 1, j] < st:
            return (O[k, j] or C[k - 1, j]) / buy - 1 - COST, k - e + 1
        if C[k, j] > peak:
            peak = C[k, j]
        if peak >= buy * 1.15:
            st = max(st, peak * 0.88)
    return C[e + maxd - 1, j] / buy - 1 - COST, maxd


def sim_connors(t, j, maxd=20, stop=None):
    e = t + 1
    if e + maxd - 1 >= T or not (O[e, j] > 0):
        return np.nan, 0
    buy = O[e, j]
    for k in range(e, e + maxd):
        if k > e and B.JUMP[k, j]:
            return C[k - 1, j] / buy - 1 - COST, k - e + 1
        if k > e and (C[k - 1, j] > MA5[k - 1, j] or (stop and C[k - 1, j] < buy * (1 - stop))):
            return (O[k, j] or C[k - 1, j]) / buy - 1 - COST, k - e + 1
    return C[e + maxd - 1, j] / buy - 1 - COST, maxd


def sim_f(t, j, **kw):
    return R.sim(t, j, **kw)


# ---------- 逐筆統計 ----------
def trades(ev, fn):
    rows = []
    for t, j in ev:
        r, d = fn(t, j)
        if not np.isnan(r):
            rows.append((t, j, r, d))
    return rows


def per_trade(name, rows):
    r = np.array([x[2] for x in rows])
    d = np.array([x[3] for x in rows], float)
    f = np.array([FRONT[x[0]] for x in rows])
    ys = {}
    for x in rows:
        ys.setdefault(int(YR[x[0]]), []).append(x[2])
    good = sum(1 for v in ys.values() if np.mean(v) > 0)
    print("・%s：%d 筆、勝率 %d%%、平均每筆 %+.2f%%、平均抱 %.0f 天｜前段（2014～2020）勝率 %d%%／%+.2f%%、後段（2021～2026）%d%%／%+.2f%%｜%d 年裡 %d 年平均賺" % (
        name, len(r), round((r > 0).mean() * 100), r.mean() * 100, d.mean(),
        round((r[f] > 0).mean() * 100), r[f].mean() * 100, round((r[~f] > 0).mean() * 100), r[~f].mean() * 100, len(ys), good), flush=True)
    return r


# ---------- 資金模擬（每天用收盤算市值）----------
def port(rows, seeds=5, slots=10, frac=0.10, per_day=3):
    by = {}
    for t, j, r, d in rows:
        by.setdefault(t, []).append((j, r, d))
    res = []
    for s in range(seeds):
        rng = np.random.default_rng(s)
        cash, pos = 1.0, []  # pos: (賣出日, 股票, 買價, 投入金額, 報酬)
        eq = np.full(T, np.nan)
        for t in range(T):
            for p in [p for p in pos if p[0] <= t]:
                cash += p[3] * (1 + p[4])
                pos.remove(p)
            val = cash + sum(p[3] * (CF[t, p[1]] / p[2]) for p in pos if CF[t, p[1]] == CF[t, p[1]])
            eq[t] = val
            if t in by and len(pos) < slots:
                c = list(by[t])
                rng.shuffle(c)
                for j, r, d in c[:per_day]:
                    if len(pos) >= slots:
                        break
                    amt = min(val * frac, cash)  # 不借錢：現金不夠就少買
                    if amt <= 0:
                        break
                    cash -= amt
                    pos.append((t + int(d), j, O[t + 1, j], amt, r))
        res.append(eq)
    return res


def show_port(name, eqs, t0):
    st = [curve_stats(e, t0) for e in eqs]
    a = np.nanmean([x[0] for x in st])
    dd = np.nanmean([x[1] for x in st])
    fr = np.nanmean([x[2] for x in st])
    bk = np.nanmean([x[3] for x in st])
    yrs = {y: np.mean([x[4][y] for x in st]) for y in st[0][4]}
    return name, a, dd, fr, bk, yrs


def rebal(pick, step=120, offsets=(0, 30, 60, 90), top=10):
    """每 step 天換股；pick(t) 回傳股票清單。回傳各起點的資金曲線"""
    curves = []
    for off in offsets:
        eq = np.full(T, np.nan)
        val, held, w0, t_last = 1.0, [], None, None
        start = 260 + off
        eq[:start + 1] = 1.0
        t = start
        while t < T - 1:
            js = pick(t)[:top]
            nxt = min(t + step, T - 1)
            # 換股成本：換掉的部分
            keep = len(set(js) & set(held)) / max(len(js), 1) if held else 0.0
            val *= 1 - COST * (1 - keep)
            held = js
            e = t + 1
            if not js:
                eq[e:nxt + 1] = val
                t = nxt
                continue
            base = np.array([P[e, j] for j in js])
            entry_adj = np.array([(C[e, j] / O[e, j]) if (O[e, j] > 0 and C[e, j] > 0 and not B.JUMP[e, j]) else 1.0 for j in js])
            for k in range(e, nxt + 1):
                eq[k] = val * np.mean(P[k, js] / base * entry_adj)
            val = eq[nxt]
            t = nxt
        curves.append((eq, start))
    return curves


def pick_mom(t, growth=False):
    m = MOM[t].copy()
    ok = OK[t] & ~np.isnan(m)
    if growth:
        ok &= GROW[t] & (P[t] > PMA250[t])
    m[~ok] = -np.inf
    idx = np.argsort(-m)
    return [int(j) for j in idx[:10] if np.isfinite(m[j])]


def growth_mask():
    """每天：已公布的最新 8 季 EPS → 近 4 季都 >0、近 4 季合計 ≥ 前 4 季合計 ×1.2（前 4 季合計 >0）；近 12 個月營收 ≥ 前 12 個月 ×1.1"""
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    ix = {c: i for i, c in enumerate(B.CODES)}
    pub = {"Q1": "05-16", "Q2": "08-15", "Q3": "11-15"}
    tix = lambda d: bisect.bisect_left(D, d)  # noqa: E731
    E = np.zeros((T, S), bool)
    for c, qs in fin.items():
        j = ix.get(c)
        if j is None:
            continue
        ks = sorted(qs)
        for n in range(7, len(ks)):
            last8 = ks[n - 7:n + 1]
            eps = [(qs[k] or {}).get("eps") for k in last8]
            if None in eps:
                continue
            y, q = int(ks[n][:4]), ks[n][5:]
            d0 = "%04d-%s" % (y, pub[q]) if q in pub else "%04d-03-31" % (y + 1)
            if n + 1 < len(ks):
                y1, q1 = int(ks[n + 1][:4]), ks[n + 1][5:]
                d1 = "%04d-%s" % (y1, pub[q1]) if q1 in pub else "%04d-03-31" % (y1 + 1)
            else:
                d1 = "9999"
            a, b = sum(eps[4:]), sum(eps[:4])
            if all(x > 0 for x in eps[4:]) and b > 0 and a >= b * 1.2:
                E[tix(d0):tix(d1), j] = True
    Rv = np.zeros((T, S), bool)
    months = sorted(rev)
    for k in range(23, len(months)):
        ym = months[k]
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
        t0 = tix("%04d-%02d-11" % (ny, nm))
        if k + 1 < len(months):
            y2, m2 = int(months[k + 1][:4]), int(months[k + 1][5:])
            ny2, nm2 = (y2 + 1, 1) if m2 == 12 else (y2, m2 + 1)
            t1 = tix("%04d-%02d-11" % (ny2, nm2))
        else:
            t1 = T
        win = months[k - 23:k + 1]
        for c, j in ix.items():
            vs = [(rev.get(m) or {}).get(c) for m in win]
            if None in vs:
                continue
            a, b = sum(vs[12:]), sum(vs[:12])
            if b > 0 and a >= b * 1.1:
                Rv[t0:t1, j] = True
    return E & Rv


GROW = growth_mask()


def main():
    B.header()
    print("資料最後一天：%s\n" % D[-1])
    t0 = 260  # 長線需要一年歷史，所有資金曲線都從這天開始比
    print("比較期間：%s～%s（前段到 2020 年底、後段 2021 年起）\n" % (D[t0], D[-1]))

    # 0050
    m = B.ffill(MC[:, None])[:, 0]
    eq50 = m / m[t0]
    a50 = curve_stats(eq50, t0)
    print("基準 0050 一直抱（只算股價）：年化 %+.1f%%、最大跌幅 %.0f%%｜前段 %+.1f%%、後段 %+.1f%%\n" % (a50[0] * 100, a50[1] * 100, a50[2] * 100, a50[3] * 100))

    print("=== 逐筆（每一次訊號照規則買賣，扣成本）===")
    ev_r = I.onsets(ROCKET)
    rows_r20 = trades(ev_r, lambda t, j: sim_rocket(t, j, 20))
    per_trade("S1 飆股前兆（最多 20 天）", rows_r20)
    rows_r40 = trades(ev_r, lambda t, j: sim_rocket(t, j, 40))
    per_trade("S1' 飆股前兆（原本最多 40 天）", rows_r40)
    ev_r2 = I.onsets(long_red & R13 & it3)
    rows_r2 = trades(ev_r2, lambda t, j: sim_rocket(t, j, 20))
    per_trade("S1\" 飆股前兆強訊號（營收新高＋投信連買都有，20 天）", rows_r2)
    ev_c = I.onsets(CONNORS)
    rows_c = trades(ev_c, lambda t, j: sim_connors(t, j))
    per_trade("S2 RSI(2) 拉回（不停損，原書）", rows_c)
    rows_c12 = trades(ev_c, lambda t, j: sim_connors(t, j, stop=0.12))
    per_trade("S2' RSI(2) 拉回＋停損 12%", rows_c12)
    ev_f = RB.ev
    go = [(t, j) for t, j in ev_f if RB.cnt[t] >= 8 and 8 <= RB.dom(t) <= 23]
    rows_f20 = trades(ev_f, lambda t, j: sim_f(t, j, maxd=20))
    per_trade("S3 F 訊號只抱 20 天（對照）", rows_f20)
    rows_m = trades(ev_f, lambda t, j: sim_f(t, j, trail=0.15, maxd=90))
    per_trade("M 中期：F＋放寬賣法（現在晚報）", rows_m)
    rows_mg = trades(go, lambda t, j: sim_f(t, j, trail=0.15, maxd=90))
    per_trade("M' 中期：F 出手日＋放寬賣法", rows_mg)
    rows_l3 = trades(ev_f, lambda t, j: sim_f(t, j, stop=0.20, half=None, trail=0.25, maxd=250))
    per_trade("L3 F＋長抱賣法（停損 20%、回落 25%、最多 250 天）", rows_l3)

    print("\n=== 資金模擬（每筆 10%%、最多 10 檔、一天最多 3 檔、隨機挑 5 次平均；長線每半年換 10 檔、4 種起點平均；都從 %s 開始）===" % D[t0])
    out = []
    for nm, rows in (("S1 飆股前兆 20 天", rows_r20), ("S1' 飆股前兆 40 天", rows_r40), ("S1\" 飆股強訊號 20 天", rows_r2), ("S2 RSI(2) 拉回", rows_c), ("S2' RSI(2)＋停損 12%", rows_c12),
                     ("S3 F 抱 20 天", rows_f20), ("M 中期 F＋放寬（現在晚報）", rows_m), ("M' 中期 F 出手日", rows_mg),
                     ("L3 F＋長抱賣法", rows_l3)):
        out.append(show_port(nm, port([x for x in rows if x[0] >= t0]), t0))
    for nm, fn in (("L1 12 個月動能前 10 檔", lambda t: pick_mom(t)), ("L2 成長股長抱前 10 檔", lambda t: pick_mom(t, True))):
        cs = rebal(fn)
        st = [curve_stats(e, s) for e, s in cs]
        yrs = {}
        for x in st:
            for y, v in x[4].items():
                yrs.setdefault(y, []).append(v)
        out.append((nm, np.mean([x[0] for x in st]), np.mean([x[1] for x in st]), np.mean([x[2] for x in st]),
                     np.mean([x[3] for x in st]), {y: np.mean(v) for y, v in yrs.items()}))
    for nm, a, dd, fr, bk, yrs in out:
        win = sum(1 for y, v in yrs.items() if y in a50[4] and v > a50[4][y])
        print("・%s：年化 %+.1f%%、最大跌幅 %.0f%%｜前段 %+.1f%%、後段 %+.1f%%｜%d 年裡 %d 年贏 0050" % (nm, a * 100, dd * 100, fr * 100, bk * 100, len(yrs), win), flush=True)
    print("・0050 一直抱：年化 %+.1f%%、最大跌幅 %.0f%%｜前段 %+.1f%%、後段 %+.1f%%" % (a50[0] * 100, a50[1] * 100, a50[2] * 100, a50[3] * 100))

    print("\n=== 各年報酬（%%）===")
    ys = sorted(a50[4])
    print("年份　" + " ".join("%5d" % y for y in ys))
    print("0050　" + " ".join("%+5.0f" % (a50[4][y] * 100) for y in ys))
    for nm, a, dd, fr, bk, yrs in out:
        print("%s　" % nm[:3] + " ".join(("%+5.0f" % (yrs[y] * 100)) if y in yrs else "  ---" for y in ys))

    # 現在符合的檔數（只是參考）
    tl = T - 1
    print("\n最後一天（%s）符合：S1 %d 檔、S2 %d 檔、L1/L2 候選 %d 檔（成長條件＋年線上）" % (
        D[tl], int(ROCKET[tl].sum()), int(CONNORS[tl].sum()), int((GROW[tl] & (P[tl] > PMA250[tl]) & OK[tl]).sum())))


if __name__ == "__main__":
    main()

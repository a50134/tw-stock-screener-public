"""
research/strat7_bt.py - 現在還在跑的 7 套選股策略，照程式真正的條件、買法、賣法重測，放在同一張表跟抱 0050 比
（2026-12-23 使用者：「全部重測」）

資料：hist-data 2014-01～2026-12 全市場上市櫃含已下市；只算 20 日均量 500 張以上、非 ETF；扣成本 0.585%；只算股價（0050 也是）
方法跟 2026-12-22 allstrat_bt.py 一樣：資金模擬每筆 10%、最多 10 檔、一天最多 3 檔、隨機挑（3 個種子平均），2015-01 起；
  另算「閒錢放 0050」。這次每筆交易逐日記市值（分批買、先賣一半都算進去），最大跌幅比較準。
7 套（條件照 crash.py、review.py、strat_info.py）：
  F 營收獲利訊號：訊號隔天開盤買、開高 3% 以上不買；停損 12%、漲 10% 先賣一半、回落 15%、最多 90 天
  急跌日弱勢股抄底：0050 五天跌 6% 那天、收盤在年線下 20% 以上、5 天內只算第一次；掛前一天收盤 +2%（開高 3% 不追）；停損 12%、漲 10% 賣一半、回落 10%、40 天
  跌深晨星：0050 在月線下、個股月線下且 5 天跌 5%、晨星或早晨十字星；買法同上
  跌深反彈：0050 近 30 天有五天跌 6%、成交金額前 150（代替市值）、比 5 日線低 10%＋年線低 20%、之後 10 天內站回 5 日線；
    第 1 批 30%（限價同上）、第 2 批 30% 站穩月線（連 2 天收在月線上）、第 3 批 40% 帶量長紅（量 1.5 倍、紅 K 3%）；停損平均成本 −15%；抱 60 天（另列 20 天）
  斷頭後法人接手：0050 離 60 日高點 −10%、融資 3 天減 10%、外資＋投信 3 天買超；隔天開盤買（開高 3% 不追）；收盤跌破 −8% 賣；抱 20 天
  大跌撿好股 3-3-4：照 crash.events／pick／signals／plan（每晚前 8 名才買，批次訊號隔天開盤買）；停損平均成本 −15%；程式沒有賣出規則，回測抱 60 天（另列加 F 賣法）
  循環股大漲訊號：cycle_bands 的循環股、谷底區（近 10 天低點在一年區間下方 35% 內或近 5 年平均低點 +15% 內）＋外資連買／投信買超／帶量大漲至少 1 項；
    隔天開到收盤以下就買；停損＝近 10 天低點（最多賠 8%）；目標＝近 5 年平均高點（不到 +5% 用一年高點）；最多 60 天
做不到的（結果檔有寫）：財報健檢、系統性衰退警訊、處置注意股、同產業最多 4 檔、市值（用 60 日成交金額代替）；循環股名單是現在的 82 檔、平均高低點改用前 5 年滾動算
用法：python research/strat7_bt.py hist資料夾 輸出資料夾
"""
import json
import math
import os
import sys

import numpy as np

RD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RD)
OUT = sys.argv[2] if len(sys.argv) > 2 else RD
import rules_bt as RB  # noqa: E402

B = RB.B
T, S, D = B.T, B.S, B.D
O, HI, LO, C, V = (np.asarray(x, dtype=np.float64) for x in (B.O, B.HI, B.LO, B.C, B.V))
FI, IT = np.nan_to_num(B.FI).astype(np.float64), np.nan_to_num(B.IT).astype(np.float64)
MG = np.asarray(B.MG, dtype=np.float64)
OK = B.BASE_OK
CODES = B.CODES
JUMP = B.JUMP
YR = B.YR
COST = 0.00585
CF = B.ffill(C)
ma = B.ma
lag = B.lag
MC = B.ffill(B.MC[:, None])[:, 0]
t0 = 260  # 2015-01 起比

MA5, MA20, MA240 = ma(C, 5), ma(C, 20), ma(C, 240)
AV20 = B.AV20  # 前 20 天均量（不含今天）
m5 = np.full(T, np.nan)
m5[5:] = MC[5:] / MC[:-5] - 1
MMA20 = ma(MC[:, None], 20)[:, 0]


def rsum(x, n):
    c = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(np.nan_to_num(x), axis=0)])
    out = np.full(x.shape, np.nan)
    out[n - 1:] = c[n:] - c[:-n]
    return out


# ---------- 通用交易模擬 ----------
def sim(j, entries, stop=0.12, half=None, trail=None, arm=0.10, maxd=40, stop_px=None, target=None):
    """entries：[(買進日, 價格, 比重)]，第一筆是開始日；比重加起來 ≤1，沒買的部分當現金
    stop：平均成本的停損比例（收盤跌破，隔天開盤賣）；stop_px：固定停損價；half：漲多少先賣一半（盤中碰到）；trail：從最高收盤回落多少賣（漲過 arm 才啟動）
    target：目標價（盤中碰到全賣）；maxd：從第一批算最多抱幾天
    回傳 (報酬, 天數, 每天市值路徑[從訊號日開始，訊號日=1]) 或 None"""
    e0 = entries[0][0]
    if e0 + maxd > T:
        return None
    pend = list(entries)
    units, inv, cash, bought = 0.0, 0.0, 0.0, 0.0  # 持有股數（以資金比例計）、已投入比重、賣出拿回的錢、買過的總股數
    st, peak, hd = -1.0, 0.0, False
    avg = 0.0
    path = [1.0]  # 訊號日
    out_k = None
    for k in range(e0, e0 + maxd):
        px_c = CF[k, j]
        if units > 0 and k > e0:
            if JUMP[k, j]:
                cash += units * CF[k - 1, j]
                units = 0
                out_k = k
            elif CF[k - 1, j] < st:
                p = O[k, j] if O[k, j] > 0 else CF[k - 1, j]
                cash += units * p
                units = 0
                out_k = k
        if out_k is None:
            while pend and pend[0][0] == k:
                _, p, w = pend.pop(0)
                if not (p > 0) or w <= 0:
                    continue
                units += w / p
                bought += w / p
                inv += w
                avg = inv / bought
                if stop:
                    st = max(st, avg * (1 - stop))
                if stop_px is not None:
                    st = max(st, stop_px)
                peak = max(peak, p)
            if units > 0:
                if target is not None and HI[k, j] >= target:
                    p = max(O[k, j] if k > e0 and O[k, j] > 0 else target, target)
                    cash += units * p
                    units = 0
                    out_k = k
                elif half and not hd and HI[k, j] >= avg * (1 + half):
                    p = max(O[k, j] if k > e0 and O[k, j] > 0 else avg * (1 + half), avg * (1 + half))
                    cash += units / 2 * p
                    units /= 2
                    hd = True
                    st = max(st, avg)
                if units > 0:
                    if px_c > peak:
                        peak = px_c
                    if trail and peak >= avg * (1 + arm):
                        st = max(st, peak * (1 - trail))
        val = (1 - inv) + cash + units * px_c - (COST * inv if out_k is not None else 0)
        path.append(val)
        if out_k is not None:
            break
    if inv == 0:
        return None
    if units > 0:  # 抱滿
        k = e0 + maxd - 1
        cash += units * CF[k, j]
        units = 0
        path[-1] = (1 - inv) + cash - COST * inv
    r = path[-1] - 1
    return r, len(path) - 1, np.array(path)


def entry_open(t, j, chase=0.03):
    """隔天開盤買；開盤比前一天收盤高 chase 以上不買"""
    e = t + 1
    if e >= T or not (O[e, j] > 0) or not (C[t, j] > 0) or O[e, j] / C[t, j] - 1 >= chase:
        return None
    return e, O[e, j]


def entry_limit(t, j, lim=0.02, chase=0.03):
    """掛前一天收盤 +2% 以下；開盤大漲 3% 以上不追；開在 2～3% 之間、盤中有回到 +2% 才買到"""
    e = t + 1
    if e >= T or not (O[e, j] > 0) or not (C[t, j] > 0):
        return None
    c, o = C[t, j], O[e, j]
    if o / c - 1 >= chase:
        return None
    if o <= c * (1 + lim):
        return e, o
    if LO[e, j] <= c * (1 + lim):
        return e, c * (1 + lim)
    return None


def thin(mask, gap):
    out = np.zeros_like(mask)
    last = np.full(S, -999)
    for t in range(T):
        hit = mask[t] & ((t - last) > gap)
        out[t] = hit
        last[hit] = t
    return out


def ev_list(mask, gap=10):
    m = thin(mask & OK, gap)
    return [(t, j) for t in range(T - 1) for j in np.nonzero(m[t])[0]]


EX_A = dict(stop=0.12, half=0.10, trail=0.10, maxd=40)
EX_B = dict(stop=0.12, half=0.10, trail=0.15, maxd=90)


def single(ev, entry, ex):
    rows = []
    for t, j in ev:
        en = entry(t, j)
        if en is None:
            continue
        x = sim(j, [(en[0], en[1], 1.0)], **ex)
        if x:
            rows.append((t, j, x[0], x[1], x[2]))
    return rows


STR = {}

# 1. F
STR["營收獲利訊號 F"] = lambda: single(ev_list(RB.sig, 10), entry_open, EX_B)

# 2. 急跌日弱勢股抄底
CRASH = m5 <= -0.06
full240 = rsum((C > 0).astype(float), 240) >= 240
weak = (C < MA240 * 0.8) & full240 & CRASH[:, None] & OK


def weak_ev():
    ev = []
    for t in range(T - 1):
        for j in np.nonzero(weak[t])[0]:
            if any(weak[u, j] for u in range(max(0, t - 5), t)):
                continue
            ev.append((t, j))
    return ev


STR["急跌日弱勢股抄底"] = lambda: single(weak_ev(), entry_limit, EX_A)


# 3. 跌深晨星（含早晨十字星）
def sh(x, k=1):
    out = np.full(x.shape, np.nan)
    out[k:] = x[:-k]
    return out


with np.errstate(invalid="ignore", divide="ignore"):
    low_zone = (C < MA20) & (C / sh(C, 5) - 1 <= -0.05)
    red = C > O
    bb = (sh(O, 2) - sh(C, 2)) / sh(O, 2) >= 0.02
    body1, rng1 = np.abs(sh(C) - sh(O)), sh(HI) - sh(LO)
    star = (body1 <= 0.3 * (sh(O, 2) - sh(C, 2))) | ((rng1 > 0) & (body1 <= 0.1 * rng1))
    ms = red & bb & (C >= (sh(O, 2) + sh(C, 2)) / 2) & star & low_zone & (MC < MMA20)[:, None]
STR["跌深晨星"] = lambda: single(ev_list(ms, 10), entry_limit, EX_A)

# 共用：成交金額排名（代替市值）
TV60 = ma(np.where((C > 0) & (V > 0), C * V, 0.0), 60)


def top_rank(t, n):
    v = np.where(OK[t] | (AV20[t] >= 0), TV60[t], np.nan)
    v[[c.startswith("00") for c in CODES]] = np.nan
    idx = np.where(~np.isnan(v))[0]
    return set(idx[np.argsort(-v[idx])][:n])


# 4. 跌深反彈
crash30 = np.zeros(T, bool)
for t in np.nonzero(CRASH)[0]:
    crash30[t:t + 30] = True
with np.errstate(invalid="ignore"):
    deep = (C <= MA5 * 0.90) & (C <= MA240 * 0.80)
    above5 = C > MA5
    above20 = C > MA20
    longred = (V >= 1.5 * AV20) & (O > 0) & (C / O - 1 >= 0.03)


def rebound_rows(maxd):
    rows = []
    last = np.full(S, -999)
    for t in range(260, T - 2):
        if not crash30[t]:
            continue
        U = top_rank(t, 150)
        for j in U:
            if not OK[t, j] or not full240[t, j] or t - last[j] <= 20:
                continue
            a = next((u for u in range(t, t - 11, -1) if deep[u, j]), None)
            if a is None:
                continue
            k = next((u for u in range(a + 1, t + 1) if above5[u, j]), None)
            if k != t:
                continue
            en = entry_limit(t, j)
            if en is None:
                continue
            last[j] = t
            ents = [(en[0], en[1], 0.3)]
            # 第 2 批：連 2 天收在月線上；第 3 批：帶量長紅（依序）
            u = en[0]
            stage = 2
            while u < min(T - 1, en[0] + maxd - 1) and stage <= 3:
                if stage == 2 and above20[u, j] and above20[u - 1, j]:
                    ents.append((u + 1, O[u + 1, j], 0.3))
                    stage = 3
                elif stage == 3 and longred[u, j]:
                    ents.append((u + 1, O[u + 1, j], 0.4))
                    stage = 4
                u += 1
            x = sim(j, ents, stop=0.15, maxd=maxd)
            if x:
                rows.append((t, j, x[0], x[1], x[2]))
    return rows


STR["跌深反彈"] = lambda: rebound_rows(60)
STR["跌深反彈（抱 20 天）"] = lambda: rebound_rows(20)

# 5. 斷頭後法人接手
H60 = B.rmax(MC[:, None], 60)[:, 0]
with np.errstate(invalid="ignore", divide="ignore"):
    dd60 = MC / H60 - 1
    mg3 = MG / sh(MG, 3) - 1
inst3 = rsum(FI + IT, 3)
vfull = rsum((V > 0).astype(float), 20)
vfull = sh(vfull, 1) >= 20
ho = (dd60 <= -0.10)[:, None] & (mg3 <= -0.10) & (inst3 > 0) & vfull & (MG > 0) & (sh(MG, 3) > 0)
STR["斷頭後法人接手"] = lambda: single(ev_list(ho, 20), entry_open, dict(stop=0.08, maxd=20))

# 6. 大跌撿好股 3-3-4（照 crash.py）
EPS4 = None
QS = None


def _eps_tables():
    import gzip
    fin = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
    qs = sorted({q for v in fin.values() for q in v})
    qi = {q: k for k, q in enumerate(qs)}
    ix = {c: i for i, c in enumerate(CODES)}
    E = np.full((len(qs), S), np.nan)
    for c, d in fin.items():
        j = ix.get(c)
        if j is None:
            continue
        for q, v in d.items():
            if v.get("eps") is not None:
                E[qi[q], j] = v["eps"]

    def qpub(q):  # crash.qpub
        y, n = int(q[:4]), int(q[-1])
        return {1: "%d-05-15" % y, 2: "%d-08-14" % y, 3: "%d-11-14" % y, 4: "%d-03-31" % (y + 1)}[n]
    pub = [qpub(q) for q in qs]
    # 每天：已公布的最近 4 季 EPS 合計（4 季都要有）
    out = np.full((T, S), np.nan)
    k = -1
    for t, d in enumerate(D):
        while k + 1 < len(qs) and pub[k + 1] <= d:
            k += 1
        if k >= 3:
            out[t] = E[k - 3:k + 1].sum(axis=0)
    return out


def rsi14(c, t):
    n = 14
    if t < n:
        return 50
    w = np.diff(c[t - n:t + 1])
    up, dn = np.sum(np.maximum(w, 0)), np.sum(np.maximum(-w, 0))
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def step(p):
    e = 10 ** math.floor(math.log10(p))
    return e / 2 if p < e * 5 else e


def crash_events():
    out, last = [], -99
    for t in range(5, T):
        r = m5[t]
        if -0.4 < r <= -0.06:
            if t - last > 5:
                out.append(t)
            last = t
    return out


def nightly_rows(ex):
    global EPS4
    if EPS4 is None:
        EPS4 = _eps_tables()
    rows = []
    for e0 in crash_events():
        if e0 < 70 or e0 + 32 >= T:
            continue
        big50 = top_rank(e0, 50)
        state = {}  # j -> {'got': [...], 'buys': [...], 'low': x}

        def pick(j, t):
            c = CF[:, j]
            if not (C[t, j] > 0) or not (C[t - 6, j] > 0) or CODES[j].startswith("00"):
                return None
            if not (AV20[t, j] >= 500) or c[t] / c[t - 5] - 1 > -0.10:
                return None
            if c[t - 6] <= np.mean(c[t - 65:t - 5]):
                return None
            if not (EPS4[t, j] > 0):
                return None
            fi5, it5 = FI[t - 4:t + 1, j].sum(), IT[t - 4:t + 1, j].sum()
            mg_dn = MG[t, j] > 0 and MG[t - 5, j] > 0 and MG[t, j] < MG[t - 5, j]
            bg = j in big50
            if fi5 < 0 and mg_dn and not bg:
                return None
            return (200 if bg else 0) + (100 if fi5 + it5 >= 0 else 0) - (c[t] / c[t - 5] - 1) * 100

        PK = {u: {} for u in range(e0, e0 + 6)}
        for u in PK:
            for j in np.nonzero(OK[u] & (C[u] > 0))[0]:
                sc = pick(j, u)
                if sc is not None:
                    PK[u][j] = sc
        for t in range(e0, e0 + 31):
            # 當晚名單：大跌開始後 5 天內任何一天符合（取最近一天）
            cand = []
            best = {}
            for u in range(min(t, e0 + 5), e0 - 1, -1):
                for j, sc in PK[u].items():
                    if j not in best:
                        best[j] = sc
            cand = [(sc, j) for j, sc in best.items()]
            cand.sort(key=lambda x: -x[0])
            top = [j for _, j in cand[:8]]
            # 每檔的 plan 從 e0 起算（程式每晚重算 plan(s, t0, t)）
            for j in set(top) | set(state):
                stt = state.setdefault(j, {"got": 0, "buys": [], "low": min(CF[e0 - 5:e0 + 1, j]), "stopped": False})
                if stt["got"] >= 3 or stt["stopped"]:
                    continue
                c = CF[:, j]
                if FIX_STOP:  # 修好的版本：跟昨天為止的最低價比
                    if stt["got"] and c[t] < stt["low"] * 0.95:
                        stt["stopped"] = True
                        continue
                    stt["low"] = min(stt["low"], c[t])
                else:  # 舊程式：先更新最低再比，所以實際不會觸發
                    stt["low"] = min(stt["low"], c[t])
                    if stt["got"] and c[t] < stt["low"] * 0.95:
                        stt["stopped"] = True
                        continue
                n = stt["got"] + 1
                fired = False
                if n == 1:
                    pre = c[e0 - 6]
                    st_ = step(c[t])
                    lv = math.ceil(c[t] / st_) * st_
                    lo20 = np.min(c[t - 20:t])
                    ilo = t - 20 + int(np.argmin(c[t - 20:t]))
                    r_now = rsi14(c, t)
                    div = c[t] <= lo20 and r_now > rsi14(c, ilo) + 2
                    hook = rsi14(c, t - 1) < 30 and r_now > rsi14(c, t - 1)
                    fired = lv <= pre and c[t] < lv and (div or hook)
                elif n == 2:
                    m5a, m5b = np.mean(c[t - 4:t + 1]), np.mean(c[t - 5:t])
                    fired = c[t] > m5a and c[t - 1] > m5b and MG[t, j] > 0 and MG[e0 - 5, j] > 0 and MG[t, j] <= MG[e0 - 5, j] * 0.9
                else:
                    m20a, m20b = np.mean(c[t - 19:t + 1]), np.mean(c[t - 20:t])
                    av = np.mean(V[t - 20:t, j])
                    fired = c[t] > m20a and c[t - 1] <= m20b and V[t, j] >= av * 1.5 and O[t, j] > 0 and C[t, j] / O[t, j] - 1 >= 0.03
                if fired:
                    stt["got"] = n
                    if j in top and t + 1 < T and O[t + 1, j] > 0:  # 當晚在名單上才看得到「今天：第 n 批」
                        stt["buys"].append((t + 1, O[t + 1, j], (0.3, 0.3, 0.4)[n - 1]))
        for j, stt in state.items():
            if stt["buys"]:
                x = sim(j, stt["buys"], **ex)
                if x:
                    rows.append((stt["buys"][0][0] - 1, j, x[0], x[1], x[2]))
    return rows


FIX_STOP = os.environ.get("FIX_STOP") == "1"  # 2026-12-24：crash.plan() 的「跌破這波最低價再低 5% 不再加碼」修正前後比較
STR["大跌撿好股 3-3-4"] = lambda: nightly_rows(dict(stop=0.15, maxd=60))
STR["大跌撿好股（加 F 賣法）"] = lambda: nightly_rows(dict(stop=0.15, half=0.10, trail=0.15, maxd=90))

# 7. 循環股大漲訊號
bands = json.load(open(os.path.join(RD, "..", "cycle_bands.json"), encoding="utf-8"))["bands"]
CYC = [j for j, c in enumerate(CODES) if c in bands]
ylo, yhi = {}, {}
for y in sorted(set(YR)):
    w = YR == y
    ylo[y] = np.nanmin(np.where(w[:, None], LO, np.nan), axis=0)
    yhi[y] = np.nanmax(np.where(w[:, None], HI, np.nan), axis=0)


def avg_band(y):
    p = [y - k for k in range(1, 6)]
    if any(q not in ylo for q in p):
        return None, None
    return np.mean([ylo[q] for q in p], axis=0), np.mean([yhi[q] for q in p], axis=0)


H240, L240 = B.rmax(HI, 240), B.rmin(LO, 240)
L10 = B.rmin(LO, 11)
MINC10 = B.rmin(C, 11)
fi_pos = rsum((FI > 0).astype(float), 5) >= 3
it_ok = (rsum(IT, 10) > 0) & (rsum((IT > 0).astype(float), 5) >= 2)
with np.errstate(invalid="ignore"):
    vol_up = (C / sh(C) - 1 >= 0.04) & (V > 1.5 * AV20)
FLOWN = fi_pos.astype(int) + it_ok.astype(int) + vol_up.astype(int)
TR = np.fmax(HI - LO, np.fmax(np.abs(HI - sh(CF)), np.abs(LO - sh(CF))))
ATR14 = ma(TR, 14)


def cycle_rows(strong_only=False):
    rows = []
    last = np.full(S, -999)
    for t in range(245, T - 2):
        alo, ahi = avg_band(int(YR[t]))
        if alo is None:
            continue
        for j in CYC:
            if not (C[t, j] > 0) or t - last[j] <= 20 or not OK[t, j]:
                continue
            hi, lo = H240[t, j], L240[t, j]
            pos = (MINC10[t, j] - lo) / (hi - lo) * 100 if hi > lo else 50
            bottom = pos <= 35 or (alo[j] == alo[j] and C[t, j] <= alo[j] * 1.15)
            if not bottom:
                continue
            f = FLOWN[t, j]
            if f < (2 if strong_only else 1):
                continue
            c = C[t, j]
            A = ATR14[t, j] if ATR14[t, j] == ATR14[t, j] else c * 0.03
            buy_lo = c - A
            stp = max(min(L10[t, j], c - 1.5 * A, buy_lo * 0.98), c * 0.92)
            tgt = ahi[j] if ahi[j] == ahi[j] and ahi[j] > c * 1.05 else H240[t, j]
            e = t + 1
            if not (O[e, j] > 0):
                continue
            if O[e, j] <= c:
                p = O[e, j]
            elif LO[e, j] <= c:
                p = c
            else:
                continue
            last[j] = t
            x = sim(j, [(e, p, 1.0)], stop=None, stop_px=stp, target=tgt, maxd=60)
            if x:
                rows.append((t, j, x[0], x[1], x[2]))
    return rows


STR["循環股大漲訊號"] = lambda: cycle_rows(False)
STR["循環股（只算強訊號）"] = lambda: cycle_rows(True)


# ---------- 統計 ----------
def summ(rows):
    r = np.array([x[2] for x in rows])
    f = np.array([YR[x[0]] <= 2020 for x in rows])
    ys = {}
    for x in rows:
        ys.setdefault(int(YR[x[0]]), []).append(x[2])
    months = {}
    for x in rows:
        months.setdefault(D[x[0]][:7], []).append(x[2])
    return dict(n=len(r), win=float((r > 0).mean()), avg=float(r.mean()), med=float(np.median(r)),
                fa=float(r[f].mean()) if f.any() else None, ba=float(r[~f].mean()) if (~f).any() else None,
                fw=float((r[f] > 0).mean()) if f.any() else None, bw=float((r[~f] > 0).mean()) if (~f).any() else None,
                y22=float(np.mean(ys[2022])) if 2022 in ys else None, n22=len(ys.get(2022, [])),
                days=float(np.mean([x[3] for x in rows])), worst=float(r.min()),
                months=len(months), good_months=sum(1 for v in months.values() if np.mean(v) > 0),
                years={y: [len(v), float(np.mean(v))] for y, v in sorted(ys.items())})


def cagr(a, b, n):
    return (b / a) ** (250 / n) - 1 if n > 0 and a > 0 else np.nan


def curve_stats(eq):
    e = eq[t0:]
    tt = np.arange(t0, T)
    dd = (e / np.maximum.accumulate(e) - 1).min()
    fr = tt[YR[tt] <= 2020]
    bk = tt[YR[tt] > 2020]
    yrs = {}
    for y in sorted(set(YR[tt])):
        idx = tt[YR[tt] == y]
        prev = idx[0] - 1 if idx[0] > t0 else idx[0]
        yrs[int(y)] = eq[idx[-1]] / eq[prev] - 1
    return dict(cagr=cagr(e[0], e[-1], len(e) - 1), dd=dd, fr=cagr(eq[fr[0]], eq[fr[-1]], len(fr) - 1), bk=cagr(eq[bk[0]], eq[bk[-1]], len(bk) - 1), yrs=yrs)


def port(rows, core=False, seeds=3, slots=10, frac=0.10, per_day=3):
    """core=True：沒用到的錢放 0050（0050 進出不算成本）"""
    by = {}
    for x in rows:
        if x[0] >= t0:
            by.setdefault(x[0], []).append(x)
    res = []
    for s in range(seeds):
        rng = np.random.default_rng(s)
        cash, pos = 1.0, []  # (開始日, 金額, 路徑)
        eq = np.full(T, np.nan)
        for t in range(T):
            if core and t > 0:
                cash *= MC[t] / MC[t - 1]
            keep = []
            for p in pos:
                k = t - p[0]
                if k >= len(p[2]) - 1:
                    cash += p[1] * p[2][-1]
                else:
                    keep.append(p)
            pos = keep
            val = cash + sum(p[1] * p[2][t - p[0]] for p in pos)
            eq[t] = val
            if t in by and len(pos) < slots:
                c = list(by[t])
                rng.shuffle(c)
                for x in c[:per_day]:
                    if len(pos) >= slots:
                        break
                    amt = min(val * frac, cash)
                    if amt <= 0:
                        break
                    cash -= amt
                    pos.append((t, amt, x[4]))
        res.append(curve_stats(eq))
    yrs = {y: float(np.mean([r["yrs"][y] for r in res])) for y in res[0]["yrs"]}
    return dict(cagr=float(np.mean([r["cagr"] for r in res])), dd=float(np.mean([r["dd"] for r in res])),
                fr=float(np.mean([r["fr"] for r in res])), bk=float(np.mean([r["bk"] for r in res])), yrs=yrs)


def main():
    A50 = curve_stats(MC / MC[t0])
    print("資料 %s～%s，比較 %s 起" % (D[0], D[-1], D[t0]))
    print("0050：年化 %+.1f%%、最大跌幅 %.0f%%、前段 %+.1f%%、後段 %+.1f%%、2022 %+.1f%%" % (A50["cagr"] * 100, A50["dd"] * 100, A50["fr"] * 100, A50["bk"] * 100, A50["yrs"][2022] * 100), flush=True)
    res = {}
    only = os.environ.get("ONLY")
    for name, fn in STR.items():
        if only and only not in name:
            continue
        rows = fn()
        if not rows:
            print("・%s：沒有訊號" % name, flush=True)
            continue
        sm = summ(rows)
        p1 = port(rows) if len(rows) >= 20 else None
        p2 = port(rows, core=True) if len(rows) >= 20 else None
        res[name] = dict(trade=sm, port=p1, core=p2)
        print("・%s：%d 筆、勝率 %.0f%%、每筆 %+.2f%%（前段 %+.2f%%／後段 %+.2f%%）、抱 %.0f 天｜資金年化 %s、最大跌幅 %s｜閒錢放 0050 年化 %s｜2022 每筆 %s（%d 筆）、2022 資金 %s" % (
            name, sm["n"], sm["win"] * 100, sm["avg"] * 100, (sm["fa"] or 0) * 100, (sm["ba"] or 0) * 100, sm["days"],
            "%+.1f%%" % (p1["cagr"] * 100) if p1 else "—", "%.0f%%" % (p1["dd"] * 100) if p1 else "—", "%+.1f%%" % (p2["cagr"] * 100) if p2 else "—",
            "%+.1f%%" % (sm["y22"] * 100) if sm["y22"] is not None else "—", sm["n22"], "%+.1f%%" % (p1["yrs"].get(2022, 0) * 100) if p1 else "—"), flush=True)
        # 每筆明細（給之後查）
        with open(os.path.join(OUT, "trades_%s.csv" % name.replace(" ", "_").replace("（", "_").replace("）", "")), "w", encoding="utf-8") as f:
            f.write("訊號日,代號,報酬,天數\n")
            for x in rows:
                f.write("%s,%s,%.4f,%d\n" % (D[x[0]], CODES[x[1]], x[2], x[3]))
    out = os.path.join(OUT, "strat7_result%s.json" % ("_" + only if only else ""))
    json.dump({"a50": A50, "res": res, "data": [D[0], D[-1]]}, open(out, "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

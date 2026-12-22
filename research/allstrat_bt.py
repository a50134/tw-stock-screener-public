"""
allstrat_bt.py - 每一個選股策略（含已停掉的）用同一套方法回測，跟抱 0050 比（2026-12-22 使用者：「目的是要賺錢，就每個選股策略回測檢討」）
資料：hist-data 2014-01～2026-12 全市場上市櫃含已下市；只算 20 日均量 500 張以上、非 ETF（ETF 策略另外）；隔天開盤買、扣成本 0.585%
價格只算股價（0050 也一樣），除權息、減資這類單日漲跌超過 11% 的日子出場
條件照網頁 stock-screener.html 的定義重寫；資料沒有的條件（殖利率、淨值比、ROE、財報健檢、千張大戶、自營商）拿掉並在名稱註明
兩種賣法：A＝12/04～12/19 晚報用的（停損 12%、漲 10% 先賣一半、回落 10%、最多 40 天）；B＝現在晚報 F 用的放寬賣法（回落 15%、最多 90 天）
資金模擬：每筆當時資金 10%、最多 10 檔、一天最多 3 檔、隨機挑（3 個種子平均）、每天用收盤算市值；從 2015-01 起比
用法：python research/allstrat_bt.py hist資料夾（結果另存 research/allstrat_result.json）；閒錢放 0050 的版本：python research/allstrat_core_bt.py hist資料夾
"""
import gzip
import json
import os
import sys

import numpy as np

RD = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RD)
import swing_bt as SW  # noqa: E402
import rules_bt as RB  # noqa: E402

B, R, I = SW.B, SW.R, SW.I
T, S, D = B.T, B.S, B.D
O, HI, LO, C, V = B.O, B.HI, B.LO, B.C, B.V
FI, IT = np.nan_to_num(B.FI), np.nan_to_num(B.IT)
MG = B.MG
OK = B.BASE_OK
CODES = B.CODES
ma = B.ma
lag = B.lag
YR = B.YR
nz = lambda x: np.nan_to_num(x, nan=0.0)  # noqa: E731


def rsum(x, n):
    c = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(nz(x), axis=0)])
    out = np.full(x.shape, np.nan)
    out[n - 1:] = c[n:] - c[:-n]
    return out


def shb(x, k=1):
    out = np.zeros_like(x)
    out[k:] = x[:-k]
    return out


def within(x, k):
    """近 k 天內（含今天）曾經為真"""
    out = x.copy()
    for i in range(1, k):
        out |= shb(x, i)
    return out


def streak(x):
    st = np.zeros(x.shape)
    for t in range(x.shape[0]):
        st[t] = np.where(x[t] > 0, (st[t - 1] if t else 0) + 1, 0)
    return st


MA5, MA20, MA60, MA240 = ma(C, 5), ma(C, 20), ma(C, 60), ma(C, 240)
V20 = ma(V, 20)
AVG20 = lag(V20, 1)


def up_days(m, k):
    u = m > lag(m, 1)
    out = u.copy()
    for i in range(1, k):
        out &= shb(u, i)
    return out


# ---------- 月營收（每月 11 日起用上個月的數字）----------
REV = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
MONTHS = sorted(REV)
IX = {c: i for i, c in enumerate(CODES)}
RM = np.full((len(MONTHS), S), np.nan)
for k, ym in enumerate(MONTHS):
    for c, v in REV[ym].items():
        if c in IX and v:
            RM[k, IX[c]] = v
MI = {m: k for k, m in enumerate(MONTHS)}
pub_m = np.full(T, -1)
for t, d in enumerate(D):
    y, mo, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
    k = y * 12 + mo - 1 - (1 if dd >= 11 else 2)
    ym = "%04d-%02d" % (k // 12, k % 12 + 1)
    pub_m[t] = MI.get(ym, -1)


def mbcast(mm):
    """每個月的 (月數, 股票) 布林 → 每天"""
    out = np.zeros((T, S), bool)
    ok = pub_m >= 0
    out[ok] = mm[pub_m[ok]]
    return out


with np.errstate(divide="ignore", invalid="ignore"):
    RYOY = np.full(RM.shape, np.nan)
    RYOY[12:] = RM[12:] / RM[:-12] * 100 - 100
st3 = np.zeros(RM.shape, bool)
st3[14:] = (RYOY[14:] > 10) & (RYOY[13:-1] > 10) & (RYOY[12:-2] > 10)
REV_S1 = mbcast(st3)  # s1 營收年增連 3 月 >10%
R12 = np.full(RM.shape, np.nan)
for k in range(11, len(MONTHS)):
    R12[k] = RM[k - 11:k + 1].sum(axis=0)
cg = np.full(RM.shape, np.nan)
with np.errstate(divide="ignore", invalid="ignore"):
    cg[35:] = (np.sqrt(R12[35:] / R12[11:-24]) - 1) * 100
REV_CAGR15 = mbcast(cg > 15)  # 林區：近 2 年營收年複合成長 >15%

# ---------- 季財報（Q1 5/16、Q2 8/15、Q3 11/15、Q4 隔年 3/31）----------
FIN = json.load(gzip.open(os.path.join(B.H, "fin.json.gz"), "rt", encoding="utf-8"))
QS = sorted({q for v in FIN.values() for q in v})
QI = {q: k for k, q in enumerate(QS)}
QA = {f: np.full((len(QS), S), np.nan) for f in ("eps", "rev", "gp", "op", "ni")}
for c, qs in FIN.items():
    j = IX.get(c)
    if j is None:
        continue
    for q, v in qs.items():
        for f in QA:
            if v.get(f) is not None:
                QA[f][QI[q], j] = v[f]


def qpub(q):
    y, n = int(q[:4]), q[5:]
    return {"Q1": "%d-05-16" % y, "Q2": "%d-08-15" % y, "Q3": "%d-11-15" % y}.get(n, "%d-03-31" % (y + 1))


QP = [qpub(q) for q in QS]
pub_q = np.full(T, -1)
for t, d in enumerate(D):
    k = -1
    for i, p in enumerate(QP):
        if p <= d:
            k = max(k, i)
    pub_q[t] = k


def qbcast(qm):
    out = np.zeros((T, S), bool) if qm.dtype == bool else np.full((T, S), np.nan)
    ok = pub_q >= 0
    out[ok] = qm[pub_q[ok]]
    return out


E = QA["eps"]
nq = len(QS)
with np.errstate(divide="ignore", invalid="ignore"):
    GM, OM, NM = QA["gp"] / QA["rev"], QA["op"] / QA["rev"], QA["ni"] / QA["rev"]
three = np.zeros((nq, S), bool)
three[1:] = (GM[1:] > GM[:-1]) & (OM[1:] > OM[:-1]) & (NM[1:] > NM[:-1])
THREE_UP = qbcast(three)
ETTM = np.full((nq, S), np.nan)
for k in range(3, nq):
    ETTM[k] = E[k - 3:k + 1].sum(axis=0)
ETTM_PREV = np.full((nq, S), np.nan)
ETTM_PREV[4:] = ETTM[:-4]
EPS_TTM = qbcast(ETTM)
EPS_TTM0 = qbcast(ETTM_PREV)
pos4 = np.zeros((nq, S), bool)
pos4[3:] = (E[3:] > 0) & (E[2:-1] > 0) & (E[1:-2] > 0) & (E[:-3] > 0)
EPS_POS4 = qbcast(pos4)
eyoy = np.full((nq, S), np.nan)
with np.errstate(divide="ignore", invalid="ignore"):
    eyoy[4:] = np.where(E[:-4] > 0, (E[4:] / E[:-4] - 1) * 100, np.where(E[4:] > 0, 999, np.nan))
q2 = np.zeros((nq, S), bool)
q2[5:] = (eyoy[5:] > 25) & (eyoy[4:-1] > 25)
EPSQ2 = qbcast(q2)
ryq = np.full((nq, S), np.nan)
with np.errstate(divide="ignore", invalid="ignore"):
    ryq[4:] = (QA["rev"][4:] / QA["rev"][:-4] - 1) * 100
rq2 = np.zeros((nq, S), bool)
rq2[5:] = (ryq[5:] > 25) & (ryq[4:-1] > 25)
REVQ2 = qbcast(rq2)
# 年度 EPS 連 2 年成長 >25%（用最近兩個完整年度 vs 前一年）
yrs_ok = np.zeros((nq, S), bool)
for k in range(nq):
    if QS[k][5:] != "Q4" or k < 11:
        continue
    y0, y1, y2 = E[k - 11:k - 7].sum(0), E[k - 7:k - 3].sum(0), E[k - 3:k + 1].sum(0)
    with np.errstate(invalid="ignore"):
        ok = (y0 > 0) & (y1 > y0 * 1.25) & (y2 > y1 * 1.25)
    for kk in range(k, min(k + 4, nq)):
        yrs_ok[kk] = ok
EPSY2 = qbcast(yrs_ok)
EPS_LAST = qbcast(E)
with np.errstate(divide="ignore", invalid="ignore"):
    PE = np.where(EPS_TTM > 0, C / EPS_TTM, np.nan)
    EG = np.where(EPS_TTM0 > 0, (EPS_TTM / EPS_TTM0 - 1) * 100, np.nan)

# ---------- 技術指標 ----------
CF = B.ffill(C)
HF, LF = B.ffill(HI), B.ffill(LO)


def kd_arr(h, l, c):
    n = c.shape[0]
    K, Dd = np.full(c.shape, 50.0), np.full(c.shape, 50.0)
    k, d = np.full(c.shape[1], 50.0), np.full(c.shape[1], 50.0)
    hh, ll = B.rmax(h, 9), B.rmin(l, 9)
    for i in range(n):
        hi_, lo_ = (hh[i], ll[i]) if i >= 8 else (np.nanmax(h[:i + 1], 0), np.nanmin(l[:i + 1], 0))
        with np.errstate(invalid="ignore", divide="ignore"):
            rsv = np.where(hi_ > lo_, (c[i] - lo_) / (hi_ - lo_) * 100, 50.0)
        rsv = np.where(np.isnan(rsv), 50.0, rsv)
        k = k * 2 / 3 + rsv / 3
        d = d * 2 / 3 + k / 3
        K[i], Dd[i] = k, d
    return K, Dd


KK, KDD = kd_arr(HF, LF, CF)
KD_UP = KK > KDD
kc = KD_UP & ~shb(KD_UP)


def kd_cross_within(kmax, k):
    x = kc & (KK < kmax)
    return within(x, k)


def tf_groups(keyf):
    g, cur = [], None
    for i, d in enumerate(D):
        kk = keyf(d)
        if kk != cur:
            g.append([i, i])
            cur = kk
        else:
            g[-1][1] = i
    return g


import datetime  # noqa: E402


def wk(d):
    x = datetime.date.fromisoformat(d)
    return (x - datetime.timedelta(days=x.weekday())).isoformat()


def mtf(keyf):
    g = tf_groups(keyf)
    h = np.array([np.nanmax(HF[a:b + 1], 0) for a, b in g])
    l = np.array([np.nanmin(LF[a:b + 1], 0) for a, b in g])
    c = np.array([CF[b] for a, b in g])
    K, Dd = kd_arr(h, l, c)
    up = np.zeros((T, S), bool)
    cross = np.zeros((T, S), bool)
    for j, (a, b) in enumerate(g):
        if j < 10:
            continue
        u = K[j] > Dd[j]
        if j >= 1:
            cross[b] = u & ~(K[j - 1] > Dd[j - 1])
        e = g[j + 1][1] if j + 1 < len(g) else T - 1
        up[b:e + 1] = u
    return up, cross


W_UP, W_CROSS = mtf(wk)
M_UP, _ = mtf(lambda d: d[:7])
Q_UP, _ = mtf(lambda d: d[:4] + "Q" + str((int(d[5:7]) - 1) // 3))
MTF = KD_UP * 1 + W_UP * 2 + M_UP * 3 + Q_UP * 4


def ema(x, n):
    a = 2 / (n + 1)
    out = np.full(x.shape, np.nan)
    cur = x[0].astype(float).copy()
    for i in range(x.shape[0]):
        xi = x[i]
        cur = np.where(np.isnan(cur), xi, np.where(np.isnan(xi), cur, cur * (1 - a) + xi * a))
        out[i] = cur
    return out


DIF = ema(CF, 12) - ema(CF, 26)
SIG = ema(DIF, 9)
mu = DIF > SIG
MACD_X = mu & ~shb(mu)


def dmi():
    n = 14
    P, M, A = (np.full((T, S), np.nan) for _ in range(3))
    tr = pd = md = np.zeros(S)
    adx = np.full(S, np.nan)
    dxs = []
    for i in range(1, T):
        up = HF[i] - HF[i - 1]
        dn = LF[i - 1] - LF[i]
        t_ = np.fmax(HF[i] - LF[i], np.fmax(np.abs(HF[i] - CF[i - 1]), np.abs(LF[i] - CF[i - 1])))
        p = np.where((up > dn) & (up > 0), up, 0)
        m = np.where((dn > up) & (dn > 0), dn, 0)
        t_, p, m = nz(t_), nz(p), nz(m)
        if i <= n:
            tr, pd, md = tr + t_, pd + p, md + m
        else:
            tr, pd, md = tr - tr / n + t_, pd - pd / n + p, md - md / n + m
        if i < n:
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            pdi = np.where(tr > 0, pd / tr * 100, 0)
            mdi = np.where(tr > 0, md / tr * 100, 0)
            dx = np.where(pdi + mdi > 0, np.abs(pdi - mdi) / (pdi + mdi) * 100, 0)
        if len(dxs) < n:
            dxs.append(dx)
            if len(dxs) == n:
                adx = np.mean(dxs, axis=0)
        else:
            adx = (adx * (n - 1) + dx) / n
        P[i], M[i], A[i] = pdi, mdi, adx
    return P, M, A


PDI, MDI, ADX = dmi()
SD20 = np.sqrt(np.maximum(ma(C * C, 20) - MA20 ** 2, 0))
BBU = MA20 + 2 * SD20
with np.errstate(invalid="ignore", divide="ignore"):
    BBW = (BBU - MA20) * 2 / MA20 * 100
    BBSLOPE = (BBU / lag(BBU, 1) - 1) * 100
    PCTB = (C - (2 * MA20 - BBU)) / (2 * (BBU - MA20))
bbmin10 = np.full((T, S), np.nan)
for t in range(30, T):
    bbmin10[t] = np.nanmin(BBW[t - 10:t], axis=0)


def rk(score, valid, top):
    """每天依 score 由大到小排名，回傳前 top 名的布林"""
    out = np.zeros((T, S), bool)
    for t in range(T):
        v = np.where(valid[t], score[t], np.nan)
        idx = np.where(~np.isnan(v))[0]
        if len(idx) == 0:
            continue
        o = idx[np.argsort(-v[idx])][:top]
        out[t, o] = True
    return out


# 穩健動能（s19）：(c[t-5]/c[t-125]-1)/日報酬標準差（近 120 天）；c≥10、20 日均量>500、外資 20 日買超
dr = CF / lag(CF, 1) - 1
dr = np.where(B.JUMP, 0, dr)
SDR = np.sqrt(np.maximum(ma(dr * dr, 120) - ma(dr, 120) ** 2, 0))
with np.errstate(invalid="ignore", divide="ignore"):
    VAM = (lag(CF, 5) / lag(CF, 125) - 1) / SDR
VAM_TOP = rk(VAM, (C >= 10) & (V20 > 500) & (rsum(FI, 20) > 0), 15)
# CGO（s28）
cv = rsum(np.where((C > 0) & (V > 0), C * V, 0), 250)
vv = rsum(np.where((C > 0) & (V > 0), V, 0), 250)
with np.errstate(invalid="ignore", divide="ignore"):
    CGO = (C / (cv / vv) - 1) * 100
HI60C = B.rmax(C, 60)
NEAR_HI = C >= HI60C * 0.95
CGO_TOP = rk(CGO, (CGO >= 20) & NEAR_HI & (AVG20 >= 500), 10)
# 投信 10 日買超排名前 20
IT10 = rsum(IT, 10)
IT_TOP20 = rk(IT10, IT10 > 0, 20)
# 季底作帳期：距季底 3～30 天
qe_days = np.zeros(T)
for t, d in enumerate(D):
    x = datetime.date.fromisoformat(d)
    cands = [datetime.date(x.year, m, dd) for m, dd in ((3, 31), (6, 30), (9, 30), (12, 31))] + [datetime.date(x.year + 1, 3, 31)]
    qe = min(c for c in cands if c >= x)
    qe_days[t] = (qe - x).days
QEND = np.repeat(((qe_days >= 3) & (qe_days <= 30))[:, None], S, axis=1)
# 低基期：近 240 日高低區間的位置
H240, L240 = B.rmax(HI, 240), B.rmin(LO, 240)
with np.errstate(invalid="ignore", divide="ignore"):
    POS240 = np.where(H240 > L240, (C - L240) / (H240 - L240) * 100, 50)
NEWHI60 = C >= lag(B.rmax(C, 59), 1)
VOLX15 = V > 1.5 * lag(ma(V, 20), 1)
HI60b = B.rmax(C, 61)
DROP60 = C <= HI60b * 0.8
L60 = B.rmin(LO, 60)
NEARLOW8 = C <= L60 * 1.08
FI_TURN = (lag(rsum(FI, 5), 1) < 0) & (FI > 0)
with np.errstate(invalid="ignore", divide="ignore"):
    MGD10 = (MG / lag(MG, 10) - 1) * 100
MG_DOWN2 = MGD10 < -2
LISTED = np.array([(SW.B.META["names"].get(c) or ["", ""])[1] == "上市" for c in CODES])[None, :]
V_MKT = np.repeat(np.ones(S, bool)[None, :], T, axis=0)
FI5, IT5 = rsum(FI, 5), rsum(IT, 5)
with np.errstate(invalid="ignore", divide="ignore"):
    FIR20 = rsum(FI, 20) / rsum(V, 20) * 100
    ITR20 = rsum(IT, 20) / rsum(V, 20) * 100
    ITR10 = rsum(IT, 10) / rsum(V, 10) * 100
    fr = FI / V * 100
FI_LADDER = ((fr > 20) & (FI > 1000)) | ((fr > 15) & (FI > 2000)) | ((fr > 8) & (FI > 4000))
mc = B.MC
m5 = np.full(T, np.nan)
m5[5:] = mc[5:] / mc[:-5] - 1
MMA20 = ma(mc[:, None], 20)[:, 0]
MKT_BELOW20 = np.repeat((mc < MMA20)[:, None], S, axis=1)
CRASH = np.repeat((m5 <= -0.06)[:, None], S, axis=1)
crash30 = np.zeros(T, bool)
for t in np.nonzero(m5 <= -0.06)[0]:
    crash30[t:t + 30] = True
CRASH30 = np.repeat(crash30[:, None], S, axis=1)

# 循環股：cycle_bands.json 的代號；股價 ≤ 前 5 個完整年度每年最低價平均 ×1.10
cyc_codes = json.load(open(os.path.join(RD, "..", "cycle_bands.json"), encoding="utf-8"))["bands"].keys()
CYCJ = np.array([c in cyc_codes for c in CODES])
ylow = {}
for y in sorted(set(YR)):
    ylow[y] = np.nanmin(np.where((YR == y)[:, None], LO, np.nan), axis=0)
CYC_LOW = np.zeros((T, S), bool)
for y in sorted(set(YR)):
    prev = [ylow.get(y - k) for k in range(1, 6)]
    if any(p is None for p in prev):
        continue
    avg = np.mean(prev, axis=0)
    CYC_LOW[YR == y] = (C[YR == y] <= avg * 1.10) & CYCJ[None, :]

F = RB.sig  # F 訊號（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線）

# ---------- 策略 ----------
ST = {}
ST["s1 營收成長＋外資連買"] = REV_S1 & (streak(FI) >= 3) & (AVG20 > 1000)
s2 = (rsum((IT > 0).astype(float), 10) >= 6) & (ITR10 > 2) & (C > MA20) & (POS240 <= 60)
ST["s2 投信認養股"] = s2
c3 = [NEWHI60, VOLX15, (MA5 > MA20) & (MA20 > MA60), (FI5 + IT5) > 0]
ST["s3 量價突破（4 項中 3 項）"] = sum(x.astype(int) for x in c3) >= 3
ST["s4 高殖利率低本益比（缺殖利率，只測本益比<15＋季線上）"] = (PE <= 15) & (C > MA60)
s5 = THREE_UP & (FI5 > 0) & (IT5 > 0) & up_days(MA20, 3)
ST["s5 三率三升＋土洋合作"] = s5
c6 = [NEARLOW8, kd_cross_within(40, 3), within(MACD_X, 5), FI_TURN, MG_DOWN2]
s6 = sum(x.astype(int) for x in c6) >= 3
ST["s6 低檔轉強（5 項中 3 項）"] = s6
ST["s8 布林開口三訊號"] = (bbmin10 < 5) & (BBSLOPE > 1) & ((FI5 + IT5) > 0) & (BBW <= 20)
W5 = within(W_CROSS, 5)
ST["s10 羅威週KD多空比"] = W_CROSS & (MTF >= 5)
ST["s11 三率三升＋土洋合作＋週KD金叉"] = s5 & W5 & (MTF >= 5)
ST["s12 低檔轉強＋週KD金叉"] = s6 & W5 & (MTF >= 5)
ST["s13 彼得林區選股法"] = (PE < 15) & (EPS_TTM > 1) & REV_CAGR15 & (EG > 10) & (C >= 8)
ST["s16 跌深＋外資回補"] = DROP60 & (C > MA20) & (lag(C, 1) <= lag(MA20, 1)) & (rsum((FI > 0).astype(float), 5) >= 3) & (FI5 > 0)
ST["s18 循環股平均低點分批買"] = CYC_LOW
ST["s19 穩健動能＋外資買超（缺財報健檢）"] = VAM_TOP
s21 = (C / lag(C, 60) > 1.2) & (LO <= MA20 * 1.01) & (C >= MA20) & (ma(V, 5) / V20 < 0.7) & up_days(MA20, 1) & (C > MA60) & (rsum(FI, 20) > 0)
ST["s21 強勢股回檔月線量縮（缺財報健檢）"] = s21
ST["s9 投信作帳＋穩健動能／強勢回檔（缺財報健檢）"] = QEND & IT_TOP20 & (C > MA20) & up_days(MA20, 1) & (within(VAM_TOP, 5) | within(s21, 5))
ST["s20 CAN SLIM 成長股（缺 ROE、財報健檢）"] = EPSQ2 & EPSY2 & REVQ2 & (EPS_LAST > 0.75) & ((rsum(FI, 20) + rsum(IT, 20)) > 0) & ((rsum(FI, 60) + rsum(IT, 60)) > 0) & (PDI > 30) & (MDI < 20)
ST["s22 強勢股趨勢＋KD 時機（缺財報健檢）"] = (PDI > MDI) & (ADX > 25) & (ADX > lag(ADX, 3)) & kd_cross_within(80, 3) & (C > MA20) & up_days(MA20, 3)
ST["s23 短中線強勢股（缺千張大戶）"] = (PDI > 30) & (MDI < 20) & (PDI > ADX) & (ADX > MDI) & (PCTB > 1) & (BBW <= 20) & KD_UP & W_UP & M_UP & (MA5 > MA20)
ST["s26 法人買超優勢（外資含自營商）"] = (FIR20 > 8) & (ITR20 > 2) & FI_LADDER & (rsum(FI, 60) > 0) & (rsum(IT, 60) > 0) & LISTED
ST["s28 帳上賺錢股（CGO）"] = CGO_TOP
ST["s29 營收獲利訊號 F（現在晚報）"] = F
# 大跌類
import kline_bt as KL  # noqa: E402
ST["跌深晨星（0050 月線下）"] = KL.morning & KL.low_zone & MKT_BELOW20
wd = CRASH & (C < MA240 * 0.8)
ST["急跌日弱勢股抄底"] = wd
ST["好公司跌深抄底（簡化：沒等第 1 批訊號）"] = EPS_POS4 & (EPS_TTM > EPS_TTM0) & (C <= B.rmax(C, 250) * 0.75)
ST["大跌撿好股（簡化：一次買、沒分 3 批）"] = CRASH30 & EPS_POS4 & (lag(C, 5) > lag(MA60, 5)) & (C / lag(C, 5) - 1 <= -0.10)
ST["飆股前兆"] = SW.ROCKET


def evs(mask, gap=10, base=OK):
    m = KL.thin(mask & base, gap)
    pm = np.vstack([np.zeros((1, S), bool), m[:-1]])
    on = m & ~pm
    return [(t, j) for t in range(T - 45) for j in np.nonzero(on[t])[0]]


def trades(ev, **kw):
    out = []
    for t, j in ev:
        r, d = R.sim(t, j, **kw)
        if not np.isnan(r):
            out.append((t, j, r, d))
    return out


EX_A = dict()  # 停損 12%、漲 10% 先賣一半、回落 10%、最多 40 天
EX_B = dict(trail=0.15, maxd=90)
t0 = 260
m = B.ffill(mc[:, None])[:, 0]
eq50 = m / m[t0]
A50 = SW.curve_stats(eq50, t0)


def summ(rows):
    if not rows:
        return None
    r = np.array([x[2] for x in rows])
    ys = {}
    for x in rows:
        ys.setdefault(int(YR[x[0]]), []).append(x[2])
    f = np.array([YR[x[0]] <= 2020 for x in rows])
    r26 = np.array([x[2] for x in rows if YR[x[0]] == 2026])
    return dict(n=len(r), win=(r > 0).mean(), avg=r.mean(), fw=(r[f] > 0).mean() if f.any() else np.nan, fa=r[f].mean() if f.any() else np.nan,
                bw=(r[~f] > 0).mean() if (~f).any() else np.nan, ba=r[~f].mean() if (~f).any() else np.nan,
                y_good=sum(1 for v in ys.values() if np.mean(v) > 0), y_n=len(ys), n26=len(r26), w26=(r26 > 0).mean() if len(r26) else np.nan,
                a26=r26.mean() if len(r26) else np.nan, worst=r.min(), y22=np.mean(ys[2022]) if 2022 in ys else np.nan)


def portfolio(rows, seeds=3):
    if len(rows) < 30:
        return None
    eqs = SW.port([x for x in rows if x[0] >= t0], seeds=seeds)
    st = [SW.curve_stats(e, t0) for e in eqs]
    yrs = {y: np.mean([x[4][y] for x in st]) for y in st[0][4]}
    win = sum(1 for y, v in yrs.items() if y in A50[4] and v > A50[4][y])
    return dict(cagr=np.nanmean([x[0] for x in st]), dd=np.nanmean([x[1] for x in st]), fr=np.nanmean([x[2] for x in st]),
                bk=np.nanmean([x[3] for x in st]), beat=win, ny=len(yrs), yrs=yrs)


def main():
    print("資料：%s～%s；比較期間 %s 起\n" % (D[0], D[-1], D[t0]))
    print("0050 一直抱（只算股價）：年化 %+.1f%%、最大跌幅 %.0f%%｜前段 %+.1f%%、後段 %+.1f%%" % (A50[0] * 100, A50[1] * 100, A50[2] * 100, A50[3] * 100))
    print("0050 各年：" + "、".join("%d %+.0f%%" % (y, v * 100) for y, v in sorted(A50[4].items())))
    res = {}
    # 對照：隨便買（每天隨機抽 1% 的合格股票）
    rng = np.random.default_rng(0)
    rnd = (rng.random((T, S)) < 0.01)
    allm = dict(ST)
    allm["對照：隨便買"] = rnd
    for name, mk in allm.items():
        ev = evs(mk, gap=0 if name.startswith("對照") else 10)
        ra, rb = trades(ev, **EX_A), trades(ev, **EX_B)
        if name == "飆股前兆":
            rr = SW.trades(ev, lambda t, j: SW.sim_rocket(t, j, 40))
            res[name + "（自己的賣法 40 天）"] = dict(a=summ(rr), pa=portfolio(rr))
        res[name] = dict(a=summ(ra), b=summ(rb), pa=portfolio(ra), pb=portfolio(rb))
        x, pb = res[name]["b"], res[name]["pb"]
        print("・%s：%s" % (name, ("%d 筆、B 賣法勝率 %d%%、每筆 %+.2f%%、資金年化 %s、最大跌幅 %s" % (
            x["n"], round(x["win"] * 100), x["avg"] * 100, ("%+.1f%%" % (pb["cagr"] * 100)) if pb else "—", ("%.0f%%" % (pb["dd"] * 100)) if pb else "—")) if x else "沒有訊號"), flush=True)
    json.dump({"a50": {"cagr": A50[0], "dd": A50[1], "fr": A50[2], "bk": A50[3], "yrs": A50[4]}, "res": res},
              open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "allstrat_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

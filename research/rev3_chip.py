"""
research/rev3_chip.py - 營收連 3 個月成長再搭籌碼、技術指標，看勝率能不能到 70%（2026-12-24 使用者：可以搭配籌碼或技術指標回測，測到勝率高於70%或更高）
起點兩個：
  P0＝營收連 3 個月年增 10%＋連 3 個月月增（使用者說的「營收 3 個月增加」）
  P1＝P0＋營益率比去年同季高＋離 60 天高點 10% 內（rev3_bt 最好的一組）
方法跟 rev3_bt.py／strat7_bt.py 一樣；目標是勝率，所以用前段（2015～2020）勝率挑指標、後段（2021～2026）驗證
另外測賣法：勝率高低大多是賣法決定的，同一組買點換賣法看勝率和年化怎麼變
用法：python research/rev3_chip.py hist資料夾 輸出資料夾
"""
import glob
import gzip
import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_bt as R3  # noqa: E402

S7, B = R3.S7, R3.B
T, S, D, YR = R3.T, R3.S, R3.D, R3.YR
C, O, V, HI, LO = R3.C, R3.O, R3.V, S7.HI, S7.LO
FI, IT, MG = R3.FI, R3.IT, R3.MG
sh, ma, rsum = R3.sh, R3.ma, R3.rsum
MA5, MA20, MA60, MA240 = R3.MA5, R3.MA20, R3.MA60, R3.MA240
AV20, OK, MC = S7.AV20, S7.OK, S7.MC
A = R3.ADD
base = R3.R["base"]
M3 = A["連3個月月增"]
P0 = base & M3
P1 = P0 & A["營益率比去年同季高"] & A["離60天高點10%內"]

# ---------- 借券 ----------
IXc = {c: i for i, c in enumerate(B.CODES)}
DIX = {d: i for i, d in enumerate(D)}
SB = np.full((T, S), np.nan)
for f in glob.glob(os.path.join(B.H, "sbl_*.json.gz")):
    for d, rows in json.load(gzip.open(f, "rt", encoding="utf-8")).items():
        t = DIX.get(d)
        if t is None:
            continue
        for c, v in rows.items():
            j = IXc.get(c)
            if j is not None and v is not None:
                SB[t, j] = v


def ema(x, n):
    out = np.full(x.shape, np.nan)
    a = 2 / (n + 1)
    prev = np.full(x.shape[1:], np.nan)
    for t in range(x.shape[0]):
        cur = x[t]
        prev = np.where(np.isnan(prev), cur, np.where(np.isnan(cur), prev, a * cur + (1 - a) * prev))
        out[t] = prev
    return out


CF = S7.CF
with np.errstate(invalid="ignore", divide="ignore"):
    # KD(9)
    h9, l9 = B.rmax(HI, 9), B.rmin(LO, 9)
    rsv = np.where(h9 > l9, (CF - l9) / (h9 - l9) * 100, 50)
    K = np.full((T, S), 50.0)
    Dd = np.full((T, S), 50.0)
    for t in range(1, T):
        r = np.nan_to_num(rsv[t], nan=50)
        K[t] = K[t - 1] * 2 / 3 + r / 3
        Dd[t] = Dd[t - 1] * 2 / 3 + K[t] / 3
    # RSI14（Wilder 近似：14 天漲跌合計）
    dlt = CF - sh(CF)
    up, dn = rsum(np.maximum(dlt, 0), 14), rsum(np.maximum(-dlt, 0), 14)
    RSI = np.where(dn > 0, 100 - 100 / (1 + up / dn), 100)
    # MACD
    dif = ema(CF, 12) - ema(CF, 26)
    hist = dif - ema(dif, 9)
    # 布林
    sd20 = np.sqrt(np.maximum(ma(CF ** 2, 20) - MA20 ** 2, 0))
    pb = np.where(sd20 > 0, (C - (MA20 - 2 * sd20)) / (4 * sd20), np.nan)
    bias = C / MA20 - 1
    HI20p = sh(B.rmax(HI, 20))
    inst5 = rsum(FI + IT, 5)
    pw = np.where(AV20 > 0, inst5 / AV20, np.nan)
    pw_top = np.zeros((T, S), bool)
    for t in range(60, T):
        m = OK[t] & ~np.isnan(pw[t])
        if m.sum() > 50:
            pw_top[t] = m & (pw[t] >= np.nanpercentile(pw[t][m], 80))
    mk60 = ma(MC[:, None], 60)[:, 0]
    mk20 = ma(MC[:, None], 20)[:, 0]
    rep = lambda x: np.repeat(np.asarray(x)[:, None], S, axis=1)  # noqa: E731
    IND = {
        # 籌碼
        "外資5日買超": rsum(FI, 5) > 0,
        "投信5日買超": rsum(IT, 5) > 0,
        "外資投信5日都買超": (rsum(FI, 5) > 0) & (rsum(IT, 5) > 0),
        "投信連買3天": rsum((IT > 0).astype(float), 3) >= 3,
        "外資連買5天": rsum((FI > 0).astype(float), 5) >= 5,
        "外資20日買超": rsum(FI, 20) > 0,
        "法人買超力道前20%": pw_top,
        "融資5日減少": A["融資5天減少"],
        "融資20日減少": (MG > 0) & (sh(MG, 20) > 0) & (MG < sh(MG, 20)),
        "借券5日減少": (SB >= 0) & (sh(SB, 5) > 0) & (SB < sh(SB, 5)),
        "借券20日減少": (SB >= 0) & (sh(SB, 20) > 0) & (SB < sh(SB, 20)),
        # 技術
        "KD多方(K>D、K<80)": (K > Dd) & (K < 80),
        "KD未過熱(K<80)": K < 80,
        "RSI 50～70": (RSI >= 50) & (RSI <= 70),
        "RSI<70": RSI < 70,
        "MACD柱>0": hist > 0,
        "MACD柱翻紅上升": (hist > 0) & (hist > sh(hist)),
        "布林%b 0.5～1": (pb >= 0.5) & (pb <= 1),
        "離月線5%內(不過熱)": (bias >= 0) & (bias <= 0.05),
        "離月線10%內": (bias >= 0) & (bias <= 0.10),
        "量縮(低於20日均量)": V < AV20,
        "突破20日高": C > HI20p,
        "站上5日線": C > MA5,
        "季線上揚": MA60 > sh(MA60, 10),
        "年線上揚": MA240 > sh(MA240, 20),
        "5日漲幅≤3%": R3.r5 <= 0.03,
        "離60天高點5%內": C >= R3.HI60 * 0.95,
        # 大盤
        "0050站上季線": rep(MC > mk60),
        "0050季線上揚": rep(mk60 > np.concatenate([np.full(10, np.nan), mk60[:-10]])),
        "0050站上月線": rep(MC > mk20),
    }


def run(name, mask, full=False, seeds=3):
    return R3.run(name, mask, full=full) if not full or seeds == 3 else None


def full10(name, mask, ex=None):
    rows = rows_ex(mask, ex) if ex else R3.rows_of(mask)
    if len(rows) < 30:
        return None
    sm = S7.summ(rows)
    f, b = R3.seg(rows, 2015, 2020), R3.seg(rows, 2021, 2026)
    p = S7.port(rows, core=True, seeds=10)
    yw = {}
    for x in rows:
        yw.setdefault(int(YR[x[0]]), []).append(x[2] > 0)
    yw = {y: [len(v), float(np.mean(v))] for y, v in sorted(yw.items())}
    a50 = S7.curve_stats(MC / MC[S7.t0])
    beat = sum(1 for y in p["yrs"] if p["yrs"][y] >= a50["yrs"][y] - 0.005)
    r = dict(name=name, n=sm["n"], win=sm["win"], avg=sm["avg"], med=sm["med"], fn=f[0], fw=f[1], fa=f[2], bn=b[0], bw=b[1], ba=b[2],
             core=p["cagr"], core_fr=p["fr"], core_bk=p["bk"], core_dd=p["dd"], core_yrs=p["yrs"], beat=beat, year_win=yw, days=sm["days"],
             months=sm["months"])
    print("・%s：%d 筆 勝率 %.0f%% 每筆 %+.2f%% 抱 %.0f 天｜前 %d 筆 %.0f%% %+.2f%%／後 %d 筆 %.0f%% %+.2f%%｜閒錢放0050 %+.1f%%（前 %+.1f%%／後 %+.1f%%、跌 %.0f%%）%d/12 年贏｜出現在 %d 個月\n   每年勝率：%s" % (
        name, r["n"], r["win"] * 100, r["avg"] * 100, r["days"], f[0], f[1] * 100, f[2] * 100, b[0], b[1] * 100, b[2] * 100,
        r["core"] * 100, r["core_fr"] * 100, r["core_bk"] * 100, r["core_dd"] * 100, beat, r["months"],
        " ".join("%d %d筆%.0f%%" % (y, v[0], v[1] * 100) for y, v in yw.items())), flush=True)
    return r


# ---------- 賣法 ----------
EXITS = {
    "現行 F 賣法（停損12%、漲10%賣一半、回落15%、90天）": dict(stop=0.12, half=0.10, trail=0.15, maxd=90),
    "停損放寬到20%": dict(stop=0.20, half=0.10, trail=0.15, maxd=90),
    "漲7%先賣一半": dict(stop=0.12, half=0.07, trail=0.15, maxd=90),
    "漲5%先賣一半": dict(stop=0.12, half=0.05, trail=0.15, maxd=90),
    "漲5%全賣、停損15%、60天": dict(stop=0.15, tgt=0.05, maxd=60),
    "漲8%全賣、停損15%、60天": dict(stop=0.15, tgt=0.08, maxd=60),
    "停損20%＋漲5%先賣一半": dict(stop=0.20, half=0.05, trail=0.15, maxd=90),
}
EC = {}


def rows_ex(mask, ex):
    key = json.dumps(ex, sort_keys=True)
    cache = EC.setdefault(key, {})
    rows = []
    for t, j in S7.ev_list(mask, 10):
        if (t, j) not in cache:
            en = S7.entry_open(t, j)
            x = None
            if en:
                kw = dict(ex)
                tg = kw.pop("tgt", None)
                if tg:
                    kw["target"] = en[1] * (1 + tg)
                x = S7.sim(j, [(en[0], en[1], 1.0)], **kw)
            cache[(t, j)] = (t, j, x[0], x[1], x[2]) if x else None
        if cache[(t, j)]:
            rows.append(cache[(t, j)])
    return rows


def main():
    out = {"single": {}, "combo": [], "final": [], "exits": []}
    pools = {"P0 營收連3月年增＋連3月月增": P0, "P1 再加營益率＋離高點10%內": P1}
    picks = {}
    for pn, pm in pools.items():
        b0 = R3.run(pn, pm)
        sing = []
        for nm, m in IND.items():
            r = R3.run("%s｜＋%s" % (pn[:2], nm), pm & m)
            if r:
                r["key"] = nm
                sing.append(r)
        out["single"][pn] = [b0] + sing
        good = [r for r in sing if r["fn"] >= 150 and r["fw"] > b0["fw"]]
        good.sort(key=lambda r: -r["fw"])
        picks[pn] = [r["key"] for r in good[:10]]
        print("前段勝率挑出（%s）：%s" % (pn[:2], picks[pn]), flush=True)
    combos = []
    for pn, pm in pools.items():
        for k in (2, 3):
            for ks in itertools.combinations(picks[pn], k):
                m = pm.copy()
                for x in ks:
                    m &= IND[x]
                r = R3.run("%s｜＋%s" % (pn[:2], "＋".join(ks)), m)
                if r:
                    r["pool"], r["keys"] = pn, list(ks)
                    combos.append(r)
    out["combo"] = combos
    # 前段勝率最高（前段至少 80 筆）的 10 組，算完整
    cand = sorted([r for r in combos if r["fn"] >= 80], key=lambda r: -r["fw"])[:10]
    print("\n===== 完整（10 種子、閒錢放 0050、每年勝率） =====", flush=True)
    for pn, pm in pools.items():
        out["final"].append(full10(pn, pm))
    for r in cand:
        m = pools[r["pool"]].copy()
        for x in r["keys"]:
            m &= IND[x]
        q = full10("%s｜＋%s" % (r["pool"][:2], "＋".join(r["keys"])), m)
        if q:
            q["pool"], q["keys"] = r["pool"], r["keys"]
            out["final"].append(q)
    # 換賣法：P0、P1、完整前 3 組（依前段勝率）
    print("\n===== 換賣法 =====", flush=True)
    tops = sorted([q for q in out["final"][2:] if q], key=lambda q: -q["fw"])[:3]
    ents = [(pn, pm) for pn, pm in pools.items()]
    for q in tops:
        m = pools[q["pool"]].copy()
        for x in q["keys"]:
            m &= IND[x]
        ents.append(("%s｜＋%s" % (q["pool"][:2], "＋".join(q["keys"])), m))
    for en, m in ents:
        for xn, ex in EXITS.items():
            q = full10("%s【%s】" % (en, xn), m, ex=ex)
            if q:
                q["entry"], q["exit"] = en, xn
                out["exits"].append(q)
    json.dump(out, open(os.path.join(R3.OUT, "rev3_chip_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

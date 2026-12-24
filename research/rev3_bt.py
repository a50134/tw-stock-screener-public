"""
research/rev3_bt.py - 「營收連 3 個月年增」再加哪些指標，勝率會提高、能不能贏抱 0050（2026-12-24 使用者：那再增加幾個指標讓勝率提高）
基底＝營收連 3 個月年增 10% 以上（跟 analysis.py 寫進理由的條件一樣），每月 11 日起用最新一個月營收判斷
資料、買法、資金算法都跟 strat7_bt.py 一樣（直接 import）：hist-data 2014～2026 全市場含已下市、均量 500 張以上、非 ETF、扣成本 0.585%；
  訊號隔天開盤買（開高 3% 以上不買）；賣法＝F 的賣法（停損 12%、漲 10% 先賣一半、從最高回落 15%、最多 90 天）；
  每筆 10%、最多 10 檔、一天最多 3 檔、隨機挑 3 次平均、2015-01 起；「閒錢放 0050」＝平常抱 0050、訊號才拿 10% 買
防過度擬合：先只用前段（2015～2020）挑指標，再看後段（2021～2026）有沒有一樣好
用法：python research/rev3_bt.py hist資料夾 輸出資料夾
"""
import bisect
import gzip
import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strat7_bt as S7  # noqa: E402
import funnel3_bt as F3  # noqa: E402
import boll_combo_bt as BC  # noqa: E402

B = S7.B
T, S, D, C, O, V = S7.T, S7.S, S7.D, S7.C, S7.O, S7.V
YR = S7.YR
OUT = S7.OUT
IX = {c: i for i, c in enumerate(B.CODES)}
sh = S7.sh
ma = S7.ma


def ym_add(y, m, k):
    n = y * 12 + (m - 1) + k
    return n // 12, n % 12 + 1


# ---------- 月營收特徵（每月 11 日起生效） ----------
def rev_masks(conds):
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    get = lambda y, mo, c: (rev.get("%04d-%02d" % (y, mo)) or {}).get(c)  # noqa: E731
    out = {k: np.zeros((T, S), bool) for k in conds}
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

            def yo(q):
                a, b = get(*ym_add(y, mo, -q), c), get(*ym_add(y - 1, mo, -q), c)
                return a / b - 1 if a and b and a > 0 and b > 0 else None
            y0, y1, y2 = yo(0), yo(1), yo(2)
            if None in (y0, y1, y2):
                continue
            prev = [get(*ym_add(y, mo, -q), c) for q in range(1, 12)]
            f = {"y0": y0, "y1": y1, "y2": y2, "hi12": None not in prev and v > max(prev),
                 "m3": None not in prev[:3] and v > prev[0] > prev[1] > prev[2]}
            for name, cond in conds.items():
                if cond(f):
                    out[name][t0:t1, j] = True
    return out


def ok(a, b, r):
    return a is not None and b is not None and a > 0 and b > 0 and a >= b * (1 + r)


R = rev_masks({
    "base": lambda f: min(f["y0"], f["y1"], f["y2"]) > 0.10,
    "base0": lambda f: min(f["y0"], f["y1"], f["y2"]) > 0,
    "y20": lambda f: min(f["y0"], f["y1"], f["y2"]) >= 0.20,
    "y30": lambda f: min(f["y0"], f["y1"], f["y2"]) >= 0.30,
    "accel": lambda f: f["y0"] > f["y1"] > f["y2"],
    "hi12": lambda f: f["hi12"],
    "m3": lambda f: f["m3"],
})
FIN = {
    "EPS年增20%": BC.f_eps,
    "EPS為正": F3.fin_mask(lambda f: f["eps"] is not None and f["eps"] > 0),
    "近四季EPS比前四季多": F3.fin_mask(lambda f: ok(f["ttm"], f["ttm_ly"], 0.0)),
    "毛利率比去年同季高": F3.fin_mask(lambda f: f["gm"] is not None and f["gm_ly"] is not None and f["gm"] > f["gm_ly"]),
    "毛利率連2季改善": F3.fin_mask(lambda f: None not in (f["gm"], f["gm_p"], f["gm_pp"]) and f["gm"] > f["gm_p"] > f["gm_pp"]),
    "營益率比去年同季高": F3.fin_mask(lambda f: f["om"] is not None and f["om_ly"] is not None and f["om"] > f["om_ly"] and f["om"] > 0),
}

# ---------- 技術、籌碼、大盤 ----------
MA5, MA20, MA60, MA240 = S7.MA5, S7.MA20, ma(C, 60), S7.MA240
CF = S7.CF
FI, IT, MG = S7.FI, S7.IT, S7.MG
rsum = S7.rsum
HI60 = B.rmax(S7.HI, 60)
MC = S7.MC
with np.errstate(invalid="ignore", divide="ignore"):
    r1 = CF / sh(CF) - 1
    vol60 = np.sqrt(rsum(np.nan_to_num(r1) ** 2, 60) / 60)
    r60 = CF / sh(CF, 60) - 1
    r5 = CF / sh(CF, 5) - 1
    TECH = {
        "站上月線": C > MA20,
        "站上季線": C > MA60,
        "站上年線": C > MA240,
        "月線上揚": MA20 > sh(MA20, 5),
        "多頭排列(5>20>60)": (MA5 > MA20) & (MA20 > MA60),
        "離60天高點10%內": C >= HI60 * 0.90,
        "不追高(5天漲≤10%)": r5 <= 0.10,
        "量增1.5倍": V >= 1.5 * S7.AV20,
        "紅K": C > O,
    }
    # 波動低、60 天漲幅強：每天在可交易股票裡排名
    lowv = np.zeros((T, S), bool)
    strong = np.zeros((T, S), bool)
    for t in range(60, T):
        m = S7.OK[t] & ~np.isnan(vol60[t]) & (vol60[t] > 0)
        if m.sum() > 50:
            lowv[t] = m & (vol60[t] <= np.nanpercentile(vol60[t][m], 40))
            strong[t] = m & (r60[t] >= np.nanpercentile(r60[t][m], 80))
    TECH["低波動(60天前40%)"] = lowv
    TECH["60天漲幅前20%"] = strong
    mk20 = ma(MC[:, None], 20)[:, 0]
    TECH["0050在月線上"] = np.repeat((MC > mk20)[:, None], S, axis=1)
    inst5 = rsum(FI + IT, 5)
    CHIP = {
        "外資投信5日買超": inst5 > 0,
        "投信10日買超": rsum(IT, 10) > 0,
        "外資連買3天": rsum((FI > 0).astype(float), 3) >= 3,
        "融資5天減少": (MG > 0) & (sh(MG, 5) > 0) & (MG < sh(MG, 5)),
    }
ADD = {}
for k in ("y20", "y30", "accel", "hi12", "m3"):
    ADD[{"y20": "3個月都年增20%", "y30": "3個月都年增30%", "accel": "年增加速(本月>上月>前月)", "hi12": "營收創12個月新高", "m3": "連3個月月增"}[k]] = R[k]
ADD.update(FIN)
ADD.update(TECH)
ADD.update(CHIP)

EX = S7.EX_B
CACHE = {}


def rows_of(mask):
    rows = []
    for t, j in S7.ev_list(mask, 10):
        k = (t, j)
        if k not in CACHE:
            en = S7.entry_open(t, j)
            x = S7.sim(j, [(en[0], en[1], 1.0)], **EX) if en else None
            CACHE[k] = (t, j, x[0], x[1], x[2]) if x else None
        if CACHE[k]:
            rows.append(CACHE[k])
    return rows


def seg(rows, lo, hi):
    r = np.array([x[2] for x in rows if lo <= YR[x[0]] <= hi])
    return (len(r), float((r > 0).mean()) if len(r) else np.nan, float(r.mean()) if len(r) else np.nan)


def run(name, mask, full=True):
    rows = rows_of(mask)
    if len(rows) < 30:
        return None
    sm = S7.summ(rows)
    f, b = seg(rows, 2015, 2020), seg(rows, 2021, 2026)
    res = dict(name=name, n=sm["n"], win=sm["win"], avg=sm["avg"], fn=f[0], fw=f[1], fa=f[2], bn=b[0], bw=b[1], ba=b[2],
               y22=sm["y22"], n22=sm["n22"], days=sm["days"], years=sm["years"])
    if full:
        p1, p2 = S7.port(rows), S7.port(rows, core=True)
        res.update(cagr=p1["cagr"], dd=p1["dd"], core=p2["cagr"], core_dd=p2["dd"], core_fr=p2["fr"], core_bk=p2["bk"],
                   core22=p2["yrs"].get(2022), core_yrs=p2["yrs"])
    line = "・%s：%d 筆、勝率 %.0f%%、每筆 %+.2f%%｜前段 %d 筆 %.0f%% %+.2f%%｜後段 %d 筆 %.0f%% %+.2f%%" % (
        name, res["n"], res["win"] * 100, res["avg"] * 100, f[0], f[1] * 100, f[2] * 100, b[0], b[1] * 100, b[2] * 100)
    if full:
        line += "｜資金年化 %+.1f%%（跌 %.0f%%）｜閒錢放0050 %+.1f%%（前 %+.1f%%／後 %+.1f%%、跌 %.0f%%）" % (
            res["cagr"] * 100, res["dd"] * 100, res["core"] * 100, res["core_fr"] * 100, res["core_bk"] * 100, res["core_dd"] * 100)
    print(line, flush=True)
    return res


def main():
    A50 = S7.curve_stats(MC / MC[S7.t0])
    print("0050：年化 %+.1f%%、最大跌幅 %.0f%%、前段 %+.1f%%、後段 %+.1f%%" % (A50["cagr"] * 100, A50["dd"] * 100, A50["fr"] * 100, A50["bk"] * 100), flush=True)
    out = {"a50": A50, "single": [], "combo": [], "base": []}
    base = R["base"]
    # 基底三種門檻＋對照
    for nm, m in (("基底：營收連3個月年增10%", base), ("連3個月年增>0", R["base0"]), ("對照：F 營收獲利訊號", S7.RB.sig)):
        out["base"].append(run(nm, m))
    # 第 1 輪：基底＋一個指標（先只看筆數、勝率、每筆）
    sing = []
    for nm, m in ADD.items():
        r = run("基底＋" + nm, base & m, full=False)
        if r:
            r["key"] = nm
            sing.append(r)
    out["single"] = sing
    # 用前段挑：前段每筆平均比基底好、前段筆數 ≥150
    b0 = out["base"][0]
    good = [r for r in sing if r["fa"] > b0["fa"] and r["fn"] >= 150]
    good.sort(key=lambda r: -r["fa"])
    pick = [r["key"] for r in good[:8]]
    print("前段挑出的指標：", pick, flush=True)
    # 第 2 輪：挑出來的兩兩、三個一組
    combos = []
    for k in (2, 3):
        for ks in itertools.combinations(pick, k):
            m = base.copy()
            for x in ks:
                m &= ADD[x]
            r = run("基底＋" + "＋".join(ks), m, full=False)
            if r:
                r["keys"] = list(ks)
                combos.append(r)
    # 前段每筆最好、前段筆數 ≥100 的前 8 組，再加前段勝率最高的前 4 組，算資金與閒錢放 0050
    cand = [r for r in combos if r["fn"] >= 100]
    top = sorted(cand, key=lambda r: -r["fa"])[:8] + sorted(cand, key=lambda r: -r["fw"])[:4]
    seen = set()
    final = []
    for r in top + sorted(good, key=lambda r: -r["fw"])[:4]:
        ks = tuple(r.get("keys") or [r["key"]])
        if ks in seen:
            continue
        seen.add(ks)
        m = base.copy()
        for x in ks:
            m &= ADD[x]
        rr = run("【完整】基底＋" + "＋".join(ks), m, full=True)
        if rr:
            rr["keys"] = list(ks)
            final.append(rr)
    out["combo"] = combos
    out["final"] = final
    json.dump(out, open(os.path.join(OUT, "rev3_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

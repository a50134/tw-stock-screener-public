"""
research/rev3_val.py - 營收連 3 個月成長再加「估值、基本面品質、產業」條件，停損不放寬（F 賣法），看勝率能不能到 70%（2026-12-24 使用者：接著測估值條件）
起點：P1＝營收連 3 月年增 10%＋連 3 月月增＋營益率比去年同季高＋離 60 天高點 10% 內；Y＝P1＋0050 站上月線＋離高點 5% 內
估值：本益比（收盤 ÷ 已公布近四季 EPS）區間、比自己過去 2 年本益比中位數便宜、PEG（本益比 ÷ 近四季 EPS 年增%）
EPS 驚喜（沒有分析師預估，用代替）：最新一季 EPS 年增 50% 以上且比上一季的年增率更高；EPS 比上一季高；近四季 EPS 年增 30%；淨利年增 20%
產業（沒有歷史產業分類，用代號前兩碼粗分）：傳產／金融／其他（多為電子）；規模用 60 日成交金額排名代替市值
殖利率：hist-data 沒有全市場歷史股利（fin-data 只有 237 檔、2020 起），不能測
用法：python research/rev3_val.py hist資料夾 輸出資料夾
"""
import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_chip as RC  # noqa: E402

S7, R3, IND = RC.S7, RC.R3, RC.IND
T, S, C, CODES = R3.T, R3.S, R3.C, R3.B.CODES
F3 = R3.F3
ok = R3.ok
P1 = RC.P1
Y = P1 & IND["0050站上月線"] & IND["離60天高點5%內"]

EPS4 = S7._eps_tables()
with np.errstate(invalid="ignore", divide="ignore"):
    PE = np.where(EPS4 > 0, C / EPS4, np.nan)
    # 自己過去 2 年本益比中位數（每 20 天算一次、往後沿用；只用過去資料）
    PEmed = np.full((T, S), np.nan)
    last = np.full(S, np.nan)
    for t in range(T):
        if t >= 250 and t % 20 == 0:
            last = np.nanmedian(PE[max(0, t - 500):t:5], axis=0)
        PEmed[t] = last
    # 近四季 EPS 年增（用 250 天前的 EPS4 代替一年前）
    E1y = R3.sh(EPS4, 250)
    g = np.where((EPS4 > 0) & (E1y > 0), EPS4 / E1y - 1, np.nan)
    PEG = np.where(g > 0, PE / (g * 100), np.nan)
pref = np.array([int(c[:2]) if c[:2].isdigit() else -1 for c in CODES])
trad = np.isin(pref, [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 25, 26, 27, 29, 99, 91])
fin_ = np.isin(pref, [28, 58])
rep = lambda x: np.repeat(np.asarray(x)[None, :], T, axis=0)  # noqa: E731
top300 = np.zeros((T, S), bool)
for t in range(60, T):
    v = np.where(S7.OK[t], S7.TV60[t], np.nan)
    idx = np.where(~np.isnan(v))[0]
    top300[t, idx[np.argsort(-v[idx])][:300]] = True

VAL = {
    "本益比<10": PE < 10,
    "本益比<15": PE < 15,
    "本益比<20": PE < 20,
    "本益比<25": PE < 25,
    "本益比10～20": (PE >= 10) & (PE < 20),
    "本益比>20": PE >= 20,
    "比自己2年本益比便宜": PE < PEmed,
    "比自己2年本益比便宜20%": PE < PEmed * 0.8,
    "PEG<1": PEG < 1,
    "PEG<0.5": PEG < 0.5,
    "EPS驚喜(年增50%且比上季年增更高)": F3.fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.5) and ok(f["eps_p"], f["eps_p_ly"], -0.99) and f["eps"] / f["eps_ly"] > f["eps_p"] / f["eps_p_ly"]),
    "EPS年增50%": F3.fin_mask(lambda f: ok(f["eps"], f["eps_ly"], 0.5)),
    "EPS比上一季高": F3.fin_mask(lambda f: ok(f["eps"], f["eps_p"], 0.0)),
    "近四季EPS年增30%": F3.fin_mask(lambda f: ok(f["ttm"], f["ttm_ly"], 0.3)),
    "淨利年增20%": F3.fin_mask(lambda f: ok(f["ni"], f["ni_ly"], 0.2)),
    "產業：傳產(代號粗分)": rep(trad),
    "產業：金融": rep(fin_),
    "產業：電子等其他(代號粗分)": rep(~trad & ~fin_),
    "大型(成交金額前300)": top300,
    "中小型(成交金額300名外)": ~top300,
}


def main():
    out = {"single": {}, "combo": [], "final": []}
    pools = {"P1": P1, "Y": Y}
    picks = {}
    for pn, pm in pools.items():
        b0 = R3.run(pn, pm, full=False)
        sing = []
        for nm, m in VAL.items():
            r = R3.run("%s｜＋%s" % (pn, nm), pm & m, full=False)
            if r:
                r["key"] = nm
                sing.append(r)
        out["single"][pn] = [b0] + sing
        good = sorted([r for r in sing if r["fn"] >= 100 and r["fw"] > b0["fw"]], key=lambda r: -r["fw"])
        picks[pn] = [r["key"] for r in good[:8]]
        print("前段勝率挑出（%s）：%s" % (pn, picks[pn]), flush=True)
    combos = []
    for pn, pm in pools.items():
        for k in (2, 3):
            for ks in itertools.combinations(picks[pn], k):
                if sum(1 for x in ks if x.startswith("本益比") and "便宜" not in x) > 1 or sum(1 for x in ks if x.startswith("產業")) > 1 or sum(1 for x in ks if "型" in x) > 1:
                    continue
                m = pm.copy()
                for x in ks:
                    m &= VAL[x]
                r = R3.run("%s｜＋%s" % (pn, "＋".join(ks)), m, full=False)
                if r:
                    r["pool"], r["keys"] = pn, list(ks)
                    combos.append(r)
    out["combo"] = combos
    print("\n===== 完整（10 種子、閒錢放 0050） =====", flush=True)
    for pn, pm in pools.items():
        out["final"].append(RC.full10(pn, pm))
    cand = sorted([r for r in combos if r["fn"] >= 60], key=lambda r: -r["fw"])[:8]
    cand += sorted([r for r in out["single"]["P1"][1:] + out["single"]["Y"][1:] if r["fn"] >= 100], key=lambda r: -r["fw"])[:4]
    seen = set()
    for r in cand:
        pn = r.get("pool") or r["name"].split("｜")[0]
        ks = tuple(r.get("keys") or [r["key"]])
        if (pn, ks) in seen:
            continue
        seen.add((pn, ks))
        m = pools[pn].copy()
        for x in ks:
            m &= VAL[x]
        q = RC.full10("%s｜＋%s" % (pn, "＋".join(ks)), m)
        if q:
            q["pool"], q["keys"] = pn, list(ks)
            out["final"].append(q)
    json.dump(out, open(os.path.join(R3.OUT, "rev3_val_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

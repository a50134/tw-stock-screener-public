"""
research/weekly_mom_bt.py - 每週強勢股動能名單回測（2026-12-24 使用者：強勢股動能版照選股策略選股，先挑勝率較強的策略，每週至少三支、勝率要高）
強勢條件（比大盤強、創新高）單獨與搭配現有較高勝率的條件；週名單方法同 weekly_bt.py
用法：python research/weekly_mom_bt.py hist資料夾 輸出資料夾
"""
import itertools
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weekly_bt as W  # noqa: E402

S7, R3, RV = W.S7, W.R3, W.RV
T, S, C, CF, MC, OK = S7.T, S7.S, S7.C, S7.CF, S7.MC, S7.OK
sh, ma = R3.sh, R3.ma
W.EXS["動能賣法(停損15/漲10後回落10全賣/120天)"] = dict(stop=0.15, trail=0.10, arm=0.10, maxd=120)

with np.errstate(invalid="ignore", divide="ignore"):
    mc = MC[:, None]
    rs = {n: (CF / sh(CF, n) - 1) - (mc / sh(mc, n) - 1) for n in (20, 60, 120)}
    hi = {n: C >= R3.B.rmax(C, n) for n in (60, 120, 250)}
    rank60 = np.zeros((T, S), bool)
    for t in range(130, T):
        m = OK[t] & ~np.isnan(rs[60][t])
        if m.sum() > 50:
            rank60[t] = m & (rs[60][t] >= np.nanpercentile(rs[60][t][m], 80))
    MOM = {
        "60天贏0050": rs[60] > 0,
        "20和60天都贏0050": (rs[20] > 0) & (rs[60] > 0),
        "60天贏0050超過10%": rs[60] > 0.10,
        "120天贏0050": rs[120] > 0,
        "相對強度前20%": rank60,
        "創60天新高": hi[60],
        "創120天新高": hi[120],
        "創250天新高": hi[250],
        "離60天高點5%內且60天贏0050": W.near5 & (rs[60] > 0),
    }
QUAL = {
    "不加": np.ones((T, S), bool),
    "F營收獲利": W.F,
    "營收月增": W.P0,
    "營收月增+營益率": W.P0 & W.OPM,
    "營收年增3月": W.base,
    "營益率": W.OPM,
    "F+營益率": W.F & W.OPM,
}
FILT = {"": np.ones((T, S), bool), "+月線上": W.mk, "+本益比便宜": W.cheap, "+中小型": W.small}


def main():
    res = []
    for (mn, m), (qn, q), (fn, f) in itertools.product(MOM.items(), QUAL.items(), FILT.items()):
        for mode in ("fri", "week"):
            r = W.stats("%s｜%s%s" % (mn, qn, fn), m & q & f, "停損15", mode, port=False, quiet=True)
            if r["n"] >= 150:
                r["keys"] = (mn, qn, fn)
                res.append(r)
    print("組數", len(res))
    ok = [r for r in res if r["ge3"] >= 0.8]
    print("週≥3支佔八成以上：", len(ok))
    cand = sorted(ok, key=lambda r: -(r["fw"]))[:8] + sorted(res, key=lambda r: -r["fw"] if r["ge3"] >= 0.5 else 0)[:6]
    cand += sorted(res, key=lambda r: -r["fw"])[:4]
    seen, out = set(), []
    for r in cand:
        k = (tuple(r["keys"]), r["mode"])
        if k in seen:
            continue
        seen.add(k)
        mn, qn, fn = r["keys"]
        for xn in ("停損15", "停損20", "停損12", "動能賣法(停損15/漲10後回落10全賣/120天)", "高勝率賣法(停損20/漲7賣一半/回落10/120天)"):
            out.append(W.stats(r["name"], MOM[mn] & QUAL[qn] & FILT[fn], xn, r["mode"]))
    json.dump(dict(all=res, final=out), open(os.path.join(R3.OUT, "weekly_mom_result.json"), "w"), ensure_ascii=False, default=float)
    for name in MOM:
        x = [r for r in res if r["keys"][0] == name and r["keys"][1] == "不加" and r["keys"][2] == ""]
        for r in x:
            print("單獨 %s %s：週≥3 %.0f%% 勝 %.0f%% 每筆 %+.2f%%" % (name, r["mode"], r["ge3"] * 100, r["win"] * 100, r["avg"] * 100))


if __name__ == "__main__":
    main()

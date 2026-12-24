"""
research/rev3_funnel.py - 漏斗排序版（2026-12-24 使用者：如果以技術面或籌碼面先篩選出來，再用基本面，接下來看是否有新聞，是否能提高勝率）
每層都是「必須通過」的話，順序不影響名單（交集一樣）；所以這裡測「有排名」的版本：每天只留前 N 名
  漏斗 1：技術／籌碼先篩（每天全市場排名前 20%）→ 基本面（P0 或 P1）→ 每天依排名只留前 N 檔
  漏斗 2：基本面先（P1、Y）→ 每天依技術／籌碼／估值分數只留前 N 檔
排名分數：法人買超力道（5 日外資＋投信買超 ÷ 均量）、60 天漲幅（動能）、離 60 天高點近、比自己 2 年本益比便宜（越便宜越前）、60 天波動低
賣法：F 賣法（停損 12%，不放寬）
用法：python research/rev3_funnel.py hist資料夾 輸出資料夾
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_val as RV  # noqa: E402

RC, S7, R3 = RV.RC, RV.S7, RV.R3
T, S, YR, OK = R3.T, R3.S, R3.YR, S7.OK
IND = RC.IND
P0, P1, Y = RC.P0, RC.P1, RV.Y
with np.errstate(invalid="ignore", divide="ignore"):
    SCORE = {
        "法人買超力道": RC.pw,
        "60天漲幅": R3.r60,
        "離60天高點近": R3.C / R3.HI60,
        "比自己本益比便宜": -(RV.PE / RV.PEmed),
        "波動低": -R3.vol60,
    }


def pct_top(x, q=0.8):
    out = np.zeros((T, S), bool)
    for t in range(60, T):
        m = OK[t] & ~np.isnan(x[t])
        if m.sum() > 50:
            out[t] = m & (x[t] >= np.nanpercentile(x[t][m], q * 100))
    return out


TOP20 = {k: pct_top(v) for k, v in SCORE.items() if k in ("法人買超力道", "60天漲幅", "離60天高點近")}
TECH = IND["多頭排列(5>20>60)"] if "多頭排列(5>20>60)" in IND else R3.ADD["多頭排列(5>20>60)"]
TECH = TECH & IND["MACD柱>0"]


def ranked_rows(mask, score, n):
    ev = S7.ev_list(mask, 10)
    by = {}
    for t, j in ev:
        by.setdefault(t, []).append(j)
    keep = []
    for t, js in by.items():
        sc = np.array([score[t, j] for j in js])
        sc = np.where(np.isnan(sc), -np.inf, sc)
        for k in np.argsort(-sc)[:n]:
            keep.append((t, js[k]))
    rows = []
    for t, j in sorted(keep):
        if (t, j) not in R3.CACHE:
            en = S7.entry_open(t, j)
            x = S7.sim(j, [(en[0], en[1], 1.0)], **R3.EX) if en else None
            R3.CACHE[(t, j)] = (t, j, x[0], x[1], x[2]) if x else None
        if R3.CACHE[(t, j)]:
            rows.append(R3.CACHE[(t, j)])
    return rows


def report(name, rows, full=False):
    if len(rows) < 30:
        print("・%s：只有 %d 筆" % (name, len(rows)), flush=True)
        return None
    sm = S7.summ(rows)
    f, b = R3.seg(rows, 2015, 2020), R3.seg(rows, 2021, 2026)
    r = dict(name=name, n=sm["n"], win=sm["win"], avg=sm["avg"], fn=f[0], fw=f[1], fa=f[2], bn=b[0], bw=b[1], ba=b[2])
    line = "・%s：%d 筆 勝率 %.0f%% 每筆 %+.2f%%｜前 %d 筆 %.0f%% %+.2f%%／後 %d 筆 %.0f%% %+.2f%%" % (
        name, r["n"], r["win"] * 100, r["avg"] * 100, f[0], f[1] * 100, f[2] * 100, b[0], b[1] * 100, b[2] * 100)
    if full:
        p = S7.port(rows, core=True, seeds=10)
        a50 = S7.curve_stats(S7.MC / S7.MC[S7.t0])
        beat = sum(1 for y in p["yrs"] if p["yrs"][y] >= a50["yrs"][y] - 0.005)
        r.update(core=p["cagr"], core_fr=p["fr"], core_bk=p["bk"], core_dd=p["dd"], beat=beat)
        line += "｜閒錢放0050 %+.1f%%（前 %+.1f%%／後 %+.1f%%、跌 %.0f%%）%d/12 年贏" % (p["cagr"] * 100, p["fr"] * 100, p["bk"] * 100, p["dd"] * 100, beat)
    print(line, flush=True)
    return r


def main():
    out = []
    print("===== 不排名（全部買）對照 =====", flush=True)
    for nm, m in (("P0", P0), ("P1", P1), ("Y", Y)):
        out.append(report(nm, R3.rows_of(m), full=True))
    print("\n===== 漏斗 1：技術／籌碼先篩（全市場前 20%）→ 基本面 → 每天前 N 名 =====", flush=True)
    for tn, tm in list(TOP20.items()) + [("多頭排列＋MACD柱>0", TECH)]:
        for pn, pm in (("P0", P0), ("P1", P1)):
            m = tm & pm
            out.append(report("%s → %s（全部）" % (tn, pn), R3.rows_of(m)))
            for sn in ("法人買超力道", "60天漲幅", "比自己本益比便宜"):
                for n in (1, 3):
                    out.append(report("%s → %s → 依%s前%d名" % (tn, pn, sn, n), ranked_rows(m, SCORE[sn], n)))
    print("\n===== 漏斗 2：基本面先 → 每天依分數前 N 名 =====", flush=True)
    for pn, pm in (("P0", P0), ("P1", P1), ("Y", Y)):
        for sn, sc in SCORE.items():
            for n in (1, 3, 5):
                out.append(report("%s → 依%s前%d名" % (pn, sn, n), ranked_rows(pm, sc, n)))
    good = sorted([r for r in out if r and r["fn"] >= 80], key=lambda r: -r["fw"])[:8]
    print("\n===== 前段勝率最高 8 組，算閒錢放 0050 =====", flush=True)
    fin = []
    for r in good:
        nm = r["name"]
        print("（重算）", nm, flush=True)
        fin.append(nm)
    json.dump({"all": [r for r in out if r], "top_by_front": fin}, open(os.path.join(R3.OUT, "rev3_funnel_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

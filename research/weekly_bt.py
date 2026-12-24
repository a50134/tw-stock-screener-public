"""
research/weekly_bt.py - 週報版選股回測：每週能列出幾支、勝率多少（2026-12-24 使用者：另做一版週報，每週至少三支、勝率要高）
名單＝每週最後一個交易日收盤後篩（或整週任一天符合），下週第一個交易日開盤買（開高 3% 以上不追）
「新名單」＝前 2 週沒列過；勝率、年化只算新名單。方法同 strat7_bt／rev3_val
用法：python research/weekly_bt.py hist資料夾 輸出資料夾
"""
import datetime as dt
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_val as RV  # noqa: E402

RC, R3, S7 = RV.RC, RV.R3, RV.RC.S7
T, S, D, C, YR, OK, MC = S7.T, S7.S, S7.D, S7.C, S7.YR, S7.OK, S7.MC
P0, P1, Y, IND, V = RC.P0, RC.P1, RV.Y, RC.IND, RV.VAL
base = RC.base
M3, OPM = R3.ADD["連3個月月增"], R3.ADD["營益率比去年同季高"]
near5, near10 = IND["離60天高點5%內"], R3.ADD["離60天高點10%內"]
cheap, small = V["比自己2年本益比便宜"], V["中小型(成交金額300名外)"]
F = S7.RB.sig

weeks = {}
for t in range(S7.t0, T):
    weeks.setdefault(dt.date.fromisoformat(D[t]).isocalendar()[:2], []).append(t)
WK = [weeks[k] for k in sorted(weeks)]

EXS = {"停損15": dict(stop=0.15, half=0.10, trail=0.15, maxd=90),
       "停損20": dict(stop=0.20, half=0.10, trail=0.15, maxd=90),
       "高勝率賣法(停損20/漲7賣一半/回落10/120天)": dict(stop=0.20, half=0.07, trail=0.10, maxd=120),
       "停損12": dict(stop=0.12, half=0.10, trail=0.15, maxd=90)}
SIM = {}


def trade(t, j, xn):
    k = (t, j, xn)
    if k not in SIM:
        en = S7.entry_open(t, j)
        x = S7.sim(j, [(en[0], en[1], 1.0)], **EXS[xn]) if en else None
        SIM[k] = (t, j, x[0], x[1], x[2]) if x else None
    return SIM[k]


with np.errstate(invalid="ignore", divide="ignore"):
    REL = RV.PE / RV.PEmed
TV = S7.TV60


def lists(mask, mode="fri", top=None):
    """每週名單 [(週末 t, [j], [新的 j])]；top＝每週只留幾支（先新的、再比自己本益比便宜的）"""
    m = mask & OK
    out, prev = [], [set(), set()]
    for days in WK:
        t = days[-1]
        cur = m[t] if mode == "fri" else m[days].any(axis=0)
        js = [int(j) for j in np.nonzero(cur)[0]]
        seen = prev[0] | prev[1]
        if top:
            js.sort(key=lambda j: (j in seen, REL[t, j] if REL[t, j] == REL[t, j] else 9e9))
            js = js[:top]
        out.append((t, js, [j for j in js if j not in seen]))
        prev = [prev[1], set(js)]
    return out


a50 = S7.curve_stats(MC / MC[S7.t0])


def stats(name, mask, xn, mode="fri", top=None, port=True, quiet=False):
    L = lists(mask, mode, top)
    n = np.array([len(x[1]) for x in L])
    nn = np.array([len(x[2]) for x in L])
    yr = np.array([int(D[x[0]][:4]) for x in L])
    rows = [r for t, js, new in L for j in new for r in [trade(t, j, xn)] if r]
    r = np.array([x[2] for x in rows])
    seg = lambda lo, hi: np.array([x[2] for x in rows if lo <= int(D[x[0]][:4]) <= hi])  # noqa: E731
    f, b = seg(2015, 2020), seg(2021, 2027)
    # 每週勝率：那週名單一半以上賺錢的比例
    res = dict(name=name, exit=xn, mode=mode, top=top, weeks=len(L), ge3=float((n >= 3).mean()), zero=float((n == 0).mean()),
               med=float(np.median(n)), mean=float(n.mean()), p90=float(np.percentile(n, 90)),
               ge3_new=float((nn >= 3).mean()), ge3_front=float((n[yr <= 2020] >= 3).mean()), ge3_back=float((n[yr > 2020] >= 3).mean()),
               ge3_last52=float((n[-52:] >= 3).mean()), zero_last52=float((n[-52:] == 0).mean()),
               n=len(rows), win=float((r > 0).mean()), avg=float(r.mean()), fw=float((f > 0).mean()), bw=float((b > 0).mean()),
               fa=float(f.mean()), ba=float(b.mean()), loss=float(r[r <= 0].mean()), worst=float(r.min()))
    if port:
        p = S7.port(rows, core=True, seeds=5)
        res.update(core=p["cagr"], core_fr=p["fr"], core_bk=p["bk"], dd=p["dd"],
                   beat=sum(1 for y in p["yrs"] if p["yrs"][y] >= a50["yrs"][y] - 0.005), ny=len(p["yrs"]))
    if not quiet:
        print("%s｜%s｜%s%s：週≥3支 %.0f%%（前 %.0f/後 %.0f/近一年 %.0f）0支 %.0f%% 中位 %.0f 平均 %.1f｜新名單≥3 %.0f%%｜%d筆 勝 %.0f%%（前 %.0f/後 %.0f）每筆 %+.2f%% 賠均 %.0f%%%s" % (
            name, xn, mode, "｜取%d" % top if top else "", res["ge3"] * 100, res["ge3_front"] * 100, res["ge3_back"] * 100, res["ge3_last52"] * 100,
            res["zero"] * 100, res["med"], res["mean"], res["ge3_new"] * 100, res["n"], res["win"] * 100, res["fw"] * 100, res["bw"] * 100,
            res["avg"] * 100, res["loss"] * 100,
            "｜閒錢0050 %+.1f%%（前 %+.1f/後 %+.1f）%d/%d年" % (res["core"] * 100, res["core_fr"] * 100, res["core_bk"] * 100, res["beat"], res["ny"]) if port else ""), flush=True)
    return res


mk = np.repeat((MC > R3.ma(MC[:, None], 20)[:, 0])[:, None], S, axis=1)
POOL = {
    "A晚報參考(Y+本益比便宜)": Y & cheap,
    "B=Y": Y,
    "C=Y+中小型": Y & small,
    "D=A或C": Y & (cheap | small),
    "E=P1(營收+營益率+高點10%)": P1,
    "E2=P1+0050月線上": P1 & mk,
    "G=Y不看月線": P1 & near5,
    "H=P1+本益比便宜": P1 & cheap,
    "H2=P1+本益比便宜不看月線+高點5%": P1 & cheap & near5,
    "I=營收月增+高點5%+月線上": P0 & near5 & mk,
    "J=P0+本益比便宜": P0 & cheap,
    "K=F": F,
    "K2=F+本益比便宜": F & cheap,
    "K3=F+月線上": F & mk,
}


def main():
    print("0050 年化 %.1f%%，週數 %d" % (a50["cagr"] * 100, len(WK)))
    out = []
    for mode in ("fri", "week"):
        for nm, m in POOL.items():
            for xn in EXS:
                if xn == "停損12" and not nm.startswith("K"):
                    continue
                out.append(stats(nm, m, xn, mode))
    json.dump(out, open(os.path.join(R3.OUT, "weekly_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

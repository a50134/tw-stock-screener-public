"""
research/rev3_val2.py - 估值兩組（Y＋比自己 2 年本益比便宜、Y＋中小型）換停損 15%／20% 看勝率（2026-12-24）
用法：python research/rev3_val2.py hist資料夾 輸出資料夾
"""
import json, os, sys  # noqa: E401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_val as RV  # noqa: E402
RC, V, Y = RV.RC, RV.VAL, RV.Y
ENT = {"Y": Y, "Y＋比自己2年本益比便宜": Y & V["比自己2年本益比便宜"], "Y＋中小型": Y & V["中小型(成交金額300名外)"],
       "Y＋比自己便宜＋中小型": Y & V["比自己2年本益比便宜"] & V["中小型(成交金額300名外)"]}
EXS = {"停損12%(F)": dict(stop=0.12, half=0.10, trail=0.15, maxd=90), "停損15%": dict(stop=0.15, half=0.10, trail=0.15, maxd=90),
       "停損20%": dict(stop=0.20, half=0.10, trail=0.15, maxd=90)}
out = []
for xn, ex in EXS.items():
    for en, m in ENT.items():
        q = RC.full10("%s【%s】" % (en, xn), m, ex=ex)
        if q:
            out.append(q)
json.dump(out, open(os.path.join(RV.R3.OUT, "rev3_val2_result.json"), "w"), ensure_ascii=False, indent=1, default=float)

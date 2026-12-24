"""
research/rev3_chip2.py - rev3_chip.py 勝率 70% 以上的組合做穩定度檢查（2026-12-24）
買點：P1（營收連 3 月年增 10%＋連 3 月月增＋營益率比去年高＋離 60 天高點 10% 內）和加了投信 5 日買超、0050 站上月線、離高點 5% 內的版本，一個一個拿掉看
賣法：停損 15%／20%／25%、有沒有漲 5% 先賣一半
另外列：賠錢那幾筆平均賠多少、最慘一筆、每年閒錢放 0050 對 0050
用法：python research/rev3_chip2.py hist資料夾 輸出資料夾
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_chip as RC  # noqa: E402

S7, R3, IND, P1 = RC.S7, RC.R3, RC.IND, RC.P1
it, mk, n5 = IND["投信5日買超"], IND["0050站上月線"], IND["離60天高點5%內"]
ENT = {
    "P1": P1,
    "P1＋投信": P1 & it,
    "P1＋0050月線上": P1 & mk,
    "P1＋離高點5%": P1 & n5,
    "P1＋投信＋0050月線上": P1 & it & mk,
    "P1＋投信＋離高點5%": P1 & it & n5,
    "P1＋0050月線上＋離高點5%": P1 & mk & n5,
    "X＝P1＋投信＋0050月線上＋離高點5%": P1 & it & mk & n5,
    "X 投信換外資投信都買": P1 & IND["外資投信5日都買超"] & mk & n5,
    "X 0050月線換季線": P1 & it & IND["0050站上季線"] & n5,
}
EXS = {
    "停損15%": dict(stop=0.15, half=0.10, trail=0.15, maxd=90),
    "停損20%": dict(stop=0.20, half=0.10, trail=0.15, maxd=90),
    "停損25%": dict(stop=0.25, half=0.10, trail=0.15, maxd=90),
    "停損20%＋漲5%賣一半": dict(stop=0.20, half=0.05, trail=0.15, maxd=90),
}


def main():
    a50 = S7.curve_stats(S7.MC / S7.MC[S7.t0])
    out = []
    for xn, ex in EXS.items():
        print("\n===== %s（其他同 F：漲 10%% 先賣一半、回落 15%%、最多 90 天） =====" % xn, flush=True)
        for en, m in ENT.items():
            q = RC.full10("%s【%s】" % (en, xn), m, ex=ex)
            if not q:
                continue
            rows = RC.rows_ex(m, ex)
            r = np.array([x[2] for x in rows])
            lo = r[r <= 0]
            q.update(entry=en, exit=xn, loss_avg=float(lo.mean()) if len(lo) else 0, worst=float(r.min()), big_loss=float((r <= -0.15).mean()))
            print("   賠錢的平均 %+.1f%%、最慘 %+.1f%%、賠超過 15%% 的占 %.0f%%" % (q["loss_avg"] * 100, q["worst"] * 100, q["big_loss"] * 100), flush=True)
            if en.startswith("X＝") or en == "P1":
                print("   每年 閒錢放0050／0050：" + " ".join("%d %+.0f/%+.0f" % (y, v * 100, a50["yrs"][y] * 100) for y, v in q["core_yrs"].items()), flush=True)
            out.append(q)
    json.dump(out, open(os.path.join(R3.OUT, "rev3_chip2_result.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

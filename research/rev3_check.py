"""
research/rev3_check.py - rev3_bt.py 找到的好組合做穩定度檢查（2026-12-24）
1. 隨機挑股種子從 3 個加到 10 個
2. 條件鬆緊換一點（離高點 5%/10%/15%/20%、營益率換毛利率、連 3 個月月增換連 2 個月）看結果會不會掉很多
3. 每年閒錢放 0050 跟一直抱 0050 比
4. 每筆資金 10% 改 5%、20%
用法：python research/rev3_check.py hist資料夾 輸出資料夾
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_bt as R3  # noqa: E402

S7 = R3.S7
A = R3.ADD
base = R3.R["base"]
C, HI60 = R3.C, R3.HI60
import bisect, gzip  # noqa: E401,E402

rev = json.load(gzip.open(os.path.join(R3.B.H, "rev.json.gz"), "rt", encoding="utf-8"))


def mom_mask(n):
    """最新月營收連 n 個月比上個月多"""
    out = np.zeros((R3.T, R3.S), bool)
    months = sorted(rev)
    starts = []
    for ym in months:
        y, mo = int(ym[:4]), int(ym[5:])
        ny, nm = R3.ym_add(y, mo, 1)
        t = bisect.bisect_left(R3.D, "%04d-%02d-11" % (ny, nm))
        starts.append(t if t < R3.T else None)
    get = lambda y, mo, c: (rev.get("%04d-%02d" % (y, mo)) or {}).get(c)  # noqa: E731
    for k, ym in enumerate(months):
        t0 = starts[k]
        if t0 is None:
            continue
        t1 = next((s for s in starts[k + 1:] if s is not None), R3.T)
        y, mo = int(ym[:4]), int(ym[5:])
        for c, v in rev[ym].items():
            j = R3.IX.get(c)
            if j is None or not v:
                continue
            seq = [v] + [get(*R3.ym_add(y, mo, -q), c) for q in range(1, n + 1)]
            if None in seq or min(seq) <= 0:
                continue
            if all(seq[i] > seq[i + 1] for i in range(n)):
                out[t0:t1, j] = True
    return out


M2, M4 = mom_mask(2), mom_mask(4)
near = {p: C >= HI60 * (1 - p) for p in (0.05, 0.10, 0.15, 0.20)}
M3 = A["連3個月月增"]
OPM = A["營益率比去年同季高"]
GPM = A["毛利率比去年同季高"]

COMBOS = {
    "A 連3月月增＋營益率＋離高點10%內": base & M3 & OPM & near[0.10],
    "A1 離高點改5%內": base & M3 & OPM & near[0.05],
    "A2 離高點改15%內": base & M3 & OPM & near[0.15],
    "A3 離高點改20%內": base & M3 & OPM & near[0.20],
    "A4 營益率改毛利率": base & M3 & GPM & near[0.10],
    "A5 連3月月增改連2月": base & M2 & OPM & near[0.10],
    "A6 連3月月增改連4月": base & M4 & OPM & near[0.10],
    "A7 拿掉離高點": base & M3 & OPM,
    "A8 拿掉營益率": base & M3 & near[0.10],
    "A9 拿掉基底(只要連3月月增＋營益率＋離高點)": M3 & OPM & near[0.10],
    "B 連3月月增＋營益率＋多頭排列": base & M3 & OPM & A["多頭排列(5>20>60)"],
    "C 連3月月增＋年增加速＋站上月線": base & M3 & A["年增加速(本月>上月>前月)"] & A["站上月線"],
    "D 連3月月增＋營益率＋站上月線": base & M3 & OPM & A["站上月線"],
    "F 營收獲利訊號（對照）": S7.RB.sig,
}


def main():
    A50 = S7.curve_stats(S7.MC / S7.MC[S7.t0])
    print("0050：年化 %+.1f%%、跌 %.0f%%、前段 %+.1f%%、後段 %+.1f%%" % (A50["cagr"] * 100, A50["dd"] * 100, A50["fr"] * 100, A50["bk"] * 100))
    print("0050 每年：" + " ".join("%d %+.0f%%" % (y, v * 100) for y, v in A50["yrs"].items()), flush=True)
    out = {"a50": A50, "res": {}}
    for nm, m in COMBOS.items():
        rows = R3.rows_of(m)
        sm = S7.summ(rows)
        f, b = R3.seg(rows, 2015, 2020), R3.seg(rows, 2021, 2026)
        p10 = S7.port(rows, core=True, seeds=10)
        alone = S7.port(rows, core=False, seeds=10)
        r = dict(n=sm["n"], win=sm["win"], avg=sm["avg"], med=sm["med"], worst=sm["worst"], fw=f[1], fa=f[2], bw=b[1], ba=b[2],
                 core=p10["cagr"], core_dd=p10["dd"], core_fr=p10["fr"], core_bk=p10["bk"], core_yrs=p10["yrs"],
                 alone=alone["cagr"], alone_dd=alone["dd"], years=sm["years"])
        beat = sum(1 for y in p10["yrs"] if p10["yrs"][y] >= A50["yrs"][y] - 0.005)
        r["beat_years"] = beat
        line = "・%s：%d 筆 勝率 %.0f%% 每筆 %+.2f%%（中位 %+.2f%%）｜前 %.0f%% %+.2f%%／後 %.0f%% %+.2f%%｜單獨 %+.1f%%（跌 %.0f%%）｜閒錢放0050 10種子 %+.1f%%（前 %+.1f%%／後 %+.1f%%、跌 %.0f%%）、%d/%d 年贏或平手" % (
            nm, r["n"], r["win"] * 100, r["avg"] * 100, r["med"] * 100, f[1] * 100, f[2] * 100, b[1] * 100, b[2] * 100,
            r["alone"] * 100, r["alone_dd"] * 100, r["core"] * 100, r["core_fr"] * 100, r["core_bk"] * 100, r["core_dd"] * 100, beat, len(p10["yrs"]))
        if nm.startswith("A ") or nm.startswith("F"):
            for frac in (0.05, 0.20):
                q = S7.port(rows, core=True, seeds=10, frac=frac, slots=int(round(1 / frac)))
                r["core_frac_%d" % int(frac * 100)] = q["cagr"]
                line += "｜每筆 %d%% %+.1f%%（跌 %.0f%%）" % (frac * 100, q["cagr"] * 100, q["dd"] * 100)
            line += "\n   每年 閒錢放0050：" + " ".join("%d %+.0f%%" % (y, v * 100) for y, v in p10["yrs"].items())
            line += "\n   每年 每筆平均：" + " ".join("%d %d筆 %+.1f%%" % (y, v[0], v[1] * 100) for y, v in sm["years"].items())
        print(line, flush=True)
        out["res"][nm] = r
    json.dump(out, open(os.path.join(R3.OUT, "rev3_check.json"), "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()

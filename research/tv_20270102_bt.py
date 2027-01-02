"""
research/tv_20270102_bt.py - 錢線百分百 2027-01-01 兩個說法回測
①博傑「12 月跟第四季都跌，隔年 1 月上漲機率幾乎 100%」：加權指數 1997 年起（Yahoo，要在 GitHub Actions 跑）
②昆仁「投信在賣、股價卻創高＝有更大的買盤接手（瑞昱）」：hist-data 2014 年起全市場含已下市
用法：python research/tv_20270102_bt.py index｜python research/tv_20270102_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def index():
    from sepa_bt import yahoo
    rows = [r for r in yahoo("%5ETWII", 30) if r[4]]
    m = {}
    for r in rows:
        m[str(r[0])[:7]] = r[4]  # 每月最後一個收盤
    print("加權指數 %s～%s" % (rows[0][0], rows[-1][0]))
    rec = []
    for y in range(int(min(m)[:4]), int(max(m)[:4]) + 1):
        k = ["%d-%02d" % (y, x) for x in (9, 10, 11, 12)]
        if not all(x in m for x in k):
            continue
        s, o, n, d = (m[x] for x in k)
        j = m.get("%d-01" % (y + 1))
        j = j / d - 1 if j and ("%d-02" % (y + 1)) in m else None  # 1 月還沒走完不算
        rec.append((y, d / s - 1, d / n - 1, o < s and n < o and d < n, j))
    for y, q, d, b, j in rec:
        print("　%d：第四季 %+.1f%%、12 月 %+.1f%%%s → 隔年 1 月 %s" % (y, q * 100, d * 100, "、連三黑" if b else "", "還沒走完" if j is None else "%+.1f%%" % (j * 100)))
    for nm, f in (("全部年份", lambda r: True), ("第四季跌", lambda r: r[1] < 0), ("12 月跌", lambda r: r[2] < 0), ("第四季和 12 月都跌", lambda r: r[1] < 0 and r[2] < 0), ("10～12 月連三黑", lambda r: r[3])):
        x = [r[4] for r in rec if f(r) and r[4] is not None]
        if x:
            print("%s：%d 次，1 月上漲 %d 次（%.0f%%）、平均 %+.1f%%、最差 %+.1f%%" % (nm, len(x), sum(v > 0 for v in x), np.mean(np.array(x) > 0) * 100, np.mean(x) * 100, min(x) * 100))


def stocks():
    import boll_combo_bt as K
    import full_bt as B
    import lhr_bt as L
    B.header()
    C = B.C
    hi = (C >= K.HI60 * 0.9999) & (C > 0)
    V10 = np.maximum(K.rsum(B.V, 10), 1)
    it, fi = K.rsum(B.IT, 10) / V10, K.rsum(B.FI, 10) / V10
    print("=== 收盤創 60 天新高，近 10 天法人買賣占成交量 ===")
    L.run("創高（全部）", hi)
    L.run("創高＋投信賣超 2% 以上", hi & (it <= -0.02))
    L.run("創高＋投信賣超 2% 以上＋外資買超 2% 以上", hi & (it <= -0.02) & (fi >= 0.02))
    L.run("創高＋投信買超 2% 以上", hi & (it >= 0.02))


if __name__ == "__main__":
    index() if sys.argv[1] == "index" else stocks()

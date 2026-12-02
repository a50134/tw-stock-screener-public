"""
research/election_bt.py - 選舉前後台股怎麼走（2026-12-02 使用者：選舉資料要包含總統、縣市長、立委、九合一、美國總統大選這類會影響台股的）
資料：Yahoo 加權指數 ^TWII 約 29 年（1997 年起；個股只有 2014 年起，次數太少所以不用個股）
做法：選舉日當天（週末就用前一個交易日）收盤＝基準價，看之後 5／20／60 個交易日加權指數漲跌；選前 20 天也看
      美國選舉（台灣時間隔天早上才開票）：同樣用美國選舉日那天的台灣收盤當基準
對照：1997 年起「任何一天買、抱同樣天數」的上漲比例與平均
選舉日期是人工整理的（中選會、美國聯邦選舉日），2026-11-28 九合一大選還不到 60 天，只列已經走完的天數
用法：python research/election_bt.py
"""
import bisect
import os
import statistics as stt
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sepa_bt import yahoo  # noqa: E402

EV = {
    "總統大選": ["2000-03-18", "2004-03-20", "2008-03-22", "2012-01-14", "2016-01-16", "2020-01-11", "2024-01-13"],
    "立委單獨選舉": ["2001-12-01", "2004-12-11", "2008-01-12"],
    "地方選舉（縣市長、九合一）": ["2002-12-07", "2005-12-03", "2006-12-09", "2009-12-05", "2010-11-27", "2014-11-29", "2018-11-24", "2022-11-26", "2026-11-28"],
    "美國總統大選": ["2000-11-07", "2004-11-02", "2008-11-04", "2012-11-06", "2016-11-08", "2020-11-03", "2024-11-05"],
    "美國期中選舉": ["2002-11-05", "2006-11-07", "2010-11-02", "2014-11-04", "2018-11-06", "2022-11-08", "2026-11-03"],
}
H = (5, 20, 60)


def main():
    rows = yahoo("%5ETWII", 30)
    D = [r[0] for r in rows]
    c = [r[4] for r in rows]
    print("加權指數 %s～%s，%d 個交易日（約 %.0f 年）\n" % (D[0], D[-1], len(D), len(D) / 245))
    print("對照（任何一天買）：")
    for h in H:
        r = [c[t + h] / c[t] - 1 for t in range(len(c) - h)]
        print("　抱 %d 天：上漲 %.0f%%、平均 %+.1f%%、中位數 %+.1f%%" % (h, sum(x > 0 for x in r) / len(r) * 100, stt.mean(r) * 100, stt.median(r) * 100))
    pre = [c[t] / c[t - 20] - 1 for t in range(20, len(c))]
    print("　任何一天的前 20 天：上漲 %.0f%%、平均 %+.1f%%" % (sum(x > 0 for x in pre) / len(pre) * 100, stt.mean(pre) * 100))
    allr = {h: [] for h in H + (-20,)}
    for nm, ds in EV.items():
        print("\n=== %s（%d 次）===" % (nm, len(ds)))
        res = {h: [] for h in H + (-20,)}
        for d in ds:
            t = bisect.bisect_right(D, d) - 1  # 選舉日（含）之前最後一個交易日
            if t < 20 or t >= len(c):
                continue
            line = []
            for h in (-20,) + H:
                if h < 0:
                    r = c[t] / c[t + h] - 1
                elif t + h < len(c):
                    r = c[t + h] / c[t] - 1
                else:
                    r = None
                if r is not None:
                    res[h].append(r)
                    allr[h].append(r)
                line.append("%s %s" % ("選前 20 天" if h < 0 else "選後 %d 天" % h, "還沒到" if r is None else "%+.1f%%" % (r * 100)))
            print("　%s：%s" % (d, "｜".join(line)))
        for h in (-20,) + H:
            r = res[h]
            if r:
                print("　→ %s：%d 次裡上漲 %d 次（%.0f%%）、平均 %+.1f%%、中位數 %+.1f%%、最差 %+.1f%%" % (
                    "選前 20 天" if h < 0 else "選後 %d 天" % h, len(r), sum(x > 0 for x in r), sum(x > 0 for x in r) / len(r) * 100, stt.mean(r) * 100, stt.median(r) * 100, min(r) * 100))
    print("\n=== 全部選舉合計 ===")
    for h in (-20,) + H:
        r = allr[h]
        print("　%s：%d 次、上漲 %.0f%%、平均 %+.1f%%" % ("選前 20 天" if h < 0 else "選後 %d 天" % h, len(r), sum(x > 0 for x in r) / len(r) * 100, stt.mean(r) * 100))


if __name__ == "__main__":
    main()

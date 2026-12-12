"""
research/candidates.py - 用回測驗證過的「基本面訊號 F」產生最新一天的候選名單（選股漏斗第 1 關＋第 2 關排名）
F＝營收創 12 個月新高＋年增 20%＋最新一季 EPS 為正且年增 20%＋收盤在月線上；候選排名＝外資＋投信近 5 日買超張數 ÷ 20 日均量（由大到小）
資料：hist-data 全市場（含已下市），均量 500 張以上、非 ETF。輸出：大盤體檢＋候選名單（含各種檢查欄位）；不含任何持股或資金資料
用法：python research/candidates.py hist資料夾 [前幾名=15]
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import funnel3_bt as FB  # noqa: E402

TOP = int(sys.argv[2]) if len(sys.argv) > 2 else 15
T, S, C, D = B.T, B.S, B.C, B.D


def main():
    t = T - 1
    names = json.load(open(os.path.join(B.H, "meta.json"), encoding="utf-8"))["names"]
    ma20, ma60, ma240 = B.ma(C, 20), B.ma(C, 60), B.ma(C, 240)
    mc = B.MC
    print("資料日：%s（%d 檔有行情）" % (D[t], int(np.sum(~np.isnan(C[t])))))
    m20, m60 = np.nanmean(mc[t - 19:t + 1]), np.nanmean(mc[t - 59:t + 1])
    print("【大盤（0050）體檢】收 %.2f｜月線 %.2f（%+.1f%%）｜季線 %.2f（%+.1f%%）｜5 日 %+.1f%%｜20 日 %+.1f%%" % (
        mc[t], m20, (mc[t] / m20 - 1) * 100, m60, (mc[t] / m60 - 1) * 100, (mc[t] / mc[t - 5] - 1) * 100, (mc[t] / mc[t - 20] - 1) * 100))
    ok = B.BASE_OK[t] & ~np.isnan(C[t])
    print("全市場（均量 500 張以上、非 ETF）%d 檔；收盤在月線下的比例 %.0f%%、在季線下 %.0f%%、在年線下 %.0f%%；單日跌停（-9.5%% 以下）%d 檔" % (
        ok.sum(), np.mean(C[t][ok] < ma20[t][ok]) * 100, np.mean(C[t][ok] < ma60[t][ok]) * 100, np.mean(C[t][ok] < ma240[t][ok]) * 100,
        int(np.sum((C[t][ok] / C[t - 1][ok] - 1) <= -0.095))))
    R = FB.rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.2)
    E = FB.fin_mask(lambda f: FB.ok(f["eps"], f["eps_ly"], 0.2))
    F = R & E & (C > K.MA20)
    cand = np.nonzero(F[t] & ok)[0]
    fi5, it5 = B.ma(B.nn(B.FI), 5), B.ma(B.nn(B.IT), 5)
    va20 = np.maximum(B.ma(B.V, 20), 1)
    st = (fi5 + it5) / va20
    pct = lambda j: np.mean(st[t][ok] <= st[t, j]) * 100  # noqa: E731
    ret = C / B.lag(C, 1) - 1
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    months = sorted(rev)
    print("\n符合基本面訊號 F 的共 %d 檔（今天：%s）；依法人買超力道排名，列前 %d 檔：" % (len(cand), D[t], TOP))
    order = sorted(cand, key=lambda j: -st[t, j])[:TOP]
    for r, j in enumerate(order, 1):
        c = B.CODES[j]
        v60 = np.nanstd(ret[t - 59:t + 1, j]) * 100
        yo = []
        for k in (-1, -2, -3):
            ym = months[k]
            y, mo = int(ym[:4]), int(ym[5:])
            a, b = (rev.get(ym) or {}).get(c), (rev.get("%04d-%02d" % (y - 1, mo)) or {}).get(c)
            yo.append("%+.0f%%" % ((a / b - 1) * 100) if a and b else "—")
        print("%2d. %s %s｜收 %.2f（今日 %+.1f%%）｜月線 %+.1f%%、季線 %+.1f%%、年線 %+.1f%%｜5 日 %+.1f%%、20 日 %+.1f%%、60 日 %+.1f%%｜日波動 %.1f%%｜外資 5 日 %+.0f 張、投信 5 日 %+.0f 張（力道 %.1f%%，全市場百分位 %.0f）｜融資 5 日 %+.0f 張｜均量 %.0f 張｜月營收年增（近 3 月）%s" % (
            r, c, (names.get(c) or ["?"])[0], C[t, j], ret[t, j] * 100, (C[t, j] / ma20[t, j] - 1) * 100, (C[t, j] / ma60[t, j] - 1) * 100,
            (C[t, j] / ma240[t, j] - 1) * 100 if ma240[t, j] == ma240[t, j] else float("nan"), (C[t, j] / C[t - 5, j] - 1) * 100,
            (C[t, j] / C[t - 20, j] - 1) * 100, (C[t, j] / C[t - 60, j] - 1) * 100, v60, fi5[t, j] * 5, it5[t, j] * 5, st[t, j] * 100, pct(j),
            (B.MG[t, j] - B.MG[t - 5, j]) if B.MG[t, j] == B.MG[t, j] and B.MG[t - 5, j] == B.MG[t - 5, j] else float("nan"), va20[t, j], " / ".join(yo)))


if __name__ == "__main__":
    main()

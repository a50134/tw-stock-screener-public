"""
research/dealer_bt.py - 三大法人同買重測（自營商歷史補齊後；2026-12-14）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、扣成本 0.585%；賣法＝停損 12%、漲 10% 先賣一半、回落 10% 賣、最多 40 天
資料品質：外資／投信 2014-01～2017-12-15 已用欄名重抓修復（只有上市；上櫃舊格式無法驗證＝缺值，視為沒買超）；自營商 2014 起只有上市有、上櫃較晚——
所以另外把「2017-12-18 以後」拆出來看（那段上市櫃法人資料都完整）
測：①同一天外資、投信、自營商都買超 ②對照只有外資＋投信 ③＋黃綠紅多頭排列＋MACD 紅兵＋站上轉換線 ④近 5 天三大法人同買的天數（1、2、3 天以上）
用法：python research/dealer_bt.py hist資料夾
"""
import glob
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import idea_bt as I  # noqa: E402
import full_bt as B  # noqa: E402
import kline_bt as K  # noqa: E402

T, S, C, O, HI, LO = B.T, B.S, B.C, B.O, B.HI, B.LO
DIDX = {d: i for i, d in enumerate(B.D)}
CIDX = {c: i for i, c in enumerate(B.CODES)}


def load_dl():
    DL = np.full((T, S), np.nan, dtype=np.float32)
    for f in sorted(glob.glob(os.path.join(B.H, "dl_20*.json.gz"))):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            for d, rows in json.load(g).items():
                t = DIDX.get(d)
                if t is None:
                    continue
                for c, v in rows.items():
                    j = CIDX.get(c)
                    if j is not None and v is not None:
                        DL[t, j] = v
    return DL


def main():
    B.header()
    DL = load_dl()
    print("自營商資料：%d 個交易日有資料（共 %d 日）" % (int(np.sum(~np.all(np.isnan(DL), axis=1))), T))
    fi, it = np.nan_to_num(B.FI) > 0, np.nan_to_num(B.IT) > 0
    dl = np.nan_to_num(DL) > 0
    three = fi & it & dl
    two = fi & it
    cnt5 = three.astype(float) + sum(K.sh(three.astype(float), k) for k in range(1, 5))
    E50, E120, E240 = K.ema(C, 50), K.ema(C, 120), K.ema(C, 240)
    dif = K.ema(C, 12) - K.ema(C, 26)
    sig = K.ema(dif, 9)
    hist = dif - sig
    bull = (E50 > E120) & (E120 > E240) & (C > E50)
    red_exp = (dif > 0) & (sig > 0) & (hist > 0) & (hist > K.sh(hist))
    ten = (B.rmax(HI, 9) + B.rmin(LO, 9)) / 2
    above_ten = C > ten
    half = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
    cut = DIDX.get(next(d for d in B.D if d >= "2017-12-18"))

    def go(name, mask, gap=10):
        ev = I.onsets(K.thin(mask, gap))
        for lab, sel in (("全期 2014～2026", lambda t: True), ("2017-12 以後（法人資料完整）", lambda t: t >= cut)):
            I.stat("%s｜%s" % (name, lab), [e for e in ev if sel(e[0])], half)

    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    go("隨便買（對照）", rnd, 0)
    go("外資＋投信同一天買超", two)
    go("外資＋投信＋自營商同一天買超（三大法人同買）", three)
    go("三大法人同買＋多頭排列＋MACD 紅兵＋站上轉換線", three & bull & red_exp & above_ten)
    go("外資＋投信同買＋多頭排列＋MACD 紅兵＋站上轉換線（對照）", two & bull & red_exp & above_ten)
    for k in (1, 2, 3):
        go("近 5 天三大法人同買 ≥%d 天" % (k + 0), cnt5 >= k)


if __name__ == "__main__":
    main()

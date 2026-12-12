"""
research/funnel2_bt.py - 先用基本面 F，再加第 2 關（技術或籌碼）、第 3 關（另一個），勝率和準確度會不會上升？（2026-12-12 使用者問）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上；訊號隔天開盤買；現行賣法（停損 12%、漲 10% 先賣一半、回落 10% 賣）
F＝營收創新高＋年增 20%＋EPS 年增 20%＋收盤在月線上（營收獲利訊號）
第 2 關單獨加（看每個條件讓勝率／平均怎麼變）：技術 8 種、籌碼 6 種；再看技術＋籌碼各選一種的組合（第 3 關）
用法：python research/funnel2_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

T, S, C, V, HI, LO, D = B.T, B.S, B.C, B.V, B.HI, B.LO, B.D


def stat(name, mask):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, 10))
    I.stat(name, ev, lambda t, j: I.exit_sim(t, j, "half"))


def main():
    B.header()
    F = K.f_rev & K.f_eps & (C > K.MA20)
    E50, E120, E240 = KL.ema(C, 50), KL.ema(C, 120), KL.ema(C, 240)
    dif = KL.ema(C, 12) - KL.ema(C, 26)
    sig = KL.ema(dif, 9)
    hist = dif - sig
    ma20, ma60 = B.ma(C, 20), B.ma(C, 60)
    r5 = C / B.lag(C, 5) - 1
    fi5, it5 = B.ma(B.nn(B.FI), 5), B.ma(B.nn(B.IT), 5)
    fi20 = B.ma(B.nn(B.FI), 20)
    va20 = np.maximum(B.ma(V, 20), 1)
    strength = (fi5 + it5) / va20
    thr = np.nanpercentile(np.where(B.BASE_OK, strength, np.nan), 90, axis=1)[:, None]
    it3 = (B.nn(B.IT) > 0) & (B.lag(B.nn(B.IT), 1) > 0) & (B.lag(B.nn(B.IT), 2) > 0)
    tech = {
        "站上季線": C > ma60,
        "月線上揚": ma20 > B.lag(ma20, 5),
        "5 日漲幅 ≤10%（不追高）": r5 <= 0.10,
        "離 60 日高點 5% 內": C >= B.rmax(C, 60) * 0.95,
        "收盤創 60 天新高": C >= B.rmax(C, 60),
        "MACD 紅兵（0 軸上柱狀體變長）": (dif > 0) & (sig > 0) & (hist > 0) & (hist > B.lag(hist, 1)),
        "黃綠紅多頭排列": (E50 > E120) & (E120 > E240),
        "量比 20 日均量大 1.5 倍": V >= 1.5 * va20,
    }
    chip = {
        "外資近 5 日買超": fi5 > 0,
        "投信近 5 日買超": it5 > 0,
        "外資投信近 5 日都買": (fi5 > 0) & (it5 > 0),
        "投信連買 3 天": it3,
        "外資 20 日累計買超": fi20 > 0,
        "法人買超力道前 10%": strength >= thr,
        "融資比 5 天前少": B.MG < B.lag(B.MG, 5),
    }
    stat("第 1 關 F 單獨（營收獲利訊號）", F)
    print("=== F ＋ 第 2 關（技術）===")
    for nm, m in tech.items():
        stat("F ＋ " + nm, F & m)
    print("=== F ＋ 第 2 關（籌碼）===")
    for nm, m in chip.items():
        stat("F ＋ " + nm, F & m)
    print("=== F ＋ 技術 ＋ 籌碼（第 3 關）===")
    for tn in ("站上季線", "MACD 紅兵（0 軸上柱狀體變長）", "5 日漲幅 ≤10%（不追高）"):
        for cn in ("外資投信近 5 日都買", "法人買超力道前 10%", "融資比 5 天前少"):
            stat("F ＋ %s ＋ %s" % (tn, cn), F & tech[tn] & chip[cn])


if __name__ == "__main__":
    main()

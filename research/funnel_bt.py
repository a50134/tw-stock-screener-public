"""
research/funnel_bt.py - 「第 1 階段用技術分析還是籌碼分析比較好」（2026-12-12 使用者要求；之後第 2 階段基本面、第 3 階段新聞）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上；訊號隔天開盤買；賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣）與抱 20 天
第 1 階段候選：
  技術 T1＝黃綠紅多頭排列（EMA50＞120＞240）＋收盤在轉換線上＋MACD 紅兵（DIF／MACD 在 0 軸上、柱狀體紅色且變長）
  技術 T2＝收盤創 60 天新高＋成交量 ≥ 20 日均量 1.5 倍（價量突破）
  籌碼 C1＝外資、投信近 5 日都買超
  籌碼 C2＝外資＋投信近 5 日買超張數 ÷ 20 日均量，每天排前 10%（買超力道）
  籌碼 C3＝C1＋融資餘額比 5 天前少（法人買、散戶退場）
第 2 階段基本面 F＝營收創新高＋年增 20%＋EPS 年增 20%（營收獲利訊號）
第 3 階段新聞：沒有歷史新聞資料可回測，只能當一票否決（不測）
用法：python research/funnel_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

T, S, C, V, HI, D = B.T, B.S, B.C, B.V, B.HI, B.D


def run(name, mask, gap=10):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    I.stat(name + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat(name + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))


def main():
    B.header()
    E50, E120, E240 = KL.ema(C, 50), KL.ema(C, 120), KL.ema(C, 240)
    dif = KL.ema(C, 12) - KL.ema(C, 26)
    sig = KL.ema(dif, 9)
    hist = dif - sig
    tenkan = (B.rmax(HI, 9) + B.rmin(B.LO, 9)) / 2
    bull = (E50 > E120) & (E120 > E240)
    T1 = bull & (C > tenkan) & (dif > 0) & (sig > 0) & (hist > 0) & (hist > B.lag(hist, 1))
    new60 = C >= B.rmax(C, 60)
    T2 = new60 & (V >= 1.5 * B.ma(V, 20))
    fi5, it5 = B.ma(B.nn(B.FI), 5), B.ma(B.nn(B.IT), 5)
    C1 = (fi5 > 0) & (it5 > 0)
    strength = (fi5 + it5) / np.maximum(B.ma(V, 20), 1)
    thr = np.nanpercentile(np.where(B.BASE_OK, strength, np.nan), 90, axis=1)[:, None]
    C2 = strength >= thr
    C3 = C1 & (B.MG < B.lag(B.MG, 5))
    F = K.f_rev & K.f_eps & (C > K.MA20)
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    run("隨便買（對照）", rnd, 0)
    print("=== 第 1 階段單獨（技術 vs 籌碼）===")
    for nm, m in (("技術 T1 黃綠紅＋紅兵＋轉換線", T1), ("技術 T2 創 60 天新高＋爆量", T2), ("籌碼 C1 外資投信都買", C1),
                  ("籌碼 C2 法人買超力道前 10%", C2), ("籌碼 C3 法人買＋融資減", C3)):
        run(nm, m)
    print("=== 第 1 階段＋第 2 階段基本面 F ===")
    run("基本面 F 單獨（營收獲利訊號）", F)
    for nm, m in (("T1 → F", T1 & F), ("T2 → F", T2 & F), ("C1 → F", C1 & F), ("C2 → F", C2 & F), ("C3 → F", C3 & F)):
        run(nm, m)
    print("=== 技術＋籌碼 一起當第 1 階段，再加基本面 ===")
    for nm, m in (("T1＋C1", T1 & C1), ("T1＋C2", T1 & C2), ("T1＋C1 → F", T1 & C1 & F), ("T1＋C2 → F", T1 & C2 & F),
                  ("T2＋C1", T2 & C1), ("T2＋C1 → F", T2 & C1 & F)):
        run(nm, m)


if __name__ == "__main__":
    main()

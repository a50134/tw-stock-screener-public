"""
research/kline_bt.py - K 線型態與 W 底回測（2026-12-11 使用者要求：研究 W 底、紅 K 吞黑 K 等 K 線怎麼判斷）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；訊號隔天開盤買、扣成本 0.585%（同 idea_bt）
型態（日 K）：
  多頭吞噬（紅 K 吞黑 K）：前一根黑 K，今天紅 K 開盤 ≤ 昨收、收盤 ≥ 昨開
  空頭吞噬（黑 K 吞紅 K）：反過來（看之後是不是比較容易跌）
  長下影線（槌子）：下影線 ≥ 實體 2 倍且 ≥ 全日振幅一半、收在上半部
  晨星：長黑 K → 小 K → 紅 K 收進長黑 K 一半以上
  W 底：前後 3 天最低的是轉折低點；兩個低點差 3% 內、相隔 10～60 天，收盤突破中間最高點（頸線）且頸線比低點高 5% 以上
「低檔」＝收盤在月線下且 5 日跌 5% 以上；對照組也用同樣低檔條件（只看型態本身有沒有多賺）
用法：python research/kline_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import idea_bt as I  # noqa: E402
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V
MA20 = I.MA20
AV20 = B.AV20 if hasattr(B, "AV20") else None


def sh(x, k=1):
    """昨天（k 天前）的值"""
    return B.lag(x, k)


body = C - O
rng = HI - LO
ok_bar = (O > 0) & (HI > LO)
red = (C > O) & ok_bar
black = (C < O) & ok_bar
low_zone = (C < MA20) & (C / sh(C, 5) - 1 <= -0.05)
volx = V >= 1.5 * B.ma(V, 20) if hasattr(B, "ma") else V > 0


def thin(mask, gap=10):
    """同一檔 gap 天內只算第一次"""
    out = np.zeros_like(mask)
    last = np.full(S, -999)
    for t in range(T):
        hit = mask[t] & ((t - last) > gap)
        out[t] = hit
        last[hit] = t
    return out


bull_eng = red & (sh(black.astype(float)) > 0) & (O <= sh(C)) & (C >= sh(O))
bear_eng = black & (sh(red.astype(float)) > 0) & (O >= sh(C)) & (C <= sh(O))
lower_sh = np.minimum(O, C) - LO
upper_sh = HI - np.maximum(O, C)
hammer = ok_bar & (lower_sh >= 2 * np.abs(body)) & (lower_sh >= 0.5 * rng) & (upper_sh <= 0.15 * rng) & (C >= LO + 0.6 * rng)
big_black2 = (sh(O, 2) - sh(C, 2)) / sh(O, 2) >= 0.02
small1 = np.abs(sh(C) - sh(O)) <= 0.3 * (sh(O, 2) - sh(C, 2))
morning = red & big_black2 & small1 & (C >= (sh(O, 2) + sh(C, 2)) / 2)


def w_bottom(need_vol=False):
    """W 底：每檔掃一次；回傳 T×S 布林（突破頸線那天）"""
    out = np.zeros((T, S), bool)
    av = B.ma(V, 50) if hasattr(B, "ma") else None
    for j in range(S):
        lo, hi, c = LO[:, j], HI[:, j], C[:, j]
        valid = np.nonzero(~np.isnan(c))[0]
        if len(valid) < 120:
            continue
        piv = []
        for t in range(valid[0] + 3, valid[-1] - 2):
            w = lo[t - 3:t + 4]
            if not np.isnan(w).any() and lo[t] == w.min():
                piv.append(t)
        for a in range(len(piv) - 1):
            p1, p2 = piv[a], piv[a + 1]
            if not (10 <= p2 - p1 <= 60) or abs(lo[p2] / lo[p1] - 1) > 0.03:
                continue
            neck = np.nanmax(hi[p1:p2 + 1])
            if neck < max(lo[p1], lo[p2]) * 1.05:
                continue
            for t in range(p2 + 3, min(p2 + 40, T)):  # 第二個低點確認後 40 天內，第一次收盤突破頸線
                if c[t] > neck:
                    if not need_vol or (av is not None and V[t, j] >= 1.5 * av[t, j]):
                        out[t, j] = True
                    break
    return out


def run(name, mask, base_mask=None):
    ev = I.onsets(thin(mask)) if mask.dtype == bool else []
    for lab, fn in (("抱 20 天", lambda t, j: I.hold_ret(t, j, 20)), ("賣法（停損 12%、漲 10% 先賣一半、回落 10% 賣）", lambda t, j: I.exit_sim(t, j, "half"))):
        I.stat("%s → %s" % (name, lab), ev, fn)


def main():
    B.header()
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    print("=== 對照組 ===")
    run("隨便買（每 10 天一次、全部股票）", rnd)
    run("低檔（月線下＋5 日跌 5%）", low_zone)
    print()
    print("=== 多頭吞噬（紅 K 吞黑 K）===")
    run("多頭吞噬（任何位置）", bull_eng)
    run("多頭吞噬＋低檔", bull_eng & low_zone)
    run("多頭吞噬＋低檔＋放量 1.5 倍", bull_eng & low_zone & volx)
    run("多頭吞噬＋站上月線", bull_eng & (C > MA20))
    print()
    print("=== 空頭吞噬（黑 K 吞紅 K）：看之後是不是比較差 ===")
    run("空頭吞噬（任何位置）", bear_eng)
    run("空頭吞噬＋站上月線（高檔）", bear_eng & (C > MA20))
    print()
    print("=== 長下影線／晨星 ===")
    run("長下影線（任何位置）", hammer)
    run("長下影線＋低檔", hammer & low_zone)
    run("晨星（任何位置）", morning)
    run("晨星＋低檔", morning & low_zone)
    print()
    print("=== W 底 ===")
    wb = w_bottom()
    run("W 底突破頸線", wb)
    run("W 底突破頸線＋站上月線", wb & (C > MA20))
    wv = w_bottom(True)
    run("W 底突破頸線＋放量 1.5 倍", wv)


def main2():
    """晨星＋低檔 的進一步檢查：大盤強弱、搭配營收／獲利（現在大盤偏弱，要知道弱勢時還有沒有用）"""
    import boll_combo_bt as K
    B.header()
    ms = morning & low_zone
    print("=== 晨星＋低檔 進一步檢查 ===")
    run("晨星＋低檔（全部，對照）", ms)
    mk = np.repeat(K.f_mkt[:, None], S, axis=1) if getattr(K.f_mkt, "ndim", 2) == 1 else K.f_mkt
    run("晨星＋低檔＋大盤（0050）在月線上", ms & mk)
    run("晨星＋低檔＋大盤（0050）在月線下", ms & ~mk)
    run("晨星＋低檔＋營收創新高且年增 20%", ms & K.f_rev)
    run("晨星＋低檔＋營收創新高＋EPS 年增 20%", ms & K.f_rev & K.f_eps)
    run("晨星＋低檔＋放量 1.5 倍", ms & volx)
    mb = bull_eng & low_zone & volx
    run("多頭吞噬＋低檔＋放量＋大盤在月線下", mb & ~mk)
    run("晨星＋低檔 或 多頭吞噬＋低檔＋放量（合併）", ms | mb)


if __name__ == "__main__":
    main2() if len(sys.argv) > 2 and sys.argv[2] == "2" else main()

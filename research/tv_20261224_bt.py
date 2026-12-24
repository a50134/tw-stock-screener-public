"""
research/tv_20261224_bt.py - 12/21 57股市同學會說法回測（hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買）
① 強勢股「向上買、往下賣」：股價趕過前一波高點才是標的、還在破底的不碰
   定義：收盤創近 60／120／250 天新高（突破前高）、當天漲 7% 以上的噴出＋突破 60 日高；對照＝收盤創 60 天新低（破底）、隨便買
② 月 K「雙長下影線」：連續兩根月 K 的下影線都很長（下影線 ≥ 實體 2 倍、且 ≥ 當月振幅一半、且 ≥ 股價 4%），下個月起再創高？
   訊號＝第二根月 K 收完的那天（月底最後一個交易日），隔天開盤買；對照＝只有單根長下影、隨便買
   含「回檔後」版本：訊號時收盤比近 12 個月高點低 15% 以上
賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣、最多 40 天）、抱 20 天、抱 60 天；扣成本 0.585%
用法：python research/tv_20261224_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

T, S, C, O, HI, LO, V, D = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.D
HALF = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
H20 = lambda t, j: I.hold_ret(t, j, 20)  # noqa: E731
H60 = lambda t, j: I.hold_ret(t, j, 60)  # noqa: E731


def run(name, mask, gap=10, long_hold=False):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    I.stat(name + " → 現行賣法", ev, HALF)
    I.stat(name + " → 抱 20 天", ev, H20)
    if long_hold:
        I.stat(name + " → 抱 60 天", ev, H60)


def monthly():
    """每檔每月的開高低收（略過有除權息／拆股跳空的月份），回傳 (月份清單, 月底最後交易日索引, o, h, l, c, 有效)"""
    mon = np.array([d[:7] for d in D])
    ms = sorted(set(mon))
    last, o, h, l, c, ok = [], [], [], [], [], []
    for m in ms:
        idx = np.nonzero(mon == m)[0]
        a, b = idx[0], idx[-1]
        if b - a < 12:  # 資料不全的月份
            last.append(b)
            o.append(np.full(S, np.nan)); h.append(np.full(S, np.nan)); l.append(np.full(S, np.nan)); c.append(np.full(S, np.nan)); ok.append(np.zeros(S, bool))
            continue
        seg = slice(a, b + 1)
        oo = np.array([next((x for x in O[seg, j] if x > 0), np.nan) for j in range(S)])
        cc = np.array([next((x for x in C[seg, j][::-1] if x > 0), np.nan) for j in range(S)])
        hh = np.nanmax(np.where(HI[seg] > 0, HI[seg], np.nan), axis=0)
        ll = np.nanmin(np.where(LO[seg] > 0, LO[seg], np.nan), axis=0)
        jump = (B.JC[b + 1] - B.JC[a]) > 0
        last.append(b)
        o.append(oo); h.append(hh); l.append(ll); c.append(cc); ok.append(~jump & (oo > 0) & (cc > 0))
    return ms, np.array(last), np.array(o), np.array(h), np.array(l), np.array(c), np.array(ok)


def main():
    B.header()
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    run("隨便買（對照）", rnd, 0, True)

    print("=== ① 強勢股：收盤突破前高（隔天開盤買）===")
    for n in (60, 120, 250):
        prev_hi = B.lag(B.rmax(C, n), 1)
        run("收盤創 %d 天新高（突破前 %d 天高點）" % (n, n), C > prev_hi, 10, True)
    prev60 = B.lag(B.rmax(C, 60), 1)
    prevC = B.lag(C, 1)
    run("當天漲 7% 以上的噴出＋同時突破 60 天高點", (C / prevC - 1 >= 0.07) & (C > prev60), 10, True)
    run("當天漲 7% 以上的噴出（沒要求突破，對照）", (C / prevC - 1 >= 0.07) & ~(C > prev60), 10, True)
    low60 = B.lag(B.rmin(C, 60), 1)
    run("對照：收盤創 60 天新低（破底，老師說不碰）", C < low60, 10, True)
    # 大盤在季線下與否
    weak = np.repeat((B.MC < B.ma(B.MC[:, None], 60)[:, 0])[:, None], S, axis=1)
    run("收盤創 60 天新高＋大盤在季線上", (C > prev60) & ~weak, 10, True)
    run("收盤創 60 天新高＋大盤在季線下", (C > prev60) & weak, 10, True)

    print("\n=== ② 月 K 雙長下影線 ===")
    ms, last, mo, mh, ml, mc, mok = monthly()
    body = np.abs(mc - mo)
    low_sh = np.minimum(mo, mc) - ml
    rng = mh - ml
    longsh = mok & (low_sh >= 2 * body) & (low_sh >= 0.5 * rng) & (low_sh >= 0.04 * mc)
    prev_long = np.vstack([np.zeros((1, S), bool), longsh[:-1]])
    double = longsh & prev_long
    single = longsh & ~prev_long
    hi12 = np.vstack([np.full((11, S), np.nan)] + [np.nanmax(mh[max(0, k - 11):k + 1], axis=0)[None, :] for k in range(11, len(ms))]) if len(ms) > 11 else np.full(mh.shape, np.nan)
    pullback = mc <= hi12 * 0.85
    print("月 K 共 %d 根；長下影線 %d 根、其中連續兩根 %d 組（全部股票，未篩流動性）" % (len(ms), int(longsh.sum()), int(double.sum())))

    def to_mask(mmask):
        m = np.zeros((T, S), bool)
        for k, t in enumerate(last):
            if t < T - 45:
                m[t] = mmask[k]
        return m

    run("月 K 雙長下影線（連續兩根）", to_mask(double), 40, True)
    run("月 K 雙長下影線＋回檔後（比近 12 月高點低 15% 以上）", to_mask(double & pullback), 40, True)
    run("對照：只有單根長下影線", to_mask(single), 40, True)
    run("對照：單根長下影線＋回檔後", to_mask(single & pullback), 40, True)
    run("對照：每個月底隨便買（每檔每月一次）", to_mask(mok), 0, True)


if __name__ == "__main__":
    main()

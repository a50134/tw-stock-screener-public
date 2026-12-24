"""
research/tv_20261224b_bt.py - 能不能改進 F 訊號（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線）：加上「站上前高」等條件有沒有更好
hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買、扣成本；賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣）、抱 20 天、抱 60 天
用法：python research/tv_20261224b_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

C = B.C
HALF = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
H20 = lambda t, j: I.hold_ret(t, j, 20)  # noqa: E731
H60 = lambda t, j: I.hold_ret(t, j, 60)  # noqa: E731


def run(name, mask, gap=10):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    I.stat(name + " → 現行賣法", ev, HALF)
    I.stat(name + " → 抱 20 天", ev, H20)
    I.stat(name + " → 抱 60 天", ev, H60)


def main():
    B.header()
    F = K.f_rev & K.f_eps & (C > K.MA20)
    prevC = B.lag(C, 1)
    hi = lambda n: C > B.lag(B.rmax(C, n), 1)  # noqa: E731
    near = lambda n, p: C >= B.rmax(C, n) * (1 - p)  # noqa: E731
    weak = np.repeat((B.MC < B.ma(B.MC[:, None], 60)[:, 0])[:, None], B.S, axis=1)
    print("=== 在 F 訊號上加條件 ===")
    run("F 訊號（基準）", F)
    run("F＋同時創 250 天新高", F & hi(250))
    run("F＋同時創 60 天新高", F & hi(60))
    run("F＋離 250 天高點 10% 內（接近前高）", F & near(250, 0.10))
    run("F＋離 250 天高點 20% 以上（還在低位階）", F & ~near(250, 0.20))
    run("F＋當天漲幅小於 5%（不追噴出）", F & (C / prevC - 1 < 0.05))
    run("F＋當天漲幅 5% 以上", F & (C / prevC - 1 >= 0.05))
    run("F＋大盤在季線上", F & ~weak)
    run("F＋大盤在季線下", F & weak)
    ma60 = B.ma(C, 60)
    run("F＋收盤在季線上", F & (C > ma60))
    run("F＋收盤在季線下（月線上）", F & (C <= ma60))


if __name__ == "__main__":
    main()

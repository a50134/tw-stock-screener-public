"""
research/tv_20261228_bt.py - 錢線百分百兩個說法（hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買、扣成本）
①12/21 嘉明「外資買超增溫」：近 5 日平均買超 > 近 20 日平均買超（且 20 日合計不是賣超）、連 3 天買超、當天又再加碼（買超大於近 5 日平均）
②12/24 建承「連三個跳空上漲缺口就該賣」：近 15 天內第 3 個向上跳空缺口（今天最低 > 昨天最高）出現後，之後表現
用法：python research/tv_20261228_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

C, HI, LO = B.C, B.HI, B.LO


def run(name, mask, gap=10):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    if len(ev) > 20000:
        ev = [ev[i] for i in sorted(np.random.default_rng(7).choice(len(ev), 20000, replace=False))]
    I.stat(name + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat(name + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))
    x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
    x = x[np.isfinite(x)]
    if len(x) >= 100:
        print("　　抱 20 天比同一天全部股票多賺 %+.1f%%" % (x.mean() * 100), flush=True)


def main():
    B.header()
    fi = np.nan_to_num(B.FI, nan=0.0)
    m5, m20 = B.ma(fi, 5), B.ma(fi, 20)
    three = (fi > 0) & (B.lag(fi, 1) > 0) & (B.lag(fi, 2) > 0)
    warm = three & (m5 > m20) & (m20 >= 0)
    F = K.f_rev & K.f_eps & (C > K.MA20)
    run("外資連 3 天買超（對照）", three)
    run("外資增溫", warm)
    run("外資增溫＋當天再加碼", warm & (fi > m5))
    run("外資增溫＋近 5 日買超佔成交量 5% 以上", warm & (m5 >= B.ma(B.V, 5) * 0.05))
    run("F（基準）", F)
    run("F＋外資增溫", F & warm)
    run("F＋外資沒有增溫", F & ~warm)
    g = (LO > B.lag(HI, 1)).astype(float)
    cs = np.cumsum(g, axis=0)
    n15 = cs - np.vstack([np.zeros((15, B.S)), cs[:-15]])
    for k in (1, 2, 3):
        run("近 15 天第 %d 個向上缺口當天" % k, (g > 0) & (n15 == k))
    run("近 15 天第 4 個以上向上缺口", (g > 0) & (n15 >= 4))


if __name__ == "__main__":
    main()

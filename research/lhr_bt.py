"""
research/lhr_bt.py - 每週策略搜尋 2026-12-26：漲停次數多的股票之後比較差（MAX effect／漲停率 LHR）、漲得平順的動能（frog-in-the-pan）、連續漲停隔天還能不能追
hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF、隔天開盤買、扣成本；賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣）、抱 20 天、抱 60 天
用法：python research/lhr_bt.py hist資料夾 [跑哪幾段，例如 1 或 23]
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

C, O, H = B.C, B.O, B.HI
PART = sys.argv[2] if len(sys.argv) > 2 else "123"
HALF = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
H20 = lambda t, j: I.hold_ret(t, j, 20)  # noqa: E731
H60 = lambda t, j: I.hold_ret(t, j, 60)  # noqa: E731


def run(name, mask, gap=10):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    if len(ev) > 20000:  # 太多就隨機抽 2 萬筆（固定種子）
        ev = [ev[i] for i in sorted(np.random.default_rng(7).choice(len(ev), 20000, replace=False))]
    I.stat(name + " → 現行賣法", ev, HALF)
    I.stat(name + " → 抱 20 天", ev, H20)
    I.stat(name + " → 抱 60 天", ev, H60)
    x = np.array([B.R20[t, j] - B.BASE20[t] for t, j in ev], float)
    x = x[np.isfinite(x)]
    if len(x) >= 100:
        print("　　抱 20 天比同一天全部股票多賺 %+.1f%%" % (x.mean() * 100), flush=True)


def main():
    B.header()
    prevC = B.lag(C, 1)
    r = C / prevC - 1
    old = np.array([str(d) < "2015-06-01" for d in B.D])[:, None]  # 2015-06-01 前漲跌幅上限 7%
    up = np.nan_to_num(np.where(old, r >= 0.064, r >= 0.094) & (C >= H * 0.9999), nan=0.0).astype(float)
    cs = np.cumsum(up, axis=0)
    n20 = cs - np.vstack([np.zeros((20, B.S)), cs[:-20]])
    F = K.f_rev & K.f_eps & (C > K.MA20)
    if "1" in PART:
        print("=== 近 20 天漲停次數（全部股票）===")
        for nm, m in (("0 次", n20 == 0), ("1 次", n20 == 1), ("2 次", n20 == 2), ("3 次以上", n20 >= 3), ("5 次以上", n20 >= 5)):
            run("漲停 " + nm, m & (C > 0))
        print("=== F 訊號 × 漲停次數 ===")
        run("F（基準）", F)
        for nm, m in (("0 次", n20 == 0), ("1 次", n20 == 1), ("2 次以上", n20 >= 2)):
            run("F＋漲停 " + nm, F & m)
    if "2" in PART:
        print("=== 連續漲停後隔天開盤買（看隔天開盤漲多少）===")
        st = np.zeros_like(up)
        for t in range(1, B.T):
            st[t] = (st[t - 1] + 1) * up[t]
        g = np.vstack([O[1:] / C[:-1] - 1, np.full((1, B.S), np.nan)])
        for k in (1, 2, 3):
            s = st == k if k < 3 else st >= 3
            n = "%d 根%s" % (k, "以上" if k == 3 else "")
            run("連續漲停 " + n + "、隔天開高不到 5%", s & (g < 0.05), 5)
            run("連續漲停 " + n + "、隔天開高 5～9%", s & (g >= 0.05) & (g < 0.09), 5)
    if "3" in PART:
        print("=== 平順動能（過去 240 天、跳過最近 20 天）===")
        mom = B.lag(C, 20) / B.lag(C, 240) - 1
        pos = np.nan_to_num((r > 0), nan=0).astype(float)
        neg = np.nan_to_num((r < 0), nan=0).astype(float)
        d = np.cumsum(neg - pos, axis=0) / 220
        idc = B.lag(d, 20) - B.lag(d, 240)  # 越小＝上漲天數越多＝漲得越平順
        ok = B.BASE_OK & np.isfinite(mom)
        top = np.zeros_like(ok)
        smooth, jump = np.zeros_like(ok), np.zeros_like(ok)
        for t in range(240, B.T):
            j = np.where(ok[t])[0]
            if len(j) < 100:
                continue
            w = j[mom[t, j] >= np.quantile(mom[t, j], 0.8)]
            top[t, w] = True
            q = np.quantile(idc[t, w], [1 / 3, 2 / 3])
            smooth[t, w[idc[t, w] <= q[0]]] = True
            jump[t, w[idc[t, w] >= q[1]]] = True
        run("動能前 20%", top, 20)
        run("動能前 20%、漲得平順", smooth, 20)
        run("動能前 20%、靠幾天大漲", jump, 20)
        run("F＋動能平順", F & smooth)
        run("F＋動能靠大漲", F & jump)



if __name__ == "__main__":
    main()

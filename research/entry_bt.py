"""
research/entry_bt.py - 進場時機能不能提高勝率（2026-12-05 使用者要求「增加策略的勝率和準確度」）
訊號：營收創新高＋年增 20%＋EPS 年增 20%＋站上月線（每次新出現算一次）；賣法＝漲 10% 先賣一半＋停損 12%＋回落 10% 出場（最多 40 天）
進場方式比較：A 隔天開盤買　B 掛收盤價 −2%（3 天內碰到才成交）　C 掛收盤價 −4%（5 天）　D 隔天開盤比收盤高超過 2% 就不追（放棄）
              E 大盤在月線上才買　F 訊號後第一個收黑 K 的隔天開盤買（5 天內）
注意：沒成交的單要算進去（0 報酬），否則會高估；另外列「只看有成交」的勝率和「每個訊號平均」
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上；扣成本 0.585%
用法：python research/entry_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as ID  # noqa: E402

T, S, C, O, HI, LO, YR = B.T, B.S, B.C, B.O, B.HI, B.LO, B.YR
COST = 0.00585


def run(e, j, buy):
    """從第 e 天以 buy 價買進，沿用 idea_bt 的『賣一半』賣法"""
    n = 40
    if e + n >= T or not (buy > 0):
        return np.nan
    stop = buy * 0.88
    peak, armed, half_done, half_px = buy, False, False, 0.0
    for k in range(e, e + n):
        if k > e and B.JUMP[k, j]:
            return ID.fin("half", buy, C[k - 1, j], half_done, half_px)
        if k > e and C[k - 1, j] < stop:
            return ID.fin("half", buy, O[k, j] or C[k - 1, j], half_done, half_px)
        if not half_done and HI[k, j] >= buy * 1.10:
            half_done, half_px = True, max(O[k, j] if k > e else buy * 1.10, buy * 1.10)
            stop = max(stop, buy)
        peak = max(peak, C[k, j])
        if peak >= buy * 1.10:
            armed = True
        if armed:
            stop = max(stop, peak * 0.90)
    return ID.fin("half", buy, C[e + n - 1, j], half_done, half_px)


def entry(kind, t, j):
    """回傳 (進場日, 買價)；沒成交回傳 None"""
    if t + 8 >= T:
        return "skip"
    c0 = C[t, j]
    if kind == "A":
        return (t + 1, O[t + 1, j])
    if kind in ("B", "C"):
        lim, days = (c0 * 0.98, 3) if kind == "B" else (c0 * 0.96, 5)
        for e in range(t + 1, t + 1 + days):
            if LO[e, j] <= lim:
                return (e, min(O[e, j], lim))
        return None
    if kind == "D":
        return None if O[t + 1, j] > c0 * 1.02 else (t + 1, O[t + 1, j])
    if kind == "F":
        for e in range(t + 1, t + 6):
            if C[e, j] < O[e, j] and e + 1 < T:
                return (e + 1, O[e + 1, j])
        return None
    return "skip"


def report(name, sig, kind, gate=None):
    rows, fills, tot = [], 0, 0
    for t, j in sig:
        if gate is not None and not gate[t]:
            continue
        r = entry(kind, t, j)
        if isinstance(r, str):
            continue
        tot += 1
        if r is None:
            continue
        v = run(r[0], j, r[1])
        if np.isnan(v):
            continue
        fills += 1
        rows.append((t, v))
    if fills < 100:
        print("・%s：成交 %d 筆（太少）" % (name, fills))
        return
    r = np.array([x[1] for x in rows])
    yr = np.array([YR[x[0]] for x in rows])
    a, b = yr <= 2020, yr >= 2021
    print("・%s：訊號 %d、成交 %d（%d%%）｜成交的勝率 %d%%、平均 %+.1f%%｜每個訊號平均 %+.2f%%（沒成交算 0）｜前段 %d%%／後段 %d%%" % (
        name, tot, fills, fills * 100 // tot, round((r > 0).mean() * 100), r.mean() * 100, r.sum() / tot * 100,
        round((r[a] > 0).mean() * 100) if a.any() else 0, round((r[b] > 0).mean() * 100) if b.any() else 0), flush=True)


def main():
    B.header()
    sig = ID.onsets(K.f_rev & K.f_eps & (K.C > K.MA20))
    sig = [(t, j) for t, j in sig if t + 8 < T]
    print("訊號共 %d 筆（營收創新高＋年增 20%%＋EPS 年增 20%%＋站上月線）\n" % len(sig))
    mk = K.f_mkt[:, 0]
    report("A 隔天開盤買（基準）", sig, "A")
    report("B 掛收盤價 −2%（3 天內）", sig, "B")
    report("C 掛收盤價 −4%（5 天內）", sig, "C")
    report("D 隔天開高超過 2% 不追", sig, "D")
    report("E 大盤（0050）在月線上才買、隔天開盤", sig, "A", gate=mk)
    report("F 第一個收黑 K 的隔天開盤買（5 天內）", sig, "F")
    report("E＋B 大盤在月線上、掛 −2%", sig, "B", gate=mk)


if __name__ == "__main__":
    main()

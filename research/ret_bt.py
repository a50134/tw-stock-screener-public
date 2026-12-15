"""
research/ret_bt.py - 以「長期總報酬」為目標的賣法與進場時機測試（2026-12-15 使用者：要長期總報酬高，不是只要勝率）
訊號：營收獲利訊號 F（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線），同一檔 10 天內只算第一次
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、扣成本 0.585%
賣法參數：停損 s（收盤跌破買價 −s、隔天開盤賣）、先賣一半的漲幅 h（None＝不先賣）、從最高收盤回落 tr 賣（啟動條件＝漲過 h，h 空則漲過 10%）、最多抱 maxd 天、可選「收盤跌破月線賣」
指標：勝率、平均每筆、平均抱幾天、「資金滿檔輪動的年化」＝(1+每筆幾何平均)^(250/平均天數)−1（假設賣掉馬上有下一筆，偏樂觀，只用來比較賣法）、前段（≤2020）／後段（≥2021）平均
注意：賣法參數是在同一份資料上比出來的，挑最高的會高估；只看「前後段方向一致、差距夠大」的
用法：python research/ret_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import idea_bt as I  # noqa: E402
import full_bt as B  # noqa: E402
import kline_bt as K  # noqa: E402

T, S, C, O, HI = B.T, B.S, B.C, B.O, B.HI
COST = I.COST
MA20 = I.MA20


def sim(t, j, stop=0.12, half=0.10, trail=0.10, maxd=40, ma_exit=False):
    """回傳 (報酬, 抱幾天) 或 (nan, 0)"""
    e = t + 1
    if e + 1 >= T or not (O[e, j] > 0) or e + maxd - 1 >= T:
        return np.nan, 0
    buy = O[e, j]
    st = buy * (1 - stop)
    peak, armed, hd, hpx = buy, False, False, 0.0
    arm_at = buy * (1 + (half if half else 0.10))

    def fin(px, k):
        r = (0.5 * (hpx / buy - 1) + 0.5 * (px / buy - 1) if hd else px / buy - 1) - COST
        return r, k - e + 1

    for k in range(e, e + maxd):
        if k > e and B.JUMP[k, j]:
            return fin(C[k - 1, j], k)
        if k > e and (C[k - 1, j] < st or (ma_exit and C[k - 1, j] < MA20[k - 1, j])):
            return fin(O[k, j] or C[k - 1, j], k)
        if half and not hd and HI[k, j] >= buy * (1 + half):
            hd, hpx = True, max(O[k, j] if k > e else buy * (1 + half), buy * (1 + half))
            st = max(st, buy)
        if C[k, j] > peak:
            peak = C[k, j]
        if trail and peak >= arm_at:
            st = max(st, peak * (1 - trail))
    return fin(C[e + maxd - 1, j], e + maxd - 1)


def rep(name, ev, **kw):
    rows = [(t,) + sim(t, j, **kw) for t, j in ev]
    rows = [x for x in rows if not np.isnan(x[1])]
    r = np.array([x[1] for x in rows])
    d = np.array([x[2] for x in rows], float)
    yr = np.array([B.D[x[0]][:4] for x in rows]).astype(int)
    g = np.exp(np.mean(np.log1p(np.maximum(r, -0.99)))) - 1
    ann = (1 + g) ** (250 / d.mean()) - 1
    a, b = yr <= 2020, yr >= 2021
    print("・%s：%d 筆、勝率 %d%%、平均 %+.2f%%、幾何 %+.2f%%、平均抱 %.0f 天、滿檔年化 %+.0f%%｜前段 %+.2f%%／後段 %+.2f%%" % (
        name, len(r), round((r > 0).mean() * 100), r.mean() * 100, g * 100, d.mean(), ann * 100, r[a].mean() * 100, r[b].mean() * 100), flush=True)


def main():
    B.header()
    import boll_combo_bt as BC
    sig = BC.f_rev & BC.f_eps & (C > MA20)
    ev = I.onsets(K.thin(sig & B.BASE_OK))
    print("F 訊號 %d 筆\n=== 賣法（現行＝停損 12%%、漲 10%% 先賣一半、回落 10%%、最多 40 天）===" % len(ev))
    rep("現行", ev)
    for s in (0.08, 0.10, 0.15, 0.20, 0.30):
        rep("停損 %d%%" % round(s * 100), ev, stop=s)
    for tr in (0.07, 0.15, 0.20, 0.25):
        rep("回落 %d%% 才賣" % round(tr * 100), ev, trail=tr)
    for h in (None, 0.15, 0.20, 0.30):
        rep("先賣一半的漲幅 %s" % (("%d%%" % round(h * 100)) if h else "不先賣"), ev, half=h)
    for md in (20, 60, 90, 120):
        rep("最多抱 %d 天" % md, ev, maxd=md)
    rep("加：收盤跌破月線就賣", ev, ma_exit=True)
    rep("長抱組合：停損 15%、回落 20%、不先賣、120 天", ev, stop=0.15, trail=0.20, half=None, maxd=120)
    rep("長抱組合：停損 12%、回落 15%、先賣一半 20%、90 天", ev, stop=0.12, trail=0.15, half=0.20, maxd=90)
    rep("長抱組合：停損 20%、回落 25%、不先賣、250 天", ev, stop=0.20, trail=0.25, half=None, maxd=250)

    print("\n=== 進場時機（現行賣法）===")
    mk = BC.f_mkt
    m5 = np.repeat((B.MC / B.lag(B.MC, 5) - 1)[:, None], S, axis=1)
    for nm, m in (("全部", sig), ("0050 在月線上", sig & mk), ("0050 在月線下", sig & ~mk),
                  ("0050 5 日漲跌 > −3%", sig & (m5 > -0.03)), ("0050 5 日跌超過 5%", sig & (m5 <= -0.05)),
                  ("0050 5 日跌超過 8%", sig & (m5 <= -0.08))):
        e2 = I.onsets(K.thin(m & B.BASE_OK))
        rep(nm, e2)
    print("\n=== 同一日前幾名才買（訊號多的日子分散）===")
    ev_by = {}
    for t, j in ev:
        ev_by.setdefault(t, []).append(j)
    big = [(t, j) for t, js in ev_by.items() if len(js) >= 8 for j in js]
    small = [(t, j) for t, js in ev_by.items() if len(js) < 8 for j in js]
    rep("同日訊號 ≥8 檔（市場一窩蜂）", big)
    rep("同日訊號 <8 檔", small)


if __name__ == "__main__":
    main()

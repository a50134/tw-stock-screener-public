"""
research/pattern_full_bt.py - 圖形型態全市場重測（2026-12-11 使用者貼量化通「11 種常見組合 K 線型態」文章）
2026-11-16 用市值前 150 檔測過（倖存者偏差、不算數），現在用 hist-data 2014～2026 全市場（含已下市）重測
轉折點：前後 3 天最高（最低）＝高點（低點），要過 3 天才看得到（不偷看未來）；看突破當天往前 60 天內已確認的轉折點
突破訊號：收盤創 20 天新高（且前一天不是），並突破型態的壓力線；隔天開盤買、賣法＝停損 12%＋漲 10% 先賣一半＋回落 10% 賣
型態：頭肩底、上升三角、對稱三角、下降楔形、箱型向上突破、多頭旗形、V 型反轉（圓弧底太主觀，不測）；每種也測「突破放量 1.5 倍」
用法：python research/pattern_full_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kline_bt as K  # noqa: E402
import idea_bt as I  # noqa: E402
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V
NAMES = ["頭肩底", "上升三角", "對稱三角", "下降楔形", "箱型向上突破", "多頭旗形", "V 型反轉"]


def pivots(h, l):
    ph, pl = [], []
    for t in range(3, len(h) - 3):
        wh, wl = h[t - 3:t + 4], l[t - 3:t + 4]
        if not np.isnan(wh).any() and h[t] == wh.max():
            ph.append(t)
        if not np.isnan(wl).any() and l[t] == wl.min():
            pl.append(t)
    return ph, pl


def line_at(p1, v1, p2, v2, t):
    return v1 + (v2 - v1) * (t - p1) / (p2 - p1) if p2 != p1 else v1


def detect():
    out = {n: np.zeros((T, S), bool) for n in NAMES}
    for j in range(S):
        c, h, l = C[:, j], HI[:, j], LO[:, j]
        ok = ~np.isnan(c)
        if ok.sum() < 150:
            continue
        ph, pl = pivots(h, l)
        if len(ph) < 2 or len(pl) < 2:
            continue
        ph_a, pl_a = np.array(ph), np.array(pl)
        for t in range(80, T):
            if np.isnan(c[t]) or np.isnan(c[t - 1]):
                continue
            w = c[t - 20:t]
            if np.isnan(w).any() or not (c[t] > np.nanmax(w)):
                continue
            hs = ph_a[(ph_a <= t - 3) & (ph_a >= t - 60)]
            ls = pl_a[(pl_a <= t - 3) & (pl_a >= t - 60)]
            # 頭肩底
            if len(ls) >= 3:
                a, b, d = ls[-3:]
                if l[b] < min(l[a], l[d]) * 0.97 and abs(l[a] / l[d] - 1) <= 0.05:
                    mid = [x for x in hs if a < x < d]
                    if len(mid) >= 1 and c[t] > np.mean([h[x] for x in mid[:2]]) and c[t - 1] <= np.mean([h[x] for x in mid[:2]]) * 1.02:
                        out["頭肩底"][t, j] = True
            if len(hs) >= 2 and len(ls) >= 2:
                h1, h2 = hs[-2], hs[-1]
                l1, l2 = ls[-2], ls[-1]
                top = max(h[h1], h[h2])
                flat_hi = abs(h[h1] / h[h2] - 1) <= 0.02
                if flat_hi and l[l2] >= l[l1] * 1.02 and c[t] > top and c[t - 1] <= top * 1.02:
                    out["上升三角"][t, j] = True
                lh = line_at(h1, h[h1], h2, h[h2], t)
                if h[h2] < h[h1] and l[l2] > l[l1] and c[t] > lh and c[t - 1] <= lh * 1.02:
                    out["對稱三角"][t, j] = True
                if h[h2] < h[h1] and l[l2] < l[l1] and (h[h1] - l[l1]) > (h[h2] - l[l2]) and c[t] > lh and c[t - 1] <= lh * 1.02:
                    out["下降楔形"][t, j] = True
                if flat_hi and abs(l[l1] / l[l2] - 1) <= 0.03 and abs(h[h1] / h[h2] - 1) <= 0.03:
                    height = top / min(l[l1], l[l2]) - 1
                    if 0.05 <= height <= 0.25 and c[t] > top and c[t - 1] <= top * 1.02:
                        out["箱型向上突破"][t, j] = True
            # 多頭旗形：5～25 天前結束的旗桿（15 天內漲 20% 以上），之後整理不超過旗桿漲幅一半，突破整理高點
            for end in range(t - 5, t - 25, -4):
                if end < 20 or np.isnan(c[end]) or np.isnan(c[end - 15]):
                    continue
                if c[end] / c[end - 15] - 1 >= 0.20:
                    seg = h[end:t]
                    if len(seg) and not np.isnan(seg).any() and np.nanmin(l[end:t]) >= c[end] - (c[end] - c[end - 15]) * 0.5 and c[t] > np.nanmax(seg):
                        out["多頭旗形"][t, j] = True
                        break
            # V 型：20～10 天前到 10 天內跌 20% 以上，之後回升超過跌幅 60%，今天突破 10 天高
            top0 = np.nanmax(c[t - 20:t - 10]) if not np.isnan(c[t - 20:t - 10]).all() else np.nan
            bot = np.nanmin(c[t - 10:t]) if not np.isnan(c[t - 10:t]).all() else np.nan
            if top0 == top0 and bot == bot and bot <= top0 * 0.80 and c[t] >= bot + 0.6 * (top0 - bot) and c[t] > np.nanmax(h[t - 10:t]):
                out["V 型反轉"][t, j] = True
    return out


def main():
    B.header()
    sig = detect()
    vol = V >= 1.5 * B.ma(V, 50)
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    ev = I.onsets(rnd & B.BASE_OK)
    I.stat("隨便買（對照）→ 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    new_hi = np.zeros((T, S), bool)
    for t in range(21, T):
        new_hi[t] = C[t] > np.nanmax(C[t - 20:t], axis=0)
    ev = I.onsets(K.thin(new_hi & B.BASE_OK))
    I.stat("對照：只是創 20 天新高（沒有型態）→ 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    for nm in NAMES:
        for lab, m in ((nm, sig[nm]), (nm + "＋放量 1.5 倍", sig[nm] & vol)):
            ev = I.onsets(K.thin(m & B.BASE_OK))
            I.stat(lab + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
            I.stat(lab + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))


if __name__ == "__main__":
    main()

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


def main3():
    """2026-12-11 使用者貼 stockwarden／IG 的 K 線型態文章（網站連不上，用標準定義）：補測其餘常見型態
    偏多型態放在「低檔」（月線下＋5 日跌 5%），偏空型態放在「高檔」（月線上＋5 日漲 5%），都跟同位置的對照組比"""
    import boll_combo_bt as K
    B.header()
    mk = K.f_mkt
    hi_zone = (C > MA20) & (C / sh(C, 5) - 1 >= 0.05)
    o1, c1, h1, l1 = sh(O), sh(C), sh(HI), sh(LO)
    o2, c2 = sh(O, 2), sh(C, 2)
    b1 = np.abs(c1 - o1)
    inv_hammer = ok_bar & (upper_sh >= 2 * np.abs(body)) & (upper_sh >= 0.5 * rng) & (lower_sh <= 0.15 * rng)
    doji = ok_bar & (np.abs(body) <= 0.1 * rng)
    piercing = red & (c1 < o1) & (O < l1) & (C > (o1 + c1) / 2) & (C < o1)
    dark_cloud = black & (c1 > o1) & (O > h1) & (C < (o1 + c1) / 2) & (C > o1)
    bull_harami = red & (c1 < o1) & (O > c1) & (C < o1) & (b1 >= 0.02 * o1)
    bear_harami = black & (c1 > o1) & (O < c1) & (C > o1) & (b1 >= 0.02 * o1)
    soldiers = red & (c1 > o1) & (c2 > o2) & (C > c1) & (c1 > c2) & (O > o1) & (O < c1) & (o1 > o2) & (o1 < c2)
    crows = black & (c1 < o1) & (c2 < o2) & (C < c1) & (c1 < c2) & (O < o1) & (O > c1) & (o1 < o2) & (o1 > c2)
    shooting = inv_hammer & (O < sh(HI)) & hi_zone
    morning_doji = red & (sh(doji.astype(float)) > 0) & big_black2 & (C >= (o2 + c2) / 2)
    evening = black & (sh(C) > sh(O)) & False
    evening = black & ((c2 - o2) / o2 >= 0.02) & (np.abs(c1 - o1) <= 0.3 * (c2 - o2)) & (C <= (o2 + c2) / 2)
    print("=== 對照組 ===")
    run("低檔（月線下＋5 日跌 5%）", low_zone)
    run("低檔＋大盤在月線下", low_zone & ~mk)
    run("高檔（月線上＋5 日漲 5%）", hi_zone)
    print("=== 偏多型態（低檔）===")
    for nm, m in (("倒錘", inv_hammer), ("十字星", doji), ("刺透線", piercing), ("陽孕線", bull_harami),
                  ("紅三兵", soldiers), ("早晨十字星", morning_doji), ("晨星", morning)):
        run(nm + "＋低檔", m & low_zone)
        run(nm + "＋低檔＋大盤在月線下", m & low_zone & ~mk)
    print("=== 偏空型態（高檔）：看之後是不是比對照組差 ===")
    for nm, m in (("吊人線（錘子形）", hammer), ("流星", shooting), ("烏雲罩頂", dark_cloud), ("陰孕線", bear_harami),
                  ("黑三鴉", crows), ("夜星", evening), ("空頭吞噬", bear_eng)):
        run(nm + "＋高檔", m & hi_zone)


def ema(x, n):
    """指數移動平均（缺值沿用前一天）"""
    a = 2.0 / (n + 1)
    out = np.full(x.shape, np.nan)
    cur = np.full(x.shape[1], np.nan)
    for t in range(x.shape[0]):
        v = x[t]
        new = np.where(np.isnan(cur), v, np.where(np.isnan(v), cur, a * v + (1 - a) * cur))
        out[t] = cur = new
    return out


LINE = None


def exit_line(t, j, maxd=120, stop=None):
    """收盤跌破指定均線（全域 LINE）隔天開盤賣；stop 有值就另外設停損；最多 maxd 天（紅線巴來巴去法：不設停損、抱到跌破紅線）"""
    e = t + 1
    if e + 1 >= T or not (O[e, j] > 0):
        return np.nan
    buy = O[e, j]
    for k in range(e + 1, min(e + maxd, T)):
        if B.JUMP[k, j]:
            return C[k - 1, j] / buy - 1 - I.COST
        if C[k - 1, j] < LINE[k - 1, j] or (stop and C[k - 1, j] < buy * (1 - stop)):
            return (O[k, j] or C[k - 1, j]) / buy - 1 - I.COST
    k = min(e + maxd, T) - 1
    return C[k, j] / buy - 1 - I.COST


def exit_yellow(t, j, maxd=60, stop=0.12):
    """黃綠紅出場：收盤跌破黃線（EMA50）隔天開盤賣；也設 12% 停損；最多 maxd 天"""
    e = t + 1
    if e + 1 >= T or not (O[e, j] > 0):
        return np.nan
    buy = O[e, j]
    for k in range(e + 1, min(e + maxd, T)):
        if B.JUMP[k, j]:
            return C[k - 1, j] / buy - 1 - I.COST
        if C[k - 1, j] < buy * (1 - stop) or C[k - 1, j] < E50[k - 1, j]:
            return (O[k, j] or C[k - 1, j]) / buy - 1 - I.COST
    k = min(e + maxd, T) - 1
    return C[k, j] / buy - 1 - I.COST


E50 = None


def main4():
    """2026-12-11 使用者貼 CMoney 溫首盛「黃綠紅海撈操作法」：
    長期：EMA50（黃）>EMA120（綠）>EMA240（紅）多頭排列，破黃停損
    攻擊訊號：MACD 多方控盤（DIF 與 MACD 都在 0 軸上）＋紅兵發散（柱狀體紅色且變長）／綠兵收斂（柱狀體綠色且變短）
    籌碼：三大法人同買（這裡用外資＋投信，近 5 日都買超；資料沒有自營商）
    中期：一目均衡表站上雲帶；短期：布林通道突破（用收盤突破上軌近似）"""
    global E50
    import boll_combo_bt as K
    B.header()
    E50, E120, E240 = ema(C, 50), ema(C, 120), ema(C, 240)
    e12, e26 = ema(C, 12), ema(C, 26)
    dif = e12 - e26
    sig = ema(dif, 9)
    hist = dif - sig
    bull_arr = (E50 > E120) & (E120 > E240) & (C > E50)
    ctrl = (dif > 0) & (sig > 0)
    red_exp = ctrl & (hist > 0) & (hist > sh(hist))
    green_con = ctrl & (hist < 0) & (hist > sh(hist))
    fi5 = B.ma(B.nn(B.FI), 5) > 0 if hasattr(B, "ma") else B.FI > 0
    it5 = B.ma(B.nn(B.IT), 5) > 0 if hasattr(B, "ma") else B.IT > 0
    inst = fi5 & it5
    hh = B.rmax(HI, 52)
    ll = B.rmin(LO, 52)
    h9, l9 = B.rmax(HI, 9), B.rmin(LO, 9)
    h26, l26 = B.rmax(HI, 26), B.rmin(LO, 26)
    spa = sh((h9 + l9) / 2 / 2 + (h26 + l26) / 2 / 2, 26)
    spb = sh((hh + ll) / 2, 26)
    above_cloud = C > np.maximum(spa, spb)
    base_n = B.BASE_OK
    print("=== 黃綠紅（長期）===")
    for nm, m in (("多頭排列（黃>綠>紅、收盤在黃線上）", bull_arr),
                  ("多頭排列＋MACD 紅兵發散", bull_arr & red_exp),
                  ("多頭排列＋MACD 綠兵收斂（整理末端）", bull_arr & green_con),
                  ("多頭排列＋紅兵發散＋外資投信近 5 日都買超", bull_arr & red_exp & inst),
                  ("多頭排列＋紅兵發散＋站上一目雲帶", bull_arr & red_exp & above_cloud),
                  ("多頭排列＋紅兵發散＋外資投信買＋站上雲帶", bull_arr & red_exp & inst & above_cloud)):
        ev = I.onsets(thin(m & base_n))
        I.stat(nm + " → 賣法（停損 12%、漲 10% 先賣一半）", ev, lambda t, j: I.exit_sim(t, j, "half"))
        I.stat(nm + " → 破黃線（EMA50）出場", ev, lambda t, j: exit_yellow(t, j))
    print("=== 對照：空頭排列（黃<綠<紅）不碰 ===")
    bear_arr = (E50 < E120) & (E120 < E240) & (C < E50)
    ev = I.onsets(thin(bear_arr & base_n))
    I.stat("空頭排列 → 賣法（停損 12%、漲 10% 先賣一半）", ev, lambda t, j: I.exit_sim(t, j, "half"))
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    ev = I.onsets(rnd & base_n)
    I.stat("隨便買（對照）→ 賣法（停損 12%、漲 10% 先賣一半）", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat("隨便買（對照）→ 破黃線（EMA50）出場", ev, lambda t, j: exit_yellow(t, j))


def main5():
    """2026-12-11 使用者再貼 CMoney 文章：紅線巴來巴去法（站上 EMA240 買、跌破賣）、一目均衡表全部排列、一目兩線貼合"""
    global LINE
    B.header()
    E50, E120, E240 = ema(C, 50), ema(C, 120), ema(C, 240)
    h9, l9, h26, l26, h52, l52 = B.rmax(HI, 9), B.rmin(LO, 9), B.rmax(HI, 26), B.rmin(LO, 26), B.rmax(HI, 52), B.rmin(LO, 52)
    tenkan, kijun = (h9 + l9) / 2, (h26 + l26) / 2
    spa, spb = sh((tenkan + kijun) / 2, 26), sh((h52 + l52) / 2, 26)
    base_n = B.BASE_OK
    half = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
    print("=== 紅線巴來巴去法（站上紅線 EMA240 買，跌破紅線賣）===")
    cross = (C > E240) & (sh(C) <= sh(E240))
    ev = I.onsets(thin(cross & base_n, 20))
    LINE = E240
    I.stat("站上紅線 → 抱到跌破紅線（不停損，最多 120 天）", ev, lambda t, j: exit_line(t, j))
    I.stat("站上紅線 → 跌破紅線或停損 12%", ev, lambda t, j: exit_line(t, j, 120, 0.12))
    I.stat("站上紅線 → 現行賣法（停損 12%、漲 10% 先賣一半）", ev, half)
    ev2 = I.onsets(thin(cross & base_n & (E50 > E240), 20))
    I.stat("站上紅線＋黃線已在紅線上 → 現行賣法", ev2, half)
    print("=== 一目均衡表排列：收盤＞轉換線＞樞紐線＞EMA50＞先行1＞先行2（文章的波段噴出要訣）===")
    align = (C > tenkan) & (tenkan > kijun) & (kijun > E50) & (E50 > spa) & (spa > spb)
    align2 = (C > tenkan) & (tenkan > kijun) & (E50 > spa) & (spa > spb)
    bull = (E50 > E120) & (E120 > E240)
    LINE = E50
    for nm, m in (("完整排列（轉換線＞樞紐線＞EMA50＞先行1＞先行2）", align), ("完整排列＋黃綠紅多頭排列", align & bull),
                  ("簡化排列（不要求樞紐線＞EMA50）", align2)):
        ev = I.onsets(thin(m & base_n))
        I.stat(nm + " → 現行賣法", ev, half)
        I.stat(nm + " → 破黃線出場", ev, lambda t, j: exit_line(t, j, 60, 0.12))
    print("=== 一目兩線貼合：轉換線與樞紐線貼在一起（差 0.5% 內）後，轉換線向上穿越樞紐線 ===")
    tight = np.abs(tenkan - kijun) <= 0.005 * kijun
    was_tight = tight | (sh(tight.astype(float)) > 0) | (sh(tight.astype(float), 2) > 0)
    gc = (tenkan > kijun * 1.0) & ~tight & was_tight & (C > tenkan)
    for nm, m in (("貼合後轉換線穿越樞紐線且收盤在轉換線上", gc), ("＋黃綠紅多頭排列", gc & bull), ("＋收盤在雲帶上", gc & (C > np.maximum(spa, spb)))):
        ev = I.onsets(thin(m & base_n))
        I.stat(nm + " → 現行賣法", ev, half)
        I.stat(nm + " → 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    ev = I.onsets(rnd & base_n)
    I.stat("隨便買（對照）→ 現行賣法", ev, half)
    I.stat("隨便買（對照）→ 抱 20 天", ev, lambda t, j: I.hold_ret(t, j, 20))


G = {}


def exit_art(t, j, maxd=40, stop=0.12):
    """文章的短線被動賣出：收盤跌破轉換線、或月線敏感帶轉不敏感（EMA20<SMA20）、或 MACD 紅兵轉綠兵；另設停損 12%、最多 maxd 天"""
    e = t + 1
    if e + 1 >= T or not (O[e, j] > 0):
        return np.nan
    buy = O[e, j]
    tk, e20, s20, hs = G["tenkan"], G["ema20"], G["sma20"], G["hist"]
    for k in range(e + 1, min(e + maxd, T)):
        if B.JUMP[k, j]:
            return C[k - 1, j] / buy - 1 - I.COST
        i = k - 1
        if C[i, j] < buy * (1 - stop) or C[i, j] < tk[i, j] or e20[i, j] < s20[i, j] or (hs[i, j] <= 0 < hs[i - 1, j]):
            return (O[k, j] or C[i, j]) / buy - 1 - I.COST
    k = min(e + maxd, T) - 1
    return C[k, j] / buy - 1 - I.COST


def main6():
    """2026-12-11 使用者貼 CMoney 溫首盛「6 進場策略」（短線）：①三大法人同買 ②黃綠紅多頭排列 ③收盤在轉換線上
    ④收盤突破布林修正箱上箱價 ⑤MACD 紅兵（DIF／MACD 在 0 軸上、綠轉紅頭 3 天內最佳）⑥月線敏感帶敏感（EMA20＞SMA20）
    賣點（被動）：跌破轉換線、EMA20＜SMA20、紅兵轉綠兵（主動：布林上軌背離、MACD 紅兵背離，這裡不測）
    資料沒有自營商，①用外資＋投信近 5 日都買超"""
    B.header()
    E50, E120, E240 = ema(C, 50), ema(C, 120), ema(C, 240)
    e12, e26 = ema(C, 12), ema(C, 26)
    dif = e12 - e26
    sig = ema(dif, 9)
    hist = dif - sig
    ctrl = (dif > 0) & (sig > 0)
    h9, l9, h26, l26 = B.rmax(HI, 9), B.rmin(LO, 9), B.rmax(HI, 26), B.rmin(LO, 26)
    tenkan = (h9 + l9) / 2
    sma20 = B.ma(C, 20)
    ema20 = ema(C, 20)
    sd = np.sqrt(np.maximum(B.ma(C * C, 20) - sma20 ** 2, 0))
    UB, LB = sma20 + 2 * sd, sma20 - 2 * sd
    touchU, touchL = HI >= UB, LO <= LB
    brk = np.zeros((T, S), bool)
    brk_long = np.zeros((T, S), bool)  # 整理時間長（上箱價到突破超過 10 天）
    lastH, lastD = np.full(S, np.nan), np.full(S, -999)
    has_low = np.zeros(S, bool)
    for t in range(T):
        valid = ~np.isnan(lastH) & has_low & ((t - lastD) <= 80) & ((t - lastD) >= 3)
        b = touchU[t] & valid & (C[t] > np.nan_to_num(lastH, nan=1e18))
        brk[t] = b
        brk_long[t] = b & ((t - lastD) >= 10)
        tu = touchU[t] & ~np.isnan(HI[t])
        lastH = np.where(tu, HI[t], lastH)
        lastD = np.where(tu, t, lastD)
        has_low = np.where(tu, False, has_low | (touchL[t] & ~np.isnan(lastH)))
    brk5 = np.zeros((T, S), bool)
    for k in range(5):
        brk5[k:] |= brk[:T - k]
    G.update(tenkan=tenkan, ema20=ema20, sma20=sma20, hist=hist)
    bull = (E50 > E120) & (E120 > E240)
    s1 = B.ma(B.nn(B.FI), 5) > 0
    s1 = s1 & (B.ma(B.nn(B.IT), 5) > 0)
    s3 = C > tenkan
    green_to_red = (hist > 0) & (np.minimum(sh(hist), np.minimum(sh(hist, 2), sh(hist, 3))) <= 0)
    s5 = ctrl & (hist > 0) & (hist > sh(hist))
    s5f = ctrl & green_to_red & (hist > sh(hist))
    s6 = ema20 > sma20
    combos = (
        ("②③⑥ 黃綠紅＋站上轉換線＋月線敏感", bull & s3 & s6),
        ("②③⑤⑥ ＋MACD 紅兵", bull & s3 & s5 & s6),
        ("②③⑤⑥ ＋紅兵頭 3 天（綠轉紅）", bull & s3 & s5f & s6),
        ("②③④⑥ ＋突破修正箱（近 5 天）", bull & s3 & brk5 & s6),
        ("②③④⑤⑥ 五項", bull & s3 & brk5 & s5 & s6),
        ("①②③④⑤⑥ 六項全齊（外資投信代替三大法人）", s1 & bull & s3 & brk5 & s5 & s6),
        ("①②③⑤⑥（不要求突破箱）", s1 & bull & s3 & s5 & s6),
        ("④ 單獨：突破修正箱（整理超過 10 天）", brk_long),
        ("④ 單獨：突破修正箱（任何時間）", brk),
    )
    for nm, m in combos:
        ev = I.onsets(thin(m & B.BASE_OK))
        I.stat(nm + " → 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
        I.stat(nm + " → 文章賣法（破轉換線／敏感帶轉弱／紅轉綠）", ev, lambda t, j: exit_art(t, j))
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    ev = I.onsets(rnd & B.BASE_OK)
    I.stat("隨便買（對照）→ 現行賣法", ev, lambda t, j: I.exit_sim(t, j, "half"))
    I.stat("隨便買（對照）→ 文章賣法", ev, lambda t, j: exit_art(t, j))


def main7():
    """營收獲利訊號（營收創新高＋年增 20%＋EPS 年增 20%＋站上月線）與跌深晨星 並用：各自在大盤強／弱時的表現、聯集、交集"""
    import boll_combo_bt as K
    B.header()
    A = K.f_rev & K.f_eps & (C > MA20)
    mk = K.f_mkt
    ms = (morning | morning_doji_mask()) & low_zone & ~mk
    half = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
    for nm, m in (("營收獲利訊號（全部）", A), ("營收獲利訊號＋大盤在月線上", A & mk), ("營收獲利訊號＋大盤在月線下", A & ~mk),
                  ("跌深晨星／早晨十字星＋大盤在月線下", ms), ("聯集（兩種訊號任一個）", A | ms),
                  ("交集（兩種同時符合）", A & ms)):
        ev = I.onsets(thin(m & B.BASE_OK))
        I.stat(nm + " → 現行賣法", ev, half)


def morning_doji_mask():
    o1, c1 = sh(O), sh(C)
    o2, c2 = sh(O, 2), sh(C, 2)
    doji = ok_bar & (np.abs(body) <= 0.1 * rng)
    return red & (sh(doji.astype(float)) > 0) & ((o2 - c2) / o2 >= 0.02) & (C >= (o2 + c2) / 2)


if __name__ == "__main__":
    main7() if len(sys.argv) > 2 and sys.argv[2] == "7" else (main5(), main6()) if len(sys.argv) > 2 and sys.argv[2] == "56" else main5() if len(sys.argv) > 2 and sys.argv[2] == "5" else main4() if len(sys.argv) > 2 and sys.argv[2] == "4" else main3() if len(sys.argv) > 2 and sys.argv[2] == "3" else main2() if len(sys.argv) > 2 and sys.argv[2] == "2" else main()

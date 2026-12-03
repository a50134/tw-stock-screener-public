"""
research/boll_ma_bt.py - 布林通道＋均線上揚策略（2026-12-03 使用者：「華通飆股你沒推薦，要再加布林通道和均線上揚策略嗎？」）
資料：hist-data 2014～2026 全市場含已下市；均量 500 張以上、非 ETF；隔天開盤買、扣成本
訊號：①剛收盤突破布林上軌（20 日、2 倍標準差）＋月線上揚 ②再加 5>10>20 日線多頭排列 ③再加量 ≥ 20 日均量 1.5 倍
      ④沿上軌走（%b>0.8）＋月線季線都上揚 ⑤布林收窄後開口（帶寬一年來最窄 20% 之後突破上軌）＋月線上揚
      另外分「突破前 5 天已漲 25% 以上（像華通）」跟「漲幅還小」兩種
出場：抱 20／60 天；停損 12%＋目標 20%（20 天）；大盤 0050 在月線上才買
用法：python research/boll_ma_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402
import improve_bt as I  # noqa: E402

T, S, C, V = B.T, B.S, B.C, B.V
MA5, MA10, MA20, MA60 = B.ma(C, 5), B.ma(C, 10), B.ma(C, 20), B.ma(C, 60)
M2 = B.ma(C * C, 20)
SD = np.sqrt(np.maximum(M2 - MA20 ** 2, 0))
UP, LOW = MA20 + 2 * SD, MA20 - 2 * SD
PB = np.where(UP > LOW, (C - LOW) / (UP - LOW), np.nan)
BW = np.where(MA20 > 0, 4 * SD / MA20, np.nan)
rise20 = MA20 > B.lag(MA20, 1)
rise20b = MA20 > B.lag(MA20, 3)
rise60 = MA60 > B.lag(MA60, 3)
firstbreak = (C > UP) & (B.lag(C, 1) <= B.lag(UP, 1))
vr = V / np.maximum(B.lag(B.ma(V, 20), 1), 1)
g5 = C / B.lag(C, 5) - 1
bwmin = B.rmin(BW, 20)
bw_rank = np.full((T, S), np.nan)
for t in range(140, T):
    h = BW[t - 120:t]
    bw_rank[t] = (np.nan_to_num(h, nan=9) < bwmin[t]).mean(axis=0)  # 這 20 天的最窄帶寬，在過去 120 天裡排第幾（越小越窄）
squeeze = bw_rank <= 0.2
sq_recent = B.rmax(squeeze.astype(float), 10) > 0


def main():
    B.header()
    mkt_ok = (B.MC > I.M20)[:, None]
    sigs = {
        "① 突破布林上軌＋月線上揚": firstbreak & rise20b,
        "② ①＋5>10>20 日線多頭排列": firstbreak & rise20b & (MA5 > MA10) & (MA10 > MA20),
        "③ ①＋量 1.5 倍以上": firstbreak & rise20b & (vr >= 1.5),
        "④ 沿上軌（%b>0.8）＋月線季線都上揚": (PB > 0.8) & rise20b & rise60 & (C > MA60),
        "⑤ 布林收窄後開口＋月線上揚": firstbreak & rise20b & sq_recent,
    }
    for nm, s in sigs.items():
        print("=== %s ===" % nm)
        B.stat_stock(nm + " → 抱 20 天", s)
        B.stat_stock(nm + " → 抱 60 天", s, R=B.R60, dedupe=20)
        for sub, m in (("突破前 5 天已漲 25% 以上（追高，像華通）", g5 >= 0.25), ("突破前 5 天漲幅 10% 以下", g5 <= 0.10)):
            B.stat_stock(nm + "｜" + sub + " → 抱 20 天", s & m)
        B.stat_stock(nm + "｜大盤 0050 在月線上 → 抱 20 天", s & mkt_ok)
        ev = I.events(s & B.BASE_OK)
        for rn, rule in (I.RULES[1], I.RULES[4]):
            rs = [I.run_exit(t, j, rule) for t, j in ev]
            print("　出場「%s」：%s" % (rn, I.summ(rs, [I.YR(t) for (t, j), r in zip(ev, rs) if r is not None and not np.isnan(r)])))
        print()


if __name__ == "__main__":
    main()

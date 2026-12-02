"""
research/tv_20261202_bt.py - 11/29～12/02 財經節目說法回測（hist-data：2014 起全市場、含已下市）
買法同 research/full_bt.py（隔天開盤買、均量 500 張以上、除權息跳空跳過、跟同一天全部股票比）
用法：python research/tv_20261202_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import full_bt as B  # noqa: E402

T, S, C, O, HI, LO, V, FI = B.T, B.S, B.C, B.O, B.HI, B.LO, B.V, B.FI
MC, MO, D = B.MC, B.MO, B.D
M1 = B.mfwd(1)


def ma1(x, n):
    return B.ma(x[:, None], n)[:, 0]


MA5, MA20, MA60, MA120 = B.ma(C, 5), B.ma(C, 20), B.ma(C, 60), B.ma(C, 120)
MM20 = ma1(MC, 20)


def part_streak():
    print("=== ① 錢線 12/01 奎國：大盤連漲第 8 天，短線可能拉回 — 0050 2014 起 ===")
    up = np.zeros(T, bool)
    up[1:] = MC[1:] > MC[:-1]
    run = np.zeros(T, int)
    for t in range(1, T):
        run[t] = run[t - 1] + 1 if up[t] else 0
    for k in (5, 6, 7, 8):
        s = run == k
        B.stat_mkt("連漲剛好 %d 天 → 隔天（開盤買、收盤賣）" % k, s, M1)
        B.stat_mkt("連漲剛好 %d 天 → 5 天" % k, s, B.M5)
    print("・今天 0050 連漲 %d 天（%s）" % (run[-1], D[-1]))
    print()


def part_dip_add():
    print("=== ② 錢線 12/01 志源：大盤每跌 5% 加碼一次 ETF，比較會賺 — 0050 2014 起，每月固定存一樣多的錢 ===")
    month = np.array([d[:7] for d in D])
    first = np.r_[True, month[1:] != month[:-1]]
    ok = ~np.isnan(MC)
    # A. 定期定額：每月第一個交易日收盤買 1 份
    shA = sum(1 / MC[t] for t in range(T) if first[t] and ok[t])
    paid = sum(1 for t in range(T) if first[t] and ok[t])
    # B. 每月存 1 份現金；0050 從最近高點每多跌 5%（5、10、15%…）就把手上現金全部買進
    cash, shB, peak, lvl, buys = 0.0, 0.0, -1.0, 0, 0
    for t in range(T):
        if not ok[t]:
            continue
        if first[t]:
            cash += 1
        if MC[t] > peak:
            peak, lvl = MC[t], 0
        dd = 1 - MC[t] / peak
        if dd >= 0.05 * (lvl + 1) and cash > 0:
            shB += cash / MC[t]
            cash, buys = 0.0, buys + 1
            lvl = int(dd / 0.05)
    end = MC[ok][-1]
    vA, vB = shA * end, shB * end + cash
    print("・共存 %d 個月（%d 份錢）" % (paid, paid))
    print("・A 每月定期定額：最後市值 %.1f 份（%+.0f%%）" % (vA, (vA / paid - 1) * 100))
    print("・B 只在跌 5%%、10%%…時加碼（共買 %d 次，手上還有 %.1f 份現金沒買）：最後 %.1f 份（%+.0f%%）" % (buys, cash, vB, (vB / paid - 1) * 100))
    # C. 跌 5% 才買，但同時有一半錢定期定額
    cash, shC, peak, lvl = 0.0, 0.0, -1.0, 0
    for t in range(T):
        if not ok[t]:
            continue
        if first[t]:
            shC += 0.5 / MC[t]
            cash += 0.5
        if MC[t] > peak:
            peak, lvl = MC[t], 0
        dd = 1 - MC[t] / peak
        if dd >= 0.05 * (lvl + 1) and cash > 0:
            shC += cash / MC[t]
            cash = 0.0
            lvl = int(dd / 0.05)
    vC = shC * end + cash
    print("・C 一半定期定額、一半等跌 5%% 加碼：最後 %.1f 份（%+.0f%%）" % (vC, (vC / paid - 1) * 100))
    # 每年分開看：每年 1 月起各自開始，抱到資料最後
    print("・各年開始算（到今天）：", end="")
    out = []
    for y in range(2014, int(D[-1][:4])):
        idx = [t for t in range(T) if ok[t] and int(D[t][:4]) >= y]
        a = sum(1 / MC[t] for t in idx if first[t]) * end
        n = sum(1 for t in idx if first[t])
        cash, sh, peak, lvl = 0.0, 0.0, -1.0, 0
        for t in idx:
            if first[t]:
                cash += 1
            if MC[t] > peak:
                peak, lvl = MC[t], 0
            dd = 1 - MC[t] / peak
            if dd >= 0.05 * (lvl + 1) and cash > 0:
                sh += cash / MC[t]
                cash = 0.0
                lvl = int(dd / 0.05)
        b = sh * end + cash
        out.append("%d 年起 定期定額 %+.0f%%／跌 5%% 加碼 %+.0f%%" % (y, (a / n - 1) * 100, (b / n - 1) * 100))
    print("；".join(out))
    print()


def part_lead_ma20():
    print("=== ③ 錢線 11/30：比大盤早站上月線的股票是 12 月的領頭羊 ===")
    cross = (C > MA20) & (B.lag(C, 1) <= B.lag(MA20, 1))
    mkt_below = (MC < MM20)[:, None]
    B.stat_stock("個股剛站上月線、大盤（0050）還在月線下（領先大盤）", cross & mkt_below)
    B.stat_stock("個股剛站上月線、大盤已在月線上", cross & ~mkt_below)
    B.stat_stock("個股剛站上月線（全部）", cross)
    dn = (MC < ma1(MC, 60))[:, None]
    B.stat_stock("領先大盤站上月線，而且大盤在季線下（跌深後）", cross & mkt_below & dn)
    print()


def part_ma5():
    print("=== ④ 錢線 12/01 奎國：強勢股沿 5 日線操作，回測 5 日線就買 ===")
    strong = (MA5 > MA20) & (MA20 > MA60) & (MA20 > B.lag(MA20, 5))
    touch = (LO <= MA5) & (C >= MA5)
    B.stat_stock("多頭（5>20>60 日線、月線上揚）回測 5 日線沒破 → 20 天", strong & touch)
    B.stat_stock("多頭回測 5 日線沒破 → 5 天", strong & touch, R=B.R5, dedupe=5)
    B.stat_stock("多頭排列的所有日子 → 20 天（對照）", strong)
    B.stat_stock("多頭排列的所有日子 → 5 天（對照）", strong, R=B.R5, dedupe=5)
    far = strong & (C / MA5 - 1 > 0.08)
    B.stat_stock("多頭但離 5 日線 8% 以上（說要小心）→ 5 天", far, R=B.R5, dedupe=5)
    print()


def part_align():
    print("=== ⑤ 理財 12/01：收盤在月線上、月線>季線>半年線（標準多頭排列），大盤還沒站穩時特別強 ===")
    al = (C > MA20) & (MA20 > MA60) & (MA60 > MA120)
    new = al & ~B.lag(al.astype(float), 1).astype(bool)
    B.stat_stock("剛變成多頭排列", new)
    B.stat_stock("剛變成多頭排列、大盤在月線下", new & (MC < MM20)[:, None])
    B.stat_stock("剛變成多頭排列、大盤在月線上", new & (MC >= MM20)[:, None])
    print()


def part_deep_fi():
    print("=== ⑥ 理財 12/01：跌很深、離半年線還有 40% 空間，外資開始回補 → 至少有一段反彈 ===")
    fi = np.nan_to_num(FI)
    buy = np.ones((T, S), bool)
    for k in range(5):
        buy &= (B.lag(fi, k) > 0) if k else (fi > 0)
    deep = C <= MA120 / 1.4
    deep2 = C <= MA120 / 1.25
    B.stat_stock("離半年線 40% 以上（股價≤半年線÷1.4）＋外資連 5 天買超", deep & buy)
    B.stat_stock("離半年線 25% 以上＋外資連 5 天買超", deep2 & buy)
    B.stat_stock("離半年線 40% 以上（不看外資，對照）", deep)
    B.stat_stock("離半年線 25% 以上（不看外資，對照）", deep2)
    print()


def main():
    B.header()
    part_streak()
    part_dip_add()
    part_lead_ma20()
    part_ma5()
    part_align()
    part_deep_fi()


if __name__ == "__main__":
    main()

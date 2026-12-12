"""
research/tv_20261211_bt.py - 12/11 錢線百分百（上、中、下集）說法回測（hist-data 2014～2026 全市場含已下市；均量 500 張以上、隔天開盤買）
賣法＝現行（停損 12%、漲 10% 先賣一半、回落 10% 賣）與抱 20 天；對照＝隨便買
① 台積電／全市場「1 月上漲機率最高」「年底作帳」（智霖：台積電 10 年 1 月上漲機率 80%）
② 博傑：大盤急跌末段，位階高、在年線上的股票會補跌；年線負乖離 20% 以上的弱勢股可能領先破底
③ 智霖：資金緊縮時「買大不買小」（用 20 日均成交值當大小）
④ 陳龍：融資減幅超過大盤跌幅＝反攻訊號（0050 20 天）
⑤ 智霖：季線跟半年線死亡交叉不等於中空（個股季線下穿半年線之後、0050 同）
⑥ 智霖三道濾網：營收年月雙增（營收創新高＋年增 20%）、股價在季線附近或之上、外資投信近 5 日買超，大盤破季線時
用法：python research/tv_20261211_bt.py hist資料夾
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import idea_bt as I  # noqa: E402
import kline_bt as KL  # noqa: E402

T, S, C, V, D = B.T, B.S, B.C, B.V, B.D
MC = B.MC
HALF = lambda t, j: I.exit_sim(t, j, "half")  # noqa: E731
H20 = lambda t, j: I.hold_ret(t, j, 20)  # noqa: E731


def run(name, mask, gap=10):
    ev = I.onsets(KL.thin(mask & B.BASE_OK, gap))
    I.stat(name + " → 現行賣法", ev, HALF)
    I.stat(name + " → 抱 20 天", ev, H20)


def main():
    B.header()
    rnd = np.zeros((T, S), bool)
    rnd[::10] = True
    run("隨便買（對照）", rnd, 0)
    mc5 = MC / B.lag(MC[:, None], 5)[:, 0] - 1
    mc20 = MC / B.lag(MC[:, None], 20)[:, 0] - 1
    crash = np.repeat((mc5 <= -0.06)[:, None], S, axis=1)
    weak = np.repeat((MC < B.ma(MC[:, None], 60)[:, 0])[:, None], S, axis=1)
    ma240, ma60, ma120 = B.ma(C, 240), B.ma(C, 60), B.ma(C, 120)

    print("=== ① 月份效應：全部股票平均，每個月第一個交易日開盤買、抱到月底收盤（每年一票）===")
    mon = np.array([d[:7] for d in D])
    rets = {}
    for m in sorted(set(mon)):
        idx = np.nonzero(mon == m)[0]
        if len(idx) < 15 or idx[0] < 1:
            continue
        t0, t1 = idx[0], idx[-1]
        ok = B.BASE_OK[t0 - 1] & (B.JC[t1 + 1] - B.JC[t0] == 0) & (V[t0] > 0)
        r = C[t1][ok] / B.O[t0][ok] - 1
        r = r[~np.isnan(r) & (B.O[t0][ok] > 0)]
        if len(r) > 100:
            rets[m] = (r.mean(), (r > 0).mean(), len(r))
    for mo in range(1, 13):
        xs = [v for k, v in rets.items() if int(k[5:]) == mo]
        print("・%2d 月：平均 %+.1f%%、上漲家數比 %d%%、%d 年中 %d 年平均為正" % (mo, np.mean([x[0] for x in xs]) * 100, round(np.mean([x[1] for x in xs]) * 100), len(xs), sum(1 for x in xs if x[0] > 0)))
    j2330 = B.CODES.index("2330") if "2330" in B.CODES else None
    if j2330 is not None:
        up = {}
        for m in sorted(set(mon)):
            idx = np.nonzero(mon == m)[0]
            if len(idx) < 15 or idx[0] < 1:
                continue
            a, b = C[idx[0] - 1, j2330], C[idx[-1], j2330]
            if a > 0 and b > 0:
                up[m] = b / a - 1
        print("・台積電 月漲跌（月底收盤 vs 上月底收盤，原始價格未還原息）：")
        for mo in range(1, 13):
            xs = [v for k, v in up.items() if int(k[5:]) == mo]
            print("　%2d 月：上漲 %d/%d 年（%d%%）、平均 %+.1f%%" % (mo, sum(1 for x in xs if x > 0), len(xs), round(100 * np.mean([x > 0 for x in xs])), np.mean(xs) * 100))

    print("=== ② 大盤急跌（0050 五日跌 6% 以上）當天，依個股位階分，買進後的表現 ===")
    run("急跌日＋收盤在年線上（強勢股）", crash & (C > ma240), 5)
    run("急跌日＋年線下 0～20%", crash & (C < ma240) & (C >= ma240 * 0.8), 5)
    run("急跌日＋年線下 20% 以上（弱勢股）", crash & (C < ma240 * 0.8), 5)

    print("=== ③ 大盤在季線下（資金緊）：買大不買小（用 20 日均成交值分組）===")
    val = B.ma(C * V, 20)
    q80 = np.nanpercentile(np.where(B.BASE_OK, val, np.nan), 80, axis=1)[:, None]
    q20 = np.nanpercentile(np.where(B.BASE_OK, val, np.nan), 20, axis=1)[:, None]
    big, small = val >= q80, val <= q20
    for nm, m in (("大盤季線下＋最大 2 成", weak & big), ("大盤季線下＋最小 2 成", weak & small),
                  ("大盤季線上＋最大 2 成", ~weak & big), ("大盤季線上＋最小 2 成", ~weak & small)):
        run(nm, m & rnd, 0)

    print("=== ⑤ 季線下穿半年線（死亡交叉）之後 ===")
    dc = (ma60 < ma120) & (B.lag(ma60, 1) >= B.lag(ma120, 1))
    run("個股季線下穿半年線 → 之後", dc, 20)
    run("個股季線下穿半年線＋收盤在年線上", dc & (C > ma240), 20)

    print("=== ⑥ 智慧三道濾網（大盤破季線時）：營收創新高＋年增 20%、股價在季線附近或之上、外資投信近 5 日買超 ===")
    near = C >= ma60 * 0.97
    inst = (B.ma(B.nn(B.FI), 5) > 0) & (B.ma(B.nn(B.IT), 5) > 0)
    run("三道濾網（大盤破季線）", weak & K.f_rev & near & inst, 10)
    run("營收創新高＋年增 20%＋季線附近（大盤破季線，不要求法人）", weak & K.f_rev & near, 10)
    run("三道濾網（大盤在季線上）", ~weak & K.f_rev & near & inst, 10)
    run("營收獲利訊號（營收＋EPS，大盤破季線）", weak & K.f_rev & K.f_eps & (C > K.MA20), 10)

    print("=== ④ 融資減幅超過大盤跌幅（0050，20 天）===")
    mg = B.MKT_MG
    mgc = mg / np.where(np.roll(mg, 20) > 0, np.roll(mg, 20), np.nan) - 1
    sig = (mc20 <= -0.10) & (mgc <= mc20)
    sig0 = mc20 <= -0.10
    M20 = B.mfwd(20)
    B.stat_mkt("0050 20 天跌 10% 以上（對照）→ 20 天", sig0, M20)
    B.stat_mkt("0050 20 天跌 10% 以上＋融資減幅超過大盤跌幅 → 20 天", sig, M20)
    B.stat_mkt("0050 20 天跌 10% 以上＋融資減幅沒超過 → 20 天", sig0 & ~sig, M20)


if __name__ == "__main__":
    main()

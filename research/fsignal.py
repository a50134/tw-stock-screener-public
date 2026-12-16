"""
research/fsignal.py - 每晚「營收獲利訊號 F＋同日訊號多＋放寬賣法」名單（2026-12-16 使用者同意加進每晚報告）
F＝營收創 12 個月新高＋年增 20%＋最新一季 EPS 為正且年增 20%＋收盤在月線上（均量 500 張以上、非 ETF）
出手日＝同一天符合 F 的 ≥8 檔且訊號日在月內 8～23 日（回測 2014～2026、2,598 檔含已下市：勝率 67%、每筆平均 +4.15%）；≥8 檔但不在 8～23 日 65%／+3.26%；<8 檔 57%／+0.7%
賣法（放寬A）：停損 12%（收盤跌破隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；從最高收盤回落 15% 賣；最多抱 90 個交易日
輸出：純文字（不含持股、資金），給 send_report.py --discord-only。用法：python research/fsignal.py hist資料夾 > 檔案
"""
import gzip
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import funnel3_bt as FB  # noqa: E402

T, C, D = B.T, B.C, B.D
TOP = 10


def main():
    t = T - 1
    names = json.load(open(os.path.join(B.H, "meta.json"), encoding="utf-8"))["names"]
    ok = B.BASE_OK[t] & ~np.isnan(C[t])
    R = FB.rev_mask(lambda f: f["hi12"] and f["yoy"] >= 0.2)
    E = FB.fin_mask(lambda f: FB.ok(f["eps"], f["eps_ly"], 0.2))
    F = R & E & (C > K.MA20)
    cand = [int(j) for j in np.nonzero(F[t] & ok)[0]]
    n = len(cand)
    d = D[t]
    dom = int(d[8:10])
    rev = json.load(gzip.open(os.path.join(B.H, "rev.json.gz"), "rt", encoding="utf-8"))
    months = sorted(rev)

    def yoy(c):
        ym = months[-1]
        y, mo = int(ym[:4]), int(ym[5:])
        a, b = (rev.get(ym) or {}).get(c), (rev.get("%04d-%02d" % (y - 1, mo)) or {}).get(c)
        return (a / b - 1) * 100 if a and b else None

    if n >= 8 and 8 <= dom <= 23:
        mood = "🟢 出手日（同日 %d 檔、日期在 8～23 日）：回測勝率約 67%%、每筆平均約 +4%%" % n
    elif n >= 8:
        mood = "🟡 訊號多但日期不在 8～23 日（同日 %d 檔）：回測勝率約 65%%、每筆平均約 +3%%" % n
    else:
        mood = "⚪ 今天不是出手日（同日只有 %d 檔，要 8 檔以上）：回測這種日子每筆平均只有約 +0.7%%，建議不買或只用很小的金額" % n
    L = ["📌 營收獲利訊號（F）名單｜資料日 %s" % d, mood]
    m5 = B.MC[t] / B.MC[t - 5] - 1
    if m5 <= -0.06:  # 審查員：0050 五天跌 8% 以上時，F 跟同日隨機買差不多，沒有選股優勢
        L.append("⚠️ 大盤急跌（0050 近 5 天 %+.1f%%）：這種行情回測 F 沒有比隨機買好，隔天下跌機率也比平常高；「出手日」不是保證，買的話金額減半、09:30 後再下單。" % (m5 * 100))
    if n:
        order = sorted(cand, key=lambda j: -(yoy(B.CODES[j]) or -999))[:TOP]
        L.append("符合 F 的共 %d 檔，下面列月營收年增最大的前 %d 檔（這個排序沒有回測驗證，只是方便你看）：" % (n, len(order)))
        for j in order:
            c = B.CODES[j]
            px = C[t, j]
            y = yoy(c)
            L.append("・%s %s 收 %.2f｜月營收年增 %s｜停損約 %.2f、漲到約 %.2f 先賣一半" % (c, (names.get(c) or ["?"])[0], px, "%+.0f%%" % y if y is not None else "—", px * 0.88, px * 1.10))
    L.append("賣法：停損 12%（收盤跌破，隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；從最高收盤回落 15% 賣；最多抱 90 個交易日。")
    L.append("提醒：隔天開盤買；同一天要買好幾檔就分散小額（每筆最多賠 2% 的規則照舊）；大盤急跌時 F 沒有優勢，先看大盤。資料日若不是今天，表示全市場資料還沒更新完。")
    print("\n".join(L))


if __name__ == "__main__":
    main()

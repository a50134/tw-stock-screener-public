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
import re
import sys
import urllib.request

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boll_combo_bt as K  # noqa: E402
import full_bt as B  # noqa: E402
import funnel3_bt as FB  # noqa: E402

T, C, D = B.T, B.C, B.D
TOP = 10
COST = 0.00585
TRACK = os.environ.get("FTRACK", "ftrack.json")  # 績效追蹤記錄檔（每晚存回 ftrack-data 分支）
IND_NAME = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙", "10": "鋼鐵", "11": "橡膠",
            "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨", "20": "其他", "21": "化學", "22": "生技醫療",
            "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊", "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路", "30": "資訊服務",
            "31": "其他電子", "35": "綠能環保", "36": "數位雲端", "37": "運動休閒", "38": "居家生活"}


def jget(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8-sig", "replace"))


def risk_lists():
    """處置股、注意股（證交所＋櫃買官方公開資料）；抓不到的來源回傳在 miss 裡，訊息會明講，不當成沒事"""
    bad, miss = {}, []
    for nm, u, key in (("上市處置", "https://openapi.twse.com.tw/v1/announcement/punish", "Code"),
                       ("上市注意", "https://openapi.twse.com.tw/v1/announcement/notice", "Code"),
                       ("上櫃處置", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information", "SecuritiesCompanyCode"),
                       ("上櫃注意", "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information", "SecuritiesCompanyCode")):
        try:
            for r in jget(u):
                c = str(r.get(key, "")).strip()
                if c:
                    bad[c] = nm[2:]
        except Exception as e:
            miss.append(nm)
            print("風險名單抓取失敗：", nm, str(e)[:80], file=sys.stderr)
    return bad, miss


def industries():
    """{代號: 產業別代碼}（證交所、櫃買公司基本資料）"""
    out = {}
    for u in ("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"):
        try:
            for r in jget(u):
                c = str(r.get("公司代號") or r.get("SecuritiesCompanyCode") or "").strip()
                k = str(r.get("產業別") or r.get("SecuritiesIndustryCode") or "").strip()
                if c and k:
                    out[c] = k
        except Exception as e:
            print("產業別抓取失敗：", str(e)[:80], file=sys.stderr)
    return out


def track_sim(j, t0, stop=0.12, half=0.10, trail=0.15, maxd=90):
    """放寬賣法模擬：訊號日 t0，隔天開盤買。回傳 (報酬, 抱幾天, 已出場?)；還沒買到回傳 None"""
    e = t0 + 1
    if e >= T or not (B.O[e, j] > 0):
        return None
    buy = B.O[e, j]
    st, peak, hd, hpx, armed = buy * (1 - stop), buy, False, 0.0, False
    last = e

    def fin(px, k, done):
        r = (0.5 * (hpx / buy - 1) + 0.5 * (px / buy - 1) if hd else px / buy - 1) - COST
        return r, k - e + 1, done

    for k in range(e, min(T, e + maxd)):
        last = k
        if k > e and B.JUMP[k, j]:
            return fin(C[k - 1, j], k, True)
        if k > e and C[k - 1, j] < st:
            return fin(B.O[k, j] or C[k - 1, j], k, True)
        if not hd and B.HI[k, j] >= buy * (1 + half):
            hd, hpx = True, max(B.O[k, j] if k > e else buy * (1 + half), buy * (1 + half))
            st = max(st, buy)
        if C[k, j] > peak:
            peak = C[k, j]
        if peak >= buy * (1 + half):
            st = max(st, peak * (1 - trail))
    if e + maxd - 1 < T:
        return fin(C[e + maxd - 1, j], e + maxd - 1, True)
    return fin(C[last, j], last, False)  # 還沒結束：用最新收盤算帳面


def track_summary(tr):
    """績效追蹤：每晚的名單記下來，用放寬賣法追蹤實際結果（真實的事後驗證，不是回測）"""
    di = {d: i for i, d in enumerate(D)}
    ci = {c: i for i, c in enumerate(B.CODES)}
    groups = {"出手日": [], "其他日": []}
    for pk in tr.get("picks", []):
        t0 = di.get(pk["d"])
        if t0 is None:
            continue
        for c in pk["codes"]:
            j = ci.get(c)
            r = track_sim(j, t0) if j is not None else None
            if r:
                groups["出手日" if pk["flag"] == "出手日" else "其他日"].append(r)
    L = []
    for g, rows in groups.items():
        if not rows:
            continue
        done = [x[0] for x in rows if x[2]]
        run = [x[0] for x in rows if not x[2]]
        s = "・%s：已出場 %d 筆" % (g, len(done))
        if done:
            s += "（勝率 %d%%、平均 %+.1f%%）" % (round(sum(1 for x in done if x > 0) / len(done) * 100), sum(done) / len(done) * 100)
        s += "；進行中 %d 筆" % len(run)
        if run:
            s += "（帳面平均 %+.1f%%、賺的 %d 筆）" % (sum(run) / len(run) * 100, sum(1 for x in run if x > 0))
        L.append(s)
    return L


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
    L = ["📌 營收獲利訊號（F）名單｜資料日 %s" % d, mood,
         "（只當參考：2026-12-22 策略總檢討，10 年回測 F 資金年化約 +9.6%，抱 0050 約 +15.8%；主要資金放 0050，要試只用小錢）"]
    J = {"date": d, "n": n, "dom": dom, "flag": "出手日" if (n >= 8 and 8 <= dom <= 23) else ("訊號多" if n >= 8 else "普通日"), "mood": mood[2:], "items": [], "dropped": [], "warn": []}
    m5 = B.MC[t] / B.MC[t - 5] - 1
    J["m5"] = round(float(m5) * 100, 1)
    if m5 <= -0.06:  # 審查員：0050 五天跌 8% 以上時，F 跟同日隨機買差不多，沒有選股優勢
        J["warn"].append("大盤急跌：0050 近 5 天 %+.1f%%。回測這種行情 F 沒有比隨機買好，「出手日」不是保證，買的話金額減半、09:30 後再下單。" % (m5 * 100))
        L.append("⚠️ 大盤急跌（0050 近 5 天 %+.1f%%）：這種行情回測 F 沒有比隨機買好，隔天下跌機率也比平常高；「出手日」不是保證，買的話金額減半、09:30 後再下單。" % (m5 * 100))
    bad, miss = risk_lists()
    ind = industries()
    hist_codes = [B.CODES[j] for j in cand]
    kept = [j for j in cand if B.CODES[j] not in bad]
    dropped = [(B.CODES[j], bad[B.CODES[j]]) for j in cand if B.CODES[j] in bad]
    J["dropped"] = [{"code": c, "name": (names.get(c) or ["?"])[0], "why": k} for c, k in dropped]
    J["kept_n"] = len(kept)
    if miss:
        J["warn"].append("這些風險名單這次沒抓到（沒查到，不代表沒事）：" + "、".join(miss))
    if not ind:
        J["warn"].append("產業別這次沒抓到，「同產業最多 4 檔」沒有套用。")
    if dropped:
        L.append("已排除處置／注意股：" + "、".join("%s %s（%s）" % (c, (names.get(c) or ["?"])[0], k) for c, k in dropped))
    if not ind:
        L.append("⚠️ 產業別這次沒抓到，「同產業最多 4 檔」沒有套用。")
    if miss:
        L.append("⚠️ 這些風險名單這次沒抓到（沒查到，不代表沒事）：" + "、".join(miss))
    if kept:
        order, cnt = [], {}
        for j in sorted(kept, key=lambda j: -(yoy(B.CODES[j]) or -999)):
            k = ind.get(B.CODES[j])
            if k:
                if cnt.get(k, 0) >= 4:  # 同產業最多 4 檔（分散風險）；查不到產業別的不限制
                    continue
                cnt[k] = cnt.get(k, 0) + 1
            order.append(j)
        order = order[:TOP]
        L.append("符合 F 的共 %d 檔（排除後 %d 檔），下面列月營收年增最大的前 %d 檔、同產業最多 4 檔（這個排序沒有回測驗證，只是方便你看）：" % (n, len(kept), len(order)))
        for j in order:
            c = B.CODES[j]
            px = C[t, j]
            y = yoy(c)
            hi60 = np.nanmax(B.HI[max(0, t - 59):t + 1, j])
            stop = px * 0.88
            rr = (hi60 - px) / (px - stop) if hi60 > px else 0
            ma20 = np.nanmean(C[t - 19:t + 1, j])
            J["items"].append({"code": c, "name": (names.get(c) or ["?"])[0], "ind": IND_NAME.get(ind.get(c, ""), ""), "close": round(float(px), 2),
                               "pct": round(float((px / C[t - 1, j] - 1) * 100), 1), "yoy": None if y is None else round(float(y)), "stop": round(float(stop), 2),
                               "half": round(float(px * 1.10), 2), "hi60": round(float((hi60 / px - 1) * 100)), "rr": round(float(rr), 1),
                               "ma20": round(float((px / ma20 - 1) * 100), 1), "d5": round(float((px / C[t - 5, j] - 1) * 100), 1)})
            L.append("・%s %s（%s）收 %.2f｜月營收年增 %s｜停損約 %.2f、漲到約 %.2f 先賣一半｜離 60 日高 %+.0f%%、報酬風險比約 %.1f（參考）" % (
                c, (names.get(c) or ["?"])[0], IND_NAME.get(ind.get(c, ""), "產業?"), px, "%+.0f%%" % y if y is not None else "—", stop, px * 1.10,
                (hi60 / px - 1) * 100, rr))
    L.append("賣法：停損 12%（收盤跌破，隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；從最高收盤回落 15% 賣；最多抱 90 個交易日。")
    L.append("提醒：隔天開盤買；同一天要買好幾檔就分散小額（每筆最多賠 2% 的規則照舊）；大盤急跌時 F 沒有優勢，先看大盤。資料日若不是今天，表示全市場資料還沒更新完。")
    try:  # ETF 除息預告（證交所除權除息預告，未來 14 天）
        import datetime as dtm
        today = dtm.date.today()
        rows = []
        for r in jget("https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"):
            c = str(r.get("Code", "")).strip()
            if not c.startswith("00"):
                continue
            ds = re.sub(r"\D", "", str(r.get("Date", "")))
            if len(ds) == 7:
                dd = dtm.date(int(ds[:3]) + 1911, int(ds[3:5]), int(ds[5:]))
            elif len(ds) == 8:
                dd = dtm.date(int(ds[:4]), int(ds[4:6]), int(ds[6:]))
            else:
                continue
            if 0 <= (dd - today).days <= 14:
                rows.append((dd, c, r.get("Name", ""), r.get("CashDividend", "")))
        if rows:
            J["etf"] = [{"date": dd.strftime("%m/%d"), "code": c, "name": nm, "cash": str(cd).strip()} for dd, c, nm, cd in sorted(rows)[:15]]
            L.append("📅 近 14 天 ETF 除息預告（要領息，最後買進日是除息日的前一個交易日）：")
            for dd, c, nm, cd in sorted(rows)[:15]:
                L.append("・%s 除息：%s %s｜每股配 %s 元" % (dd.strftime("%m/%d"), c, nm, cd))
    except Exception as e:
        print("ETF 除息預告失敗：", str(e)[:80], file=sys.stderr)
    try:
        tr = json.load(open(TRACK, encoding="utf-8")) if os.path.exists(TRACK) else {"picks": []}
        if not any(x["d"] == d for x in tr["picks"]):
            tr["picks"].append({"d": d, "flag": "出手日" if (n >= 8 and 8 <= dom <= 23) else "其他日", "n": n, "codes": [B.CODES[j] for j in kept]})
        json.dump(tr, open(TRACK, "w", encoding="utf-8"), ensure_ascii=False)
        ts = track_summary(tr)
        J["track"] = ts
        if ts:
            L.append("📈 績效追蹤（每晚名單記下來，用放寬賣法追蹤，是事後真實結果；剛開始樣本少，先別下結論）：")
            L.extend(ts)
    except Exception as e:
        print("績效追蹤失敗：", e, file=sys.stderr)
    try:
        json.dump(J, open(os.environ.get("FJSON", "fsignal.json"), "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("輸出 JSON 失敗：", e, file=sys.stderr)
    print("\n".join(L))


if __name__ == "__main__":
    main()

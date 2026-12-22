"""
fpick.py - 晚報「可買」改用營收獲利訊號 F（2026-12-20 使用者決定：「照第 1、2 點改」）
F＝最新月營收創 12 個月新高且年增 20%＋最新一季 EPS 為正且年增 20%＋收盤在月線上＋20 日均量 500 張以上＋非 ETF
（跟 research/fsignal.py 22:10 的全市場名單同一個定義；這裡用晚報自己抓的 data.json 算，不用等 hist-data 21:23 補資料）
做法沿用 research/fsignal.py：排除處置股、注意股（證交所＋櫃買公開資料）、同產業最多 4 檔、出手日判斷、放寬賣法
（停損 12%、漲 10% 先賣一半、剩下停損拉到買進價、從最高收盤回落 15% 賣、最多 90 個交易日）
買法：隔天開盤買（回測就是開盤價買）；開盤比今天收盤高 3% 以上先不追（跟其他晚報段落一樣）
舊策略（彼得林區、週KD、三率三升、CAN SLIM 等）的名單不再進「可買」：sop_config.json 的 skip 已經停掉它們
"""
import json
import sys
import urllib.request

import analysis
import exits

NAME = "營收獲利訊號（F）"
CHASE = 0.03  # 開盤比今天收盤高 3% 以上先不追
STOP, HALF, TRAIL, MAXD = 0.12, 0.10, 0.15, 90  # 放寬賣法（跟 research/fsignal.py、exits.py 一樣）
IND_MAX = 4  # 同產業最多 4 檔
IND_NAME = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙", "10": "鋼鐵", "11": "橡膠",
            "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨", "20": "其他", "21": "化學", "22": "生技醫療",
            "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊", "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路", "30": "資訊服務",
            "31": "其他電子", "35": "綠能環保", "36": "數位雲端", "37": "運動休閒", "38": "居家生活"}


def jget(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8-sig", "replace"))


def risk_lists():
    """處置股、注意股（跟 research/fsignal.py 同一份來源）；抓不到的來源放在 miss，報告會明講"""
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
    """{代號: 產業別代碼}（證交所、櫃買公司基本資料，跟 research/fsignal.py 一樣）；data.json 的產業欄太粗（很多都是「電子工業」），不用"""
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


def is_stock(sid):
    """一般個股（4 碼數字、不是 00 開頭的 ETF）"""
    sid = str(sid)
    return len(sid) == 4 and sid.isdigit() and not sid.startswith("00")


def f_ok(s):
    """這檔今天符合 F 嗎（最後一天要有收盤價）"""
    if not is_stock(s.get("id")):
        return False
    c, v = s.get("c") or [], s.get("v") or []
    if len(c) < 20 or not c[-1] or any(x is None for x in c[-20:]):
        return False
    if c[-1] <= sum(c[-20:]) / 20:
        return False
    if sum(x or 0 for x in v[-20:]) / 20 < 500:
        return False
    return analysis.growth_score(s) == 2


def rev_yoy(s):
    """最新月營收年增率（%）；算不出來回傳 None"""
    rv = {x["m"]: x["v"] for x in (s.get("rev") or []) if x.get("v")}
    if not rv:
        return None
    m = sorted(rv)[-1]
    ly = rv.get("%d-%s" % (int(m[:4]) - 1, m[5:]))
    return (rv[m] / ly - 1) * 100 if ly else None


def mood(n, day):
    """出手日判斷（research/fsignal.py 的規則）。n 是晚報範圍內符合 F 的檔數，比全市場少，所以 ≥8 一定也是全市場 ≥8"""
    dom = int(day[8:10]) if day else 0
    if n >= 8 and 8 <= dom <= 23:
        return "出手日", "🟢 今天是出手日（符合 F 至少 %d 檔、日期在 8～23 日）：回測勝率約 67%%、每筆平均約 +4%%" % n
    if n >= 8:
        return "訊號多", "🟡 訊號多但日期不在 8～23 日（至少 %d 檔）：回測勝率約 65%%、每筆平均約 +3%%" % n
    return "普通日", ("⚪ 晚報範圍內符合 F 的只有 %d 檔（全市場要 8 檔以上才算出手日，以 22:10 的營收獲利訊號訊息為準）；"
                    "不是出手日時回測每筆平均只有約 +0.7%%，金額要小" % n)


def vkey(r):
    """排序：近 60 天波動由低到高（2026-12-20 回測：每晚全部 F 名單取波動最低 8 檔 65%／+3.15%，隨便挑 8 檔 61%／+2.69%，前後段都比較好；
    月營收年增最大 8 檔只有 59%／+1.98%，比隨便挑差，所以不用）"""
    return r["vol60"] if r.get("vol60") is not None else 9


def apply(plan, data, risk=True):
    """把 plan["rows"] 換成 F 名單（全部先標「可買」，之後 daily_run 的各道關卡再處理）。回傳摘要 dict
    網頁版跑出來的同一檔（網頁的 F 策略）保留健檢分數、真實紀錄等欄位；網頁有、這裡算不是 F 的不列"""
    old = {r.get("id"): r for r in plan.get("rows") or []}
    cand = [s for s in (data or {}).get("stocks", []) if f_ok(s)]
    bad, miss = risk_lists() if risk else ({}, [])
    ind = industries() if risk else {}
    day = (data or {}).get("asOf") or plan.get("date") or ""
    flag, txt = mood(len(cand), day)
    rows, dropped = [], []
    for s in cand:
        sid = s["id"]
        if sid in bad:
            dropped.append("%s %s（%s）" % (sid, s.get("name", ""), bad[sid]))
            continue
        c = s["c"][-1]
        r = {k: v for k, v in (old.get(sid) or {}).items() if k in ("grade", "score")}  # 網頁的「📜真實紀錄」是舊的 20 天算法，F 不用
        r.update(id=sid, name=s.get("name", ""), prev=c, lo=exits.tick(c * (1 - CHASE)), hi=exits.tick(c * (1 + CHASE)),
                 chase=exits.tick(c * (1 + CHASE)), stop=exits.tick(c * (1 - STOP)), t1=exits.tick(c * (1 + HALF)),
                 state="ok", strategies=[NAME], f=1, yoy=rev_yoy(s), vol60=analysis.vol60(s), ind=ind.get(sid, ""),
                 note="營收獲利訊號：隔天開盤買（開盤比今天收盤高 3% 以上先不追）")
        rows.append(r)
    # 同產業最多 4 檔（分散風險）：留近 60 天波動最低的（跟「可買」排序一樣）；查不到產業別的不限制
    cnt = {}
    for r in sorted(rows, key=vkey):
        k = r["ind"]
        if not k:
            continue
        cnt[k] = cnt.get(k, 0) + 1
        if cnt[k] > IND_MAX:
            r["state"], r["hold_why"] = "hold", "同產業（%s）今晚已經有 %d 檔，分散風險先不列可買" % (IND_NAME.get(k, k), IND_MAX)
    plan["rows"] = rows
    info = {"n": len(cand), "flag": flag, "mood": txt, "dropped": dropped, "miss": miss + ([] if ind or not risk else ["產業別（同產業最多 4 檔這次沒套用）"]), "web": len(old)}
    plan["fsig"] = info
    return info


def text(plan):
    """report_discord.txt 用的 F 段落（取代原本各策略的名單段落；完整說明在 Word 與後面的個股解析）"""
    info = plan.get("fsig") or {}
    rows = plan.get("rows") or []
    ok = sorted([r for r in rows if r.get("state") == "ok"], key=analysis.rank)
    hold = [r for r in rows if r.get("state") == "hold"]
    L = ["策略：%s（2026-12-22 起只當參考名單：10 年回測沒贏抱 0050，主要資金放 0050；舊策略已刪除）" % NAME,
         "條件：最新月營收創 12 個月新高且年增 20%＋最新一季 EPS 年增 20%＋收盤在月線上＋均量 500 張以上",
         info.get("mood", "")]
    if info.get("dropped"):
        L.append("已排除處置／注意股：" + "、".join(info["dropped"]))
    if info.get("miss"):
        L.append("⚠️ 這些風險名單這次沒抓到（沒查到，不代表沒事）：" + "、".join(info["miss"]))
    if plan.get("half"):
        L.append("🟡 " + plan["half"])
    if ok:
        L.append("🟢 可買 %d 檔（近 60 天股價較穩的排前面）：" % len(ok))
        for r in ok:
            L.append("・%s %s 收 %s｜%s｜月營收年增 %s" % (r["id"], r["name"], analysis.px(r["prev"]), analysis.advise_f(r),
                                                    "%+.0f%%" % r["yoy"] if r.get("yoy") is not None else "—"))
    if hold:
        L.append("⚪ 符合 F 的 %d 檔（都不列可買）：" % len(hold))
        for why, names in group_hold(hold):
            L.append("・%s：%s" % (why, "、".join(names)))
    if not rows:
        L.append("今晚沒有股票符合營收獲利訊號。")
    L.append("賣法：停損 12%（收盤跌破，隔天開盤賣）；漲 10% 先賣一半、剩下停損拉到買進價；從最高收盤回落 15% 賣；最多抱 90 個交易日。")
    return "\n".join(x for x in L if x)


def group_hold(rows, limit=12):
    """先觀望的股票依原因分組：[(原因, [名稱...])]"""
    g = {}
    for r in rows:
        g.setdefault(r.get("hold_why") or "先觀望", []).append(r.get("name") or r.get("id"))
    return [(k, v[:limit] + (["…"] if len(v) > limit else [])) for k, v in g.items()]


def extra_ids(path):
    """前一晚 22:10 全市場 F 名單（ftrack-data 分支的 ftrack.json 最後一天）：晚報要一起抓這些股票，F 名單才完整"""
    try:
        tr = json.load(open(path, encoding="utf-8"))
        picks = sorted(tr.get("picks") or [], key=lambda p: p.get("d", ""))
        return [str(c) for c in (picks[-1].get("codes") or [])] if picks else []
    except Exception:
        return []

"""
morning_web.py - 早上開盤檢查做成網頁用的資料（2026-12-23 使用者：「早上檢查一樣做成網頁，排版格式跟晚上一樣，附上選股策略、條件、理由及買賣點」）
輸出 am.json（只有選股與行情，沒有持股資金）：開盤前觀察、大盤 0050 開盤、國安基金／正2、每檔的開盤價與判斷、
選股策略、條件、為何選這檔、買賣點（進場、停損、停利、最長持有，照 strat_info.py＝程式裡的規則）
morning_check.py 在 09:01 抓完開盤價後呼叫 build()；morning.yml 存進 site-data 分支；網頁（f-board.html 的「早上檢查」分頁）讀它
名單＝前一晚晚報網頁（report.json）的每一檔＋其他策略段落列出的股票（sop_plan.json 的 extra）
"""
import datetime as dt

import exits
import strat_info

ST = strat_info.STRAT
RANK = {"buy": 0, "wait": 1, "no": 2, "none": 3, "watch": 4, "ref": 5, "hold": 6}


def fmt(v):
    return exits.px(v) if v is not None else "—"


def tk(v):
    return exits.tick(v) if v else None


def pos(px, prev, mx=None, stop=None, lo=None, chase_pct=0.03):
    """開盤價在哪裡：回傳 (state, 文字)；規則照各策略「開盤大漲 3% 以上不追、跌破停損不買、高於掛單上限等拉回」"""
    g = (px / prev - 1) if prev else 0
    if stop and px <= stop:
        return "no", "開盤 %s 已經跌破停損 %s，今天不買" % (fmt(px), fmt(stop))
    if g >= chase_pct:
        return "no", "開盤大漲 %+.1f%%，照規則不追" % (g * 100)
    if mx and px > mx:
        return "wait", "開盤 %s 高於掛單上限 %s：今天掛 %s 以下，13:30 前沒成交就不追" % (fmt(px), fmt(mx), fmt(mx))
    return "buy", "開盤 %s 在可買範圍：現在到 13:30 收盤前，掛 %s 以下買" % (fmt(px), fmt(min(px, mx) if mx else px))


def points(k, px, stop=None, t1=None, mx=None, lo=None):
    """買賣點：照 strat_info 的規則，能算價位的用開盤價算"""
    s = ST[k]
    out = [["進場", s["entry"] + ("；今天掛 %s～%s" % (fmt(lo), fmt(mx)) if lo and mx else "；今天掛 %s 以下" % fmt(mx) if mx else "")]]
    if s.get("sp") and px:
        out.append(["停損", "%s：用開盤價 %s 買的話是 %s" % (s["stop"], fmt(px), fmt(tk(px * (1 - s["sp"]))))])
    else:
        out.append(["停損", s["stop"] + (("（%s）" if k == "cycle" else "（以前一天收盤估約 %s）") % fmt(stop) if stop else "")])
    if s.get("hp") and px:
        out.append(["停利", "%s：用開盤價買的話漲到 %s 先賣一半" % (s["take"], fmt(tk(px * (1 + s["hp"]))))])
    else:
        out.append(["停利", s["take"] + ("（目標 %s）" % fmt(t1) if t1 and k == "cycle" else "")])
    out.append(["最長持有", s["maxd"]])
    if s.get("size"):
        out.append(["資金", s["size"]])
    return out


def kbar_today(k, dates, today, o, z):
    """前一晚的 K 棒再接上今天開盤（開盤到 09:01 的價），讓圖看得到今天開在哪"""
    if not k or not o:
        return k, dates
    c = z or o
    return k + [[o, max(o, c), min(o, c), c, 0]], (dates or []) + [today]


def ma_today(ma, k):
    """均線接上今天那根 K 棒：今天還沒收盤，均線留空（圖上畫到昨天）"""
    return {n: v + [None] * (len(k or []) - len(v)) for n, v in (ma or {}).items()} if ma and k else None


def build(P, R, q, pre="", rl=None, verdict=None, when_price=None, now=None):
    """P＝sop_plan.json、R＝前一晚 report.json（日期要對得上 P）、q＝{代號: (開盤, 最新, 昨收)}；
    verdict／when_price 用 morning_check 的同名函式（可買名單的判斷跟 LINE 圖卡一樣）"""
    now = now or dt.datetime.now()
    today = now.date().isoformat()
    if R and R.get("date") != P.get("date"):
        R = None
    rows = {r["id"]: r for r in P.get("rows", []) if r.get("lo") and r.get("stop")}
    items = []
    used = set()
    src = (R or {}).get("items") or [dict(id=r["id"], name=r.get("name", ""), f={}, k=None) for r in rows.values() if not str(r["id"]).startswith("00")]
    dates = (R or {}).get("dates") or []
    for x in src:
        r = rows.get(x["id"])
        if not r:
            continue
        o, z, y = q.get(x["id"], (None, None, None))
        px, prev = o or z, y or r.get("prev")
        f = x.get("f") or {}
        k, kd = kbar_today(x.get("k"), dates, today, px, z)
        it = {"id": x["id"], "name": x.get("name") or r.get("name", ""), "ind": x.get("ind", ""), "src": "f", "open": px, "prev": prev,
              "pct": round((px / prev - 1) * 100, 2) if px and prev else None, "lo": r["lo"], "hi": r["hi"], "stop": r["stop"], "t1": r.get("t1"),
              "k": k, "dates": kd, "ma": ma_today(x.get("ma"), k), "why": f.get("為何可能上漲", ""), "f": {kk: f[kk] for kk in ("營收", "籌碼", "技術面", "風險") if f.get(kk)}}
        hold = r.get("state") == "hold"
        if px is None:
            it["state"], it["line"] = "none", "還沒有開盤價，等開盤後自己看區間 %s～%s" % (fmt(r["lo"]), fmt(r["hi"]))
        elif verdict:
            kk, _, why = verdict(dict(r, prev=prev), px, P)
            if hold:
                where = "開盤 %s 在買進區間 %s～%s 內" % (fmt(px), fmt(r["lo"]), fmt(r["hi"])) if kk == "buy" else "開盤 %s：%s" % (fmt(px), why)
                ref = str(r.get("hold_why", "")).startswith("參考名單")
                it["state"] = "ref" if ref else "hold"
                it["line"] = ("參考名單，不建議用主要資金；" if ref else "先觀望（%s）；" % r.get("hold_why", "")) + where
            else:
                it["state"] = kk
                it["line"] = when_price(kk, dict(r, prev=prev), px, why) if when_price else why
        act = it.get("state") in ("buy", "wait", "ref")  # 今天可以掛單的才寫今天掛多少
        it["pts"] = points("f", px if (px and it.get("state") in ("buy", "ref")) else None, r["stop"], r.get("t1"), mx=r.get("chase") if act else None)
        items.append(it)
        used.add(x["id"])
    for p in (R or {}).get("extra") or P.get("extra") or []:
        kname = p.get("k")
        if kname not in ST:
            continue
        o, z, y = q.get(p["id"], (None, None, None))
        px, prev = o or z, y or p.get("close")
        k, kd = kbar_today(p.get("bars"), dates, today, px, z)
        it = {"id": p["id"], "name": p.get("name", ""), "ind": p.get("ind", ""), "src": kname, "open": px, "prev": prev,
              "pct": round((px / prev - 1) * 100, 2) if px and prev else None, "lo": p.get("lo"), "hi": p.get("max"), "stop": p.get("stop"), "t1": p.get("t1"),
              "k": k, "dates": kd, "ma": ma_today(p.get("ma"), k), "why": p.get("why", ""), "f": {}}
        mode = p.get("mode")
        if mode == "watch":
            it["state"], it["line"] = "watch", "今天不買：" + (p.get("next") or "先觀察")
        elif px is None:
            it["state"], it["line"] = "none", "還沒有開盤價"
        else:
            stt, line = pos(px, prev, p.get("max"), p.get("stop"), p.get("lo"))
            if mode == "ref":
                it["state"], it["line"] = "ref", "參考（策略總檢討後只當參考）；" + line
            else:
                it["state"], it["line"] = stt, line
        buyable = it["state"] in ("buy", "ref") and px
        act = it["state"] in ("buy", "wait", "ref")
        it["pts"] = points(kname, px if buyable and kname != "cycle" else None, p.get("stop"), p.get("t1"), p.get("max") if act else None, p.get("lo") if act else None)
        items.append(it)
    order = {k: i for i, k in enumerate(strat_info.ORDER)}
    items.sort(key=lambda it: (RANK.get(it.get("state"), 9), order.get(it["src"], 9)))
    out = {"date": today, "time": now.strftime("%H:%M"), "plan_date": P.get("date"), "risk": P.get("risk", ""), "rescue": P.get("rescue", ""),
           "core": P.get("core", ""), "pre": [x.strip().lstrip("・").strip() for x in (pre or "").splitlines() if x.strip()], "rl": [x.lstrip("・").strip() for x in rl or []], "items": items,
           "strat": {k: ST[k] for k in {it["src"] for it in items}}}
    m = (R or {}).get("market")
    o, z, y = q.get("0050", (None, None, None))
    if m or o:
        mk, md = kbar_today((m or {}).get("k"), (m or {}).get("dates"), today, o or z, z)
        out["market"] = {"open": o or z, "prev": y, "pct": round(((o or z) / y - 1) * 100, 2) if (o or z) and y else None,
                         "note": (m or {}).get("note", ""), "k": mk, "dates": md, "ma": ma_today((m or {}).get("ma"), mk)}
    return out

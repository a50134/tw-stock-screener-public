"""
savings.py - 存股月報（每月一次，只發 Discord：內容有你的持股，不可放進 LINE 或公開執行紀錄）

設定在私人專案 sop_config.json 的 savings（公開專案沒有這段，排程用 private_sync.py pull 併進來）：
  {"holdings": [
     {"id": "代號", "name": "名稱", "role": "bond",   # bond＝債券 ETF（附利率參考）；dca＝定期定額比較；其他＝只算領息
      "shares": 股數, "cost": 平均成本, "as_of": "股數與成本是哪天的 YYYY-MM-DD",
      "dca": 每月扣款金額, "dca_day": 每月幾號扣款, "paused": true/false（停扣）,
      "income_hint": 使用者說每月大約領多少（還沒記股數時用來推估）}, ...]}

月報內容：
  1. 本月領息：入帳日在這個月的現金股利（股數 × 每股配息），今年累計
  2. 接下來 60 天要除息的：每股配多少、估計可領多少、最後買進日
  3. 填息：最近一次除息後，股價有沒有漲回除息前一天的收盤價、花幾個交易日
  4. 定期定額比較（role=dca）：近 12 個月殖利率、近 1／3 年含息報酬、近 1 年最大跌幅、近 3 年每月扣款試算
  5. 債券 ETF 參考（role=bond）：美國 10／30 年期公債殖利率方向、利率變動對淨值的影響、跟其他持股的殖利率與報酬並排
     只寫資料與意思，不寫「買／賣」指令；要不要恢復扣款由使用者決定。

估計方式：股數有填 as_of 時，之後每月扣款日用當天收盤價買整數股（不含手續費）推估現在股數；
          除息時的股數用同樣方法推估，所以金額會寫「約」。
資料：FinMind 日 K、股利公告與除權息結果（台股＋上櫃債券 ETF）、證交所除權息預告；美國公債殖利率、匯率用 Yahoo。
執行紀錄只印段落數，不印代號、股數、金額。

用法：python savings.py                 # 產生月報到 savings_latest.txt（1～7 號跑＝上個月；其他日子＝這個月到今天）
      python savings.py --month 2026-12  # 指定月份
"""
import datetime as dt
import json
import math
import os
import re
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(DIR, "savings_latest.txt")


# ---------- 資料 ----------

def fetch(get, sid, years=4):
    s0 = (dt.date.today() - dt.timedelta(days=int(365.25 * years) + 40)).isoformat()
    rows = [r for r in get("TaiwanStockPrice", sid, s0) if r.get("close")]
    rows.sort(key=lambda r: r["date"])
    divs = get("TaiwanStockDividend", sid, (dt.date.today() - dt.timedelta(days=365 * (years + 1))).isoformat())
    res = get("TaiwanStockDividendResult", sid, s0)
    return rows, events(divs, res)


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def events(divs, res):
    """現金股利事件：{ex: 除息交易日, cash: 每股現金, pay: 發放日或 None}
    同一個除息日公告常有好幾筆（更正、重複），取最大的一筆不相加；已經除息的以「除權息結果」的實際金額為準"""
    ev = {}
    for d in divs or []:
        cash = _f(d.get("CashEarningsDistribution")) + _f(d.get("CashStatutorySurplus"))
        ex = (d.get("CashExDividendTradingDate") or "").strip()
        if cash > 0 and re.match(r"\d{4}-\d{2}-\d{2}$", ex):
            pay = (d.get("CashDividendPaymentDate") or "").strip()
            e = ev.setdefault(ex, {"ex": ex, "cash": 0.0, "pay": None})
            e["cash"] = round(max(e["cash"], cash), 6)
            if re.match(r"\d{4}-\d{2}-\d{2}$", pay):
                e["pay"] = pay
    for d in res or []:
        ex = (d.get("date") or "").strip()
        kind = str(d.get("stock_or_cache_dividend") or "")
        cash = _f(d.get("stock_and_cache_dividend"))
        if ex and kind == "息" and cash > 0:
            ev.setdefault(ex, {"ex": ex, "cash": 0.0, "pay": None})["cash"] = round(cash, 6)
    return sorted(ev.values(), key=lambda e: e["ex"])


def twse_upcoming(codes):
    """證交所除權除息預告（未來的除息日、每股現金）；抓不到就回空（FinMind 的公告通常也有）"""
    import urllib.request
    out = []
    try:
        req = urllib.request.Request("https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=40) as r:
            data = json.loads(r.read().decode("utf-8-sig", "replace"))
    except Exception as e:
        print("除權息預告抓取失敗：", type(e).__name__, file=sys.stderr)
        return out
    for r in data:
        c = str(r.get("Code", "")).strip()
        if c not in codes:
            continue
        ds = re.sub(r"\D", "", str(r.get("Date", "")))
        try:
            d = dt.date(int(ds[:3]) + 1911, int(ds[3:5]), int(ds[5:7])) if len(ds) == 7 else dt.date(int(ds[:4]), int(ds[4:6]), int(ds[6:8]))
        except ValueError:
            continue
        out.append((c, {"ex": d.isoformat(), "cash": _f(r.get("CashDividend")), "pay": None}))
    return out


# ---------- 計算 ----------

def adj_series(rows, ev):
    """含息還原價（股息再投入、分割減資也調整）：[(日期, 價)]"""
    import pretrade
    divs = [{"CashEarningsDistribution": e["cash"], "CashExDividendTradingDate": e["ex"]} for e in ev]
    return [(d, c) for d, _, _, _, c in pretrade.adjust(rows, divs)]


def at_or_after(series, day):
    for d, v in series:
        if d >= day:
            return d, v
    return None


def at_or_before(series, day):
    out = None
    for d, v in series:
        if d > day:
            break
        out = (d, v)
    return out


def ret_since(series, day):
    a = at_or_after(series, day)
    if not a or not series or a[0] > (dt.date.fromisoformat(day) + dt.timedelta(days=20)).isoformat():
        return None  # 資料不夠長
    return (series[-1][1] / a[1] - 1) * 100


def cagr_since(series, day):
    r = ret_since(series, day)
    if r is None:
        return None
    days = (dt.date.fromisoformat(series[-1][0]) - dt.date.fromisoformat(day)).days
    return ((1 + r / 100) ** (365.25 / days) - 1) * 100 if days > 300 else None


def max_dd(series, day):
    vals = [v for d, v in series if d >= day]
    pk, dd = (vals[0] if vals else 0), 0.0
    for v in vals:
        pk = max(pk, v)
        dd = min(dd, v / pk - 1)
    return dd * 100


def ttm_cash(ev, today):
    a = (today - dt.timedelta(days=365)).isoformat()
    return sum(e["cash"] for e in ev if a < e["ex"] <= today.isoformat())


def months_back(today, n):
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def dca_sim(series, day, n_months, amt, today):
    """過去 n 個月每月 day 號（遇假日順延）用含息還原價買進；回傳 (投入, 現值, 報酬%)"""
    units, paid = 0.0, 0
    for y, m in months_back(today, n_months):
        d0 = dt.date(y, m, min(day, 28)).isoformat()
        p = at_or_after(series, d0)
        if not p or p[0][:7] != d0[:7] or p[0] > series[-1][0]:
            continue
        units += amt / p[1]
        paid += amt
    if not paid:
        return None
    val = units * series[-1][1]
    return paid, val, (val / paid - 1) * 100


def fill_status(rows, ev, today):
    """最近一次已除息的事件：除息前一天收盤（填息目標）、何時漲回、差多少"""
    past = [e for e in ev if e["ex"] <= today.isoformat()]
    if not past or not rows:
        return None
    e = past[-1]
    before = [r for r in rows if r["date"] < e["ex"]]
    after = [r for r in rows if r["date"] >= e["ex"]]
    if not before or not after:
        return None
    tgt = before[-1]["close"]
    for i, r in enumerate(after):
        if i and (r["close"] / after[i - 1]["close"] > 1.11 or r["close"] / after[i - 1]["close"] < 0.89):
            return None  # 期間有分割或減資，算不準就不寫
        if r["close"] >= tgt - 1e-9:
            return {"ex": e["ex"], "cash": e["cash"], "target": tgt, "filled": r["date"], "days": i + 1}
    return {"ex": e["ex"], "cash": e["cash"], "target": tgt, "filled": None, "days": len(after), "gap": (after[-1]["close"] / tgt - 1) * 100}


def est_shares(h, rows, upto):
    """推估某一天（含）持有股數與總成本：as_of 的股數＋之後每月扣款日買的整數股；沒填股數回 (None, None)"""
    if h.get("shares") in (None, ""):
        return None, None
    sh = float(h["shares"])
    cost = sh * _f(h.get("cost")) if h.get("cost") not in (None, "") else None
    asof, amt, day = h.get("as_of"), _f(h.get("dca")), int(h.get("dca_day") or 0)
    if not asof or h.get("paused") or amt <= 0 or day <= 0:
        return sh, cost
    raw = [(r["date"], r["close"]) for r in rows]
    a = dt.date.fromisoformat(asof)
    y, m = a.year, a.month
    while True:
        d0 = dt.date(y, m, min(day, 28)).isoformat()
        if d0 > upto:
            break
        p = at_or_after(raw, d0)
        if p and p[0][:7] == d0[:7] and asof < p[0] <= upto:
            n = math.floor(amt / p[1])
            sh += n
            if cost is not None:
                cost += n * p[1]
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return sh, cost


def prev_weekday(day):
    d = dt.date.fromisoformat(day) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def money(x):
    return "{:,.0f}".format(x)


def pct(x, nd=1):
    return "—" if x is None else ("%+." + str(nd) + "f%%") % x


# ---------- 利率參考 ----------

def yahoo_series(t, years):
    import us
    rows, _, _ = us.yahoo(t, years)
    out = [(r["date"], r["close"]) for r in rows if r.get("close")]
    if out and t.startswith("^") and out[-1][1] > 20:  # 舊格式殖利率 ×10
        out = [(d, v / 10) for d, v in out]
    return out


def weekly(series):
    w = {}
    for d, v in series:
        y, k, _ = dt.date.fromisoformat(d).isocalendar()
        w[(y, k)] = v
    return w


def sensitivity(bond_adj, rate):
    """每週變化：利率每 +0.1 個百分點，債券 ETF（含息）同週平均漲跌幾 %（最小平方法斜率）"""
    a, b = weekly(bond_adj), weekly(rate)
    keys = sorted(set(a) & set(b))
    xs, ys = [], []
    for k0, k1 in zip(keys, keys[1:]):
        xs.append(b[k1] - b[k0])
        ys.append((a[k1] / a[k0] - 1) * 100)
    if len(xs) < 30:
        return None, len(xs)
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    vx = sum((x - mx) ** 2 for x in xs)
    if vx <= 0:
        return None, len(xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx * 0.1, len(xs)


def rate_block(h, rows, ev, adj, others, today):
    L = ["**🏦 %s %s：要不要恢復扣款的參考**（只放資料，不是買賣建議）" % (h["id"], h.get("name", ""))]
    try:
        r10 = yahoo_series("^TNX", 3)
        time.sleep(0.5)
        r30 = yahoo_series("^TYX", 3)
    except Exception as e:
        print("美國公債殖利率抓取失敗：", type(e).__name__, file=sys.stderr)
        r10, r30 = [], []
    trend = None
    if len(r10) > 200:
        now = r10[-1][1]
        m3 = r10[-64][1] if len(r10) > 64 else None
        m6 = r10[-127][1] if len(r10) > 127 else None
        ma200 = sum(v for _, v in r10[-200:]) / 200
        d6 = now - m6 if m6 is not None else 0
        if d6 <= -0.25 and now < ma200:
            trend = "down"
        elif d6 >= 0.25 and now > ma200:
            trend = "up"
        else:
            trend = "flat"
        line = "・美國 10 年期公債殖利率 %.2f%%（3 個月前 %.2f%%、半年前 %.2f%%；近 200 天平均 %.2f%%）" % (now, m3 or now, m6 or now, ma200)
        L.append(line)
        if len(r30) > 127:
            L.append("・美國 30 年期 %.2f%%（半年前 %.2f%%）" % (r30[-1][1], r30[-127][1]))
        L.append({"down": "・方向：利率在往下（半年降 %.2f 個百分點、低於 200 天平均）。長天期債券價格通常跟利率反方向走，這種時候對淨值有利。" % -d6,
                  "up": "・方向：利率在往上（半年升 %.2f 個百分點、高於 200 天平均）。長天期債券價格通常跟利率反方向走，這種時候淨值容易跌。" % d6,
                  "flat": "・方向：利率沒有明顯往上或往下（半年變動 %+.2f 個百分點），淨值主要看之後利率怎麼走。" % d6}[trend])
        s, n = sensitivity(adj, r10)
        if s is not None:
            L.append("・過去 %d 週實際算：10 年期利率每升 0.1 個百分點，這檔同週平均 %+.1f%%（降的時候反過來；含匯率影響）。" % (n, s))
    else:
        L.append("・美國公債殖利率這次抓不到，利率方向先不判斷。")
    if adj:
        px = rows[-1]["close"]
        ma60 = sum(r["close"] for r in rows[-60:]) / min(60, len(rows))
        ma240 = sum(r["close"] for r in rows[-240:]) / min(240, len(rows))
        y1 = (today - dt.timedelta(days=365)).isoformat()
        ttm = ttm_cash(ev, today)
        L.append("・這檔現價 %.2f（近 60 天平均 %.2f、近一年平均 %.2f）；近 12 個月配 %.2f 元＝殖利率 %.1f%%；近 1 年含息報酬 %s、最大跌幅 %.1f%%"
                 % (px, ma60, ma240, ttm, ttm / px * 100, pct(ret_since(adj, y1)), max_dd(adj, y1)))
    if others:
        L.append("・跟你其他存股並排（近 12 個月殖利率／近 1 年含息報酬）：" + "；".join(
            "%s %.1f%%／%s" % (o["label"], o["yield"], pct(o["r1"])) for o in others if o.get("yield") is not None))
    L.append("・怎麼看：領息比較穩、跟股票漲跌不同步是它的優點；利率往上時淨值會跌。恢復與否、扣多少由你決定，想調整可以跟我說，我幫你重算。")
    return L, trend


# ---------- 月報 ----------

def report(cfg, get, month=None, today=None):
    today = today or dt.date.today()
    sv = cfg.get("savings") or {}
    H = [h for h in (sv.get("holdings") or []) if h.get("id")]
    if not H:
        return "📬 存股月報：私人設定還沒有存股持股（sop_config.json 的 savings），這個月先略過。"
    if month:
        y, m = map(int, month.split("-"))
    elif today.day <= 7:
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    else:
        y, m = today.year, today.month
    m0 = dt.date(y, m, 1)
    m1 = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
    last = min(m1, today)
    D = {}
    for h in H:
        try:
            rows, ev = fetch(get, h["id"])
        except Exception as e:
            print("資料抓取失敗：", type(e).__name__, file=sys.stderr)
            rows, ev = [], []
        D[h["id"]] = {"rows": rows, "ev": ev}
    for c, e in twse_upcoming({h["id"] for h in H}):
        if e["cash"] > 0 and not any(x["ex"] == e["ex"] for x in D[c]["ev"]):
            D[c]["ev"].append(e)
            D[c]["ev"].sort(key=lambda x: x["ex"])
    for h in H:
        d = D[h["id"]]
        d["adj"] = adj_series(d["rows"], [e for e in d["ev"] if e["ex"] <= today.isoformat()]) if d["rows"] else []

    label = lambda h: "%s %s" % (h["id"], h.get("name", ""))
    L = ["📬 **存股月報｜%d 年 %d 月**%s" % (y, m, "（到 %d/%d）" % (today.month, today.day) if last < m1 else "")]
    miss = [label(h) for h in H if not D[h["id"]]["rows"]]
    if miss:
        L.append("⚠️ 這次抓不到行情：%s（這幾檔的數字先不算，下次再補）" % "、".join(miss))

    # 1. 本月領息
    L.append("")
    L.append("**💰 這個月領息**")
    tot, ytd, unknown, noshare = 0.0, 0.0, [], []
    for h in H:
        d = D[h["id"]]
        for e in d["ev"]:
            when = e["pay"] or e["ex"]
            if not (str(y) == when[:4] and when <= last.isoformat()):
                continue
            sh, _ = est_shares(h, d["rows"], (dt.date.fromisoformat(e["ex"]) - dt.timedelta(days=1)).isoformat())
            if sh is None:
                if when[:7] == m0.isoformat()[:7]:
                    noshare.append("%s 每股 %.3f 元（%s %s）" % (label(h), e["cash"], "入帳" if e["pay"] else "除息", when[5:].replace("-", "/")))
                continue
            amt = sh * e["cash"]
            ytd += amt
            if when[:7] == m0.isoformat()[:7]:
                tot += amt
                L.append("・%s：%s %s 每股 %.3f 元 × 約 %s 股 ≈ **%s 元**%s" % (
                    label(h), "入帳" if e["pay"] else "除息", when[5:].replace("-", "/"), e["cash"], money(sh), money(amt),
                    "" if e["pay"] else "（入帳日還沒公布，先用除息日算）"))
    if tot:
        L.append("・合計約 **%s 元**；今年到目前約 %s 元" % (money(tot), money(ytd)))
    elif not noshare:
        L.append("・這個月沒有入帳的股息")
    for s in noshare:
        L.append("・%s（還沒記股數，金額先不算）" % s)
    for h in H:
        if h.get("shares") in (None, "") and h.get("income_hint"):
            d = D[h["id"]]
            past = [e for e in d["ev"] if e["ex"] <= today.isoformat()]
            if past:
                L.append("・%s 你說每月約領 %s 元，照最近每股 %.3f 元推估大約 %s 股（記下實際股數會更準）" % (
                    label(h), money(_f(h["income_hint"])), past[-1]["cash"], money(_f(h["income_hint"]) / past[-1]["cash"])))

    # 2. 接下來除息
    L.append("")
    L.append("**📅 接下來 60 天除息**")
    up = []
    for h in H:
        d = D[h["id"]]
        for e in d["ev"]:
            if today.isoformat() < e["ex"] <= (today + dt.timedelta(days=60)).isoformat():
                sh, _ = est_shares(h, d["rows"], today.isoformat())
                up.append((e["ex"], h, e, sh))
    for ex, h, e, sh in sorted(up, key=lambda x: x[0]):
        L.append("・%s 除息：%s 每股 %.3f 元%s｜要領這次，最晚 %s 收盤前買進%s" % (
            ex[5:].replace("-", "/"), label(h), e["cash"], "，你約可領 %s 元" % money(sh * e["cash"]) if sh else "",
            prev_weekday(ex).strftime("%m/%d"), "（入帳 %s）" % e["pay"][5:].replace("-", "/") if e["pay"] else ""))
    if not up:
        L.append("・60 天內還沒有公布的除息（多數 ETF 約在除息前 2～4 週公告）")
    else:
        L.append("　（最後買進日是除息日前一個平日，遇到國定假日要再往前一天）")

    # 3. 填息
    L.append("")
    L.append("**🔁 最近一次除息有沒有填息**（股價漲回除息前一天收盤＝填息）")
    for h in H:
        d = D[h["id"]]
        f = fill_status(d["rows"], d["ev"], today)
        if not f:
            L.append("・%s：資料不足" % label(h))
        elif f["filled"]:
            L.append("・%s：%s 除息 %.3f 元 → ✅ %s 填息（%d 個交易日）" % (label(h), f["ex"][5:].replace("-", "/"), f["cash"], f["filled"][5:].replace("-", "/"), f["days"]))
        else:
            L.append("・%s：%s 除息 %.3f 元 → ⏳ 還沒填息（已 %d 個交易日，現價離填息價 %.2f 還差 %.1f%%）" % (
                label(h), f["ex"][5:].replace("-", "/"), f["cash"], f["days"], f["target"], -f["gap"]))

    # 4. 定期定額比較
    dca = [h for h in H if h.get("role") == "dca" and D[h["id"]]["adj"]]
    y1, y3 = (today - dt.timedelta(days=365)).isoformat(), (today - dt.timedelta(days=int(365.25 * 3))).isoformat()
    stats = {}
    for h in H:
        d = D[h["id"]]
        if not d["adj"]:
            continue
        px = d["rows"][-1]["close"]
        ttm = ttm_cash([e for e in d["ev"] if e["ex"] <= today.isoformat()], today)
        stats[h["id"]] = {"label": label(h), "px": px, "yield": ttm / px * 100 if px else None, "r1": ret_since(d["adj"], y1),
                          "c3": cagr_since(d["adj"], y3), "dd": max_dd(d["adj"], y1)}
    if dca:
        L.append("")
        L.append("**📊 定期定額三檔比較**（含息報酬＝股息再投入；不含手續費）")
        for h in dca:
            d, s = D[h["id"]], stats[h["id"]]
            amt = _f(h.get("dca")) or 1000
            day = int(h.get("dca_day") or 6)
            sim = dca_sim(d["adj"], day, 36, amt, today)
            L.append("・**%s**　現價 %.2f｜近 12 個月殖利率 %.1f%%｜近 1 年 %s、近 3 年年化 %s｜近 1 年最大跌幅 %.1f%%" % (
                s["label"], s["px"], s["yield"], pct(s["r1"]), pct(s["c3"]), s["dd"]))
            past12 = [e for e in d["ev"] if (today - dt.timedelta(days=365)).isoformat() < e["ex"] <= today.isoformat()]
            if past12:
                L.append("　近 12 個月配息：" + "、".join("%s %.3f" % (e["ex"][5:].replace("-", "/"), e["cash"]) for e in past12) + " 元" +
                         ("（最近幾次配得比之前多很多，殖利率是照過去 12 個月算的，之後不一定維持）" if len(past12) >= 3 and past12[-1]["cash"] >= 1.8 * past12[0]["cash"] else ""))
            if sim:
                L.append("　近 3 年每月 %d 號扣 %s 元%s：投入 %s → 現值 %s（%s）" % (
                    day, money(amt), "" if h.get("dca") else "（試算）", money(sim[0]), money(sim[1]), pct(sim[2])))
            sh, cost = est_shares(h, d["rows"], today.isoformat())
            if sh:
                val = sh * s["px"]
                L.append("　你的：約 %s 股、市值約 %s 元%s；一年股息約 %s 元" % (
                    money(sh), money(val), "、成本約 %s 元（%s）" % (money(cost), pct((val / cost - 1) * 100)) if cost else "",
                    money(sh * s["px"] * (s["yield"] or 0) / 100)))
            elif not h.get("dca"):
                L.append("　（還沒記你的股數和每月扣款，先用每月 1,000 元試算）")
        ok = [stats[h["id"]] for h in dca if stats[h["id"]]["r1"] is not None]
        if len(ok) >= 2:
            br = max(ok, key=lambda s: s["r1"])
            by = max(ok, key=lambda s: s["yield"] or 0)
            sd = min(ok, key=lambda s: s["dd"])
            L.append("・重點：近 1 年報酬最高是 %s，殖利率最高是 %s，近 1 年跌最深是 %s（%.1f%%）。" % (br["label"], by["label"], sd["label"], sd["dd"]) +
                     ("要多領息就偏重殖利率高的，要長期總報酬就偏重報酬高的；比例想調整可以跟我說，我幫你算。" if br is not by else "同一檔報酬和殖利率都最好。"))

    # 5. 債券 ETF 參考
    for h in H:
        if h.get("role") == "bond" and D[h["id"]]["rows"]:
            others = [stats[x["id"]] for x in H if x["id"] != h["id"] and x["id"] in stats]
            L.append("")
            blk, _ = rate_block(h, D[h["id"]]["rows"], D[h["id"]]["ev"], D[h["id"]]["adj"], others, today)
            L += blk

    L.append("")
    L.append("資料：FinMind 日 K 與股利、證交所除息預告、Yahoo 美國公債殖利率；股數有推估的地方寫「約」。股數或扣款金額有變，跟我說就會更新。")
    return "\n".join(L)


def main():
    import fetch_finmind
    fetch_finmind.load_env()
    fetch_finmind.TOKEN = (os.environ.get("FINMIND_TOKEN") or "").strip()
    cfg = json.load(open(os.path.join(DIR, "sop_config.json"), encoding="utf-8"))
    month = sys.argv[sys.argv.index("--month") + 1] if "--month" in sys.argv else None
    text = report(cfg, fetch_finmind.get, month)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print("存股月報已產生：%d 行" % text.count("\n"))  # 不印內容（公開執行紀錄）


if __name__ == "__main__":
    main()

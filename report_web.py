"""
report_web.py - 晚報做成網頁用的資料（2026-12-22 使用者：晚報也做成網頁，版面像 F 戰情室、保留投資原因與為何選這檔）
輸出 report.json（只有選股與行情，沒有持股資金）：日期、國際風險、大盤（0050）走勢與說明、今晚重點、每檔（可買／等拉回／觀望）的價位、60 日走勢、為何選這檔、營收、籌碼、技術面、風險、建議
每晚 daily_run 產生後由 daily.yml 存進 site-data 分支；網頁（f-board.html 的「今晚報告」分頁）讀它
用法：python report_web.py   （讀 data.json、sop_plan.json、stock_profiles.json，輸出 report.json）
"""
import json
import os
import re

import analysis
import brief
import chart_img
import detail_img

DIR = os.path.dirname(os.path.abspath(__file__))
FIELDS = ["為何可能上漲", "營收", "籌碼", "技術面", "最近走勢", "風險", "主要業務", "優勢"]


def sma(c, n, t):
    out = []
    for i in range(max(0, t - 59), t + 1):
        w = [x for x in c[max(0, i - n + 1):i + 1] if x]
        out.append(round(sum(w) / len(w), 2) if len(w) >= n // 2 else None)
    return out


def ma_win(c, t, w, periods=(5, 20, 60)):
    """網頁 K 線圖的均線（2026-12-23 使用者：K 線圖要加入均線，跟 LINE 圖卡一樣 5 日／月線／季線，大盤加年線）：
    回傳 {"5": [...], "20": [...], ...}，對齊近 w 天的 K 棒；資料不足 n 天的那天是 None（跟 chart_img._ma 一樣）"""
    out = {}
    for n in periods:
        L = []
        for i in range(max(0, t - w + 1), t + 1):
            x = [v for v in c[max(0, i - n + 1):i + 1] if v]
            L.append(round(sum(x) / len(x), 2) if len(x) >= n else None)
        out[str(n)] = L
    return out


def kbars(s, t, n):
    """近 n 日 K 棒 [開, 高, 低, 收, 量(張)]；缺值的天用收盤補成一條線"""
    out = []
    for i in range(max(0, t - n + 1), t + 1):
        c = (s.get("c") or [None] * (t + 1))[i]
        o, h, l = [(s.get(k) or [None] * (t + 1))[i] for k in ("o", "h", "l")]
        v = (s.get("v") or [0] * (t + 1))[i] or 0
        if c is None:
            out.append(None)
            continue
        o = o or c
        out.append([round(o, 2), round(max(h or c, o, c), 2), round(min(l or c, o, c), 2), round(c, 2), round(v)])
    return out


def build(plan, data, profiles, notes=None):
    by = {s["id"]: s for s in data["stocks"]}
    t = len(data["dates"]) - 1
    rows = [r for r in plan.get("rows", []) if r.get("lo") and r.get("stop") and r["id"] in by]
    if not rows:
        return None
    ok, wait, rest = brief.pick(plan, 8, 5)
    hold = [r for r in rows if r.get("state") == "hold"]
    order = [r for r in ok + wait if r["id"] in by] + [r for r in sorted(rest, key=analysis.rank) if r["id"] in by and r not in ok + wait] + [r for r in sorted(hold, key=analysis.rank) if r not in ok + wait + rest]
    seen, items = set(), []
    for r in order:
        if r["id"] in seen or str(r["id"]).startswith("00"):
            continue
        seen.add(r["id"])
        s = by[r["id"]]
        head, F = detail_img.fields(analysis.block(s, analysis.facts(s, t), profiles.get(r["id"]), r))
        adv = analysis.advise(s, t, r)
        m = re.match(r"【([^】]+)】\s*(.*)", head)
        px = re.search(r"收\s*([\d,\.]+)", head)
        pc = re.search(r"([+-]\d+(?:\.\d+)?)%", head)
        c = s.get("c") or []
        clean = detail_img.clean
        f = {k: clean(F[k].replace("🟢 ", "").replace("🟡 ", "").replace("⚪ ", "")) for k in FIELDS if F.get(k)}
        state = r.get("state") or ("ok" if adv.startswith("🟢") else "hold" if adv.startswith("⚪") else "wait")
        items.append({"id": r["id"], "name": (m.group(1).split(" ", 1)[1] if m and " " in m.group(1) else s.get("name", "")), "ind": (s.get("industry") or "").replace("業", ""),
                      "state": state, "close": float(px.group(1).replace(",", "")) if px else c[t], "pct": float(pc.group(1)) if pc else 0.0,
                      "lo": r["lo"], "hi": r["hi"], "stop": r["stop"], "t1": r.get("t1"),
                      "spark": [round(x, 2) if x else None for x in c[max(0, t - 59):t + 1]], "ma20": sma(c, 20, t), "k": kbars(s, t, 60), "ma": ma_win(c, t, 60),
                      "f": f, "advice": clean(adv.replace("🟢 ", "").replace("🟡 ", "").replace("⚪ ", ""))})
    out = {"date": plan.get("date") or data.get("asOf", ""), "risk": plan.get("risk", ""), "items": items, "dates": data["dates"][max(0, t - 59):t + 1],
           "notes": [detail_img.clean(n) for n in (notes or [])]}
    ex = []  # 其他策略段落列出的股票（2026-12-23 早上檢查網頁用：大跌撿好股、急跌日弱勢股、跌深反彈；跌深晨星、斷頭後法人接手、循環股 2026-12-24 停掉）
    for p in plan.get("extra") or []:
        s = by.get(p.get("id"))
        if s:
            ex.append(dict(p, ind=(s.get("industry") or "").replace("業", ""), bars=kbars(s, t, 60), ma=ma_win(s.get("c") or [], t, 60)))  # k 是策略代號，K 棒放 bars
    out["extra"] = ex
    m0 = by.get("0050")
    if m0 and len([v for v in (m0.get("c") or [])[: t + 1] if v]) >= 60:
        mc = m0["c"]
        out["market"] = {"note": chart_img.market_note(m0, t), "k": kbars(m0, t, 120), "ma": ma_win(m0["c"], t, 120, (5, 20, 60, 240)), "dates": data["dates"][max(0, t - 119):t + 1], "c": [round(x, 2) if x else None for x in mc[max(0, t - 119):t + 1]],
                         "ma20": sma(mc, 20, t) if False else [round(sum(y for y in mc[max(0, i - 19):i + 1] if y) / max(1, len([y for y in mc[max(0, i - 19):i + 1] if y])), 2) for i in range(max(0, t - 119), t + 1)],
                         "ma60": [round(sum(y for y in mc[max(0, i - 59):i + 1] if y) / max(1, len([y for y in mc[max(0, i - 59):i + 1] if y])), 2) for i in range(max(0, t - 119), t + 1)]}
    return out


if __name__ == "__main__":
    ld = lambda n, dft=None: json.load(open(os.path.join(DIR, n), encoding="utf-8")) if os.path.exists(os.path.join(DIR, n)) else dft
    r = build(ld("sop_plan.json", {}), ld("data.json"), ld("stock_profiles.json", {}))
    if r:
        json.dump(r, open(os.path.join(DIR, "report.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print("report.json：%d 檔、%d bytes" % (len(r["items"]), os.path.getsize(os.path.join(DIR, "report.json"))))

"""
hy_weekly.py - 存股高息版週報（2026-12-24 使用者要的：和強勢股分開、平常收集資訊、大約一週一版；只發 Discord）
挑股規則與回測：research/hy_bt.py（Data.rule）。跟週日（或連假最後一天）晚報一起出；手機看圖卡，文字是精簡版
用法：python hy_weekly.py hist資料夾 hy資料夾 輸出資料夾
     hy資料夾：hy.json.gz（hy_fetch.py）、news.json（hy_collect.py）、week.json（上一版名單，沒有就當第一版）
     輸出：hy_latest.txt、hy_1.png…、week.json
"""
import datetime as dt
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(DIR, "research"))
import hy_bt  # noqa: E402
import table_img  # noqa: E402

N, PER_IMG, W = 10, 5, 1080
INK, SUB, LINE, BG, CARD = (19, 27, 35), (79, 94, 107), (216, 222, 227), (242, 245, 246), (255, 255, 255)
HEAD, GOOD, WARN = (13, 108, 123), (22, 122, 84), (176, 92, 0)
# 回測摘要（python research/hy_bt.py，2019-01～2026-12；改規則要重跑更新）
BT = {"n": 840, "win": 75, "cash": 7.2, "port": 21.0, "dd": -27, "e0050": 25.1, "e0056": 17.0, "beat": 39}

BIZ = {  # stock_profiles.json 還沒有的公司，補一句主要業務
    "9911": "熱水器、廚具與衛浴設備", "2211": "鋼構與鋼鐵工程", "2845": "商業銀行", "1210": "飼料、肉品與食品",
    "1612": "電線電纜", "4306": "膠帶、包裝材料", "1215": "飼料、雞肉與食品加工",
}


def load(path, dflt):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else dflt


def md(d):
    return "%d/%d" % (int(d[5:7]), int(d[8:10]))


def build(hist, hydir):
    d = hy_bt.Data(hist, os.path.join(hydir, "hy.json.gz"))
    m, sc = d.rule()
    k = len(d.M) - 1
    t = d.M[k]
    news = load(os.path.join(hydir, "news.json"), {})
    prof = load(os.path.join(DIR, "stock_profiles.json"), {})
    cyc = load(os.path.join(DIR, "cycle_bands.json"), {}).get("bands", {})
    top = d.top(m, sc, k, N * 2)
    week_ago = (dt.date.fromisoformat(d.D[t]) - dt.timedelta(days=7)).isoformat()
    items = []
    for j in top[:N]:
        c = d.codes[j]
        px = float(d.CF[t, j])
        ev = [e for e in d.ev.get(j, []) if e[0] <= t and e[1] > 0]
        year = (dt.date.fromisoformat(d.D[t]) - dt.timedelta(days=365)).isoformat()
        ttm = [e for e in ev if d.D[e[0]] > year]
        fill = None
        if ev:
            i, cash, pre, ref = ev[-1]
            hit = np.where(d.CF[i:t + 1, j] >= pre - 1e-9)[0]
            fill = "%s 那次配息已填息（%d 天）" % (md(d.D[i]), hit[0] + 1) if len(hit) else "%s 那次配息還沒填息（差 %.1f%%）" % (md(d.D[i]), (pre / px - 1) * 100)
        nx = news.get("exdiv", {}).get(c)
        nn = [n for n in news.get("news", []) if n["id"] == c and n["date"] >= week_ago]
        p = prof.get(c, {})
        items.append({
            "id": c, "name": d.meta[c][0], "px": px, "chg": float(d.TR[t, j] / d.TR[max(0, t - 5), j] - 1) * 100,
            "yld": float(d.YLD[k, j]) * 100, "stockdiv": any((j, i) in d.mixed or pre - ref > cash + 0.005 for i, cash, pre, ref in ttm),
            "pe": float(d.PE[k, j]), "years": int(d.YEARS[k, j]), "fill5": None if not d.NFILL[k, j] else (int(round(d.FILL[k, j] * d.NFILL[k, j])), int(d.NFILL[k, j])),
            "rev": float(d.REV[k, j]) * 100, "vol": float(d.VOL[k, j]) * 100, "fill": fill,
            "next": "%s 除息 %.2f 元" % (md(nx["ex"]), nx["cash"]) if nx and nx["ex"] > d.D[t] else None,
            "news": [n["title"] for n in nn[-2:]], "biz": p.get("biz") or BIZ.get(c, ""), "risk": p.get("risk", ""),
            "bars": [[float(d.O[i, j]) if np.isfinite(d.O[i, j]) else float(d.C[i, j]), float(d.HI[i, j]), float(d.LO[i, j]), float(d.C[i, j]), float(np.nan_to_num(d.V[i, j]))] if np.isfinite(d.C[i, j]) else None for i in range(t - 59, t + 1)],
            "ma": {n: [float(np.nanmean(d.C[i - n + 1:i + 1, j])) if np.isfinite(d.C[i - n + 1:i + 1, j]).sum() >= n // 2 else None for i in range(t - 59, t + 1)] for n in (20, 60)},
            "cyc": c in cyc or "循環股" in p.get("cyc", "")})
    prev = load(os.path.join(hydir, "week.json"), {})
    before = prev.get("ids", [])
    now = [x["id"] for x in items]
    keep20 = {d.codes[j] for j in top}
    add = [x for x in items if before and x["id"] not in before]
    drop = [c for c in before if c not in now]
    etf = []
    for e in ("0056", "00878"):
        j = d.idx[e]
        px = float(d.CF[t, j])
        year = (dt.date.fromisoformat(d.D[t]) - dt.timedelta(days=365)).isoformat()
        cash = sum(c for i, c, _, _ in d.ev.get(j, []) if i <= t and d.D[i] > year)
        etf.append((e, px, cash / px * 100, float(d.TR[t, j] / d.TR[max(0, t - 5), j] - 1) * 100))
    return {"made": (dt.datetime.utcnow() + dt.timedelta(hours=8)).date().isoformat(), "date": d.D[t], "dates": d.D[t - 59:t + 1], "bt": BT, "items": items, "count": int(m[k].sum()), "add": [x["id"] for x in add],
            "drop": [{"id": c, "name": d.meta.get(c, [c])[0], "out20": c not in keep20} for c in drop], "etf": etf,
            "first": not before}


def text(r):
    L = ["💰 **存股高息版週報**（資料到 %s，和強勢股名單分開）" % md(r["date"])]
    L.append("符合條件 %d 檔，取殖利率高又波動小的前 %d 檔。詳細看圖卡。" % (r["count"], len(r["items"])))
    if not r["first"]:
        names = {x["id"]: x["name"] for x in r["items"]}
        L.append("本週新進：%s" % ("、".join("%s %s" % (i, names[i]) for i in r["add"]) or "沒有"))
        L.append("本週掉出前 %d：%s" % (len(r["items"]), "、".join("%s %s%s" % (x["id"], x["name"], "（也掉出前 20）" if x["out20"] else "") for x in r["drop"]) or "沒有"))
    L.append("")
    for i, x in enumerate(r["items"], 1):
        L.append("%d. %s %s　%.2f 元｜殖利率 %.1f%%%s｜本益比 %.1f%s" % (
            i, x["id"], x["name"], x["px"], x["yld"], "（含配股）" if x["stockdiv"] else "", x["pe"], "｜循環股" if x["cyc"] else ""))
    L.append("")
    L.append("ETF 對照：" + "；".join("%s %.2f 元、近一年配息 %.1f%%、本週 %+.1f%%" % (e, p, y, c) for e, p, y, c in r["etf"]))
    L.append("")
    L.append("**怎麼用**")
    L.append("・買：看中的下週照收盤價附近分批買，不追高。")
    L.append("・賣：3、6、9、12 月底檢查，掉出前 20 名才換；回測沒有用停損，要設停損先跟我討論。")
    L.append("・回測 2019～2026：抱 1 年有賺（含息）%d%%、實拿殖利率約 %.1f%%。10 檔組合年化 %+.1f%%、最大跌幅 %d%%；0056 %+.1f%%，0050 %+.1f%%（還是贏它）。沒算股利稅和二代健保，過去不代表未來。"
             % (BT["win"], BT["cash"], BT["port"], BT["dd"], BT["e0056"], BT["e0050"]))
    return "\n".join(L)


def wrap(dr, s, font, width):
    out, cur = [], ""
    for ch in s:
        if dr.textlength(cur + ch, font=font) > width:
            out.append(cur)
            cur = ""
        cur += ch
    return out + [cur] if cur else out


def card_lines(x):
    """一張卡的內容行：(文字, 顏色, 字級, 粗體)"""
    L = [("殖利率 %.1f%%%s　本益比 %.1f　連續配息 %d 年" % (x["yld"], "（含配股）" if x["stockdiv"] else "", x["pe"], x["years"]), INK, 34, True)]
    s = "近 12 個月營收 %+.0f%%　一年波動 %.0f%%" % (x["rev"], x["vol"])
    if x["fill5"]:
        s += "　近年填息 %d/%d 次" % x["fill5"]
    L.append((s, SUB, 28, False))
    if x["fill"]:
        L.append((x["fill"], SUB, 28, False))
    if x["biz"]:
        L.append(("業務：" + x["biz"], SUB, 28, False))
    if x["next"]:
        L.append(("📌 下次除息：" + x["next"], GOOD, 30, True))
    L.append(("怎麼買：下週照 %.2f 元附近分批買，不追高" % x["px"], HEAD, 30, True))
    for n in x["news"]:
        L.append(("公告：" + n, INK, 28, False))
    if x["cyc"]:
        L.append(("注意：循環股，股利會跟景氣大起大落", WARN, 28, False))
    if x["risk"]:
        L.append(("風險：" + x["risk"], SUB, 28, False))
    return L


CH = 300  # K 線圖高度
UP, DOWN, MA_COL = (192, 57, 43), (22, 122, 84), {20: (224, 138, 0), 60: (44, 98, 190)}


def chart(dr, x, y, w, item, f):
    """近 60 天日 K（紅漲綠跌）＋月線、季線"""
    bars = item["bars"]
    vals = [v for b in bars if b for v in (b[1], b[2])] + [v for L in item["ma"].values() for v in L if v]
    hi, lo = max(vals), min(vals)
    top, bot = y + 44, y + CH - 12
    py = lambda v: bot - (v - lo) / ((hi - lo) or 1) * (bot - top)
    dr.text((x, y + 6), "近 60 天日 K", font=f, fill=SUB)
    dr.text((x + 230, y + 6), "月線", font=f, fill=MA_COL[20])
    dr.text((x + 320, y + 6), "季線", font=f, fill=MA_COL[60])
    dr.text((x + w, y + 6), "高 %.2f　低 %.2f" % (max(b[1] for b in bars if b), min(b[2] for b in bars if b)), font=f, fill=SUB, anchor="ra")
    step = w / len(bars)
    for i, b in enumerate(bars):
        if not b:
            continue
        o, h, l, c = b[:4]
        col = UP if c >= o else DOWN
        cx = x + step * (i + 0.5)
        dr.line([cx, py(h), cx, py(l)], fill=col, width=2)
        dr.rectangle([cx - step * 0.34, py(max(o, c)), cx + step * 0.34, max(py(min(o, c)), py(max(o, c)) + 2)], fill=col)
    for n, L in item["ma"].items():
        pts = [(x + step * (i + 0.5), py(v)) for i, v in enumerate(L) if v]
        if len(pts) > 1:
            dr.line(pts, fill=MA_COL[int(n)], width=3)


def images(r, out):
    paths = []
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for p in range(0, len(r["items"]), PER_IMG):
        cards = []
        for x in r["items"][p:p + PER_IMG]:
            rows = []
            for s, col, size, bold in card_lines(x):
                f = table_img.font(size, bold)
                s = s.replace("📌 ", "")  # 圖卡字型沒有表情符號
                rows += [(w, col, f, size) for w in wrap(probe, s, f, W - 110)]
            cards.append((x, rows, 110 + sum(sz + 14 for *_, sz in rows) + CH + 16))
        h = 190 + sum(c[2] + 20 for c in cards) + 70
        im = Image.new("RGB", (W, h), BG)
        dr = ImageDraw.Draw(im)
        dr.rectangle([0, 0, W, 160], fill=HEAD)
        dr.text((40, 30), "存股高息版週報", font=table_img.font(56, True), fill=(255, 255, 255))
        dr.text((40, 108), "資料到 %s　第 %d～%d 名" % (md(r["date"]), p + 1, p + len(cards)), font=table_img.font(30), fill=(221, 240, 243))
        y = 180
        for i, (x, rows, ch) in enumerate(cards, p + 1):
            dr.rounded_rectangle([24, y, W - 24, y + ch], radius=18, fill=CARD, outline=LINE, width=2)
            dr.text((48, y + 52), "%d" % i, font=table_img.font(40, True), fill=HEAD, anchor="lm")
            table_img.tag(dr, 110, y + 24, "%s %s" % (x["id"], x["name"]), 40, 58, maxw=500)
            col = (192, 57, 43) if x["chg"] > 0 else GOOD if x["chg"] < 0 else SUB
            dr.text((W - 52, y + 40), "%.2f 元" % x["px"], font=table_img.font(42, True), fill=INK, anchor="rm")
            dr.text((W - 52, y + 82), "本週 %+.1f%%%s" % (x["chg"], "　新進" if x["id"] in r["add"] else ""), font=table_img.font(28), fill=col, anchor="rm")
            yy = y + 112
            for s, c, f, size in rows:
                dr.text((48, yy), s, font=f, fill=c)
                yy += size + 14
            chart(dr, 48, yy, W - 96, x, table_img.font(26))
            y += ch + 20
        dr.text((40, y + 6), "每季檢查一次，掉出前 20 名才換；回測不代表未來", font=table_img.font(28), fill=SUB)
        path = os.path.join(out, "hy_%d.png" % (p // PER_IMG + 1))
        im.save(path, optimize=True)
        paths.append(path)
    return paths


def main():
    hist, hydir, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    r = build(hist, hydir)
    if len(r["items"]) < 1:
        raise SystemExit("沒有任何股票符合條件，不發")
    with open(os.path.join(out, "hy_latest.txt"), "w", encoding="utf-8") as f:
        f.write(text(r) + "\n")
    images(r, out)
    with open(os.path.join(out, "hy.json"), "w", encoding="utf-8") as f:  # 網頁版（F 戰情室「存股週報」分頁）
        json.dump(r, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    json.dump({"date": r["date"], "ids": [x["id"] for x in r["items"]]}, open(os.path.join(out, "week.json"), "w", encoding="utf-8"))
    print("週報已產生：%d 檔、資料到 %s" % (len(r["items"]), r["date"]))


if __name__ == "__main__":
    main()

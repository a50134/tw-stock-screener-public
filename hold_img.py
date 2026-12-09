"""
hold_img.py - 持股走勢圖（只給自己：發 Discord，不進 LINE、不存進公開資料）
每檔持股一張小圖：近 90 個交易日收盤線、月線，標出買進均價、停損、第一目標、第二目標。
資料來自 exits.build 產生的 sell_plan（holds 清單）與 data.json；輸出 持股_日期.png（已加進 .gitignore）
"""
import os

from PIL import Image, ImageDraw

import chart_img
from table_img import font

DIR = os.path.dirname(os.path.abspath(__file__))
W, PAD, CH = 1080, 28, 230
HEAD = (13, 108, 123)
COST = (40, 100, 200)
STOP = (200, 60, 50)
T1 = (22, 128, 74)
T2 = (110, 170, 130)
SUB = (79, 94, 107)
INK = (19, 27, 35)


def one(d, y, h, s, t, days=90):
    """畫一檔：標題列＋走勢圖；回傳用掉的高度"""
    gain = (h["close"] / h["cost"] - 1) * 100 if h.get("cost") else 0
    d.rectangle([PAD, y, W - PAD, y + 56], fill=HEAD)
    d.text((PAD + 14, y + 10), "%s %s　持有 %d 股　均價 %s　收 %s（%+.1f%%）" % (h["id"], h["name"], h["qty"], h["cost"], h["close"], gain), font=font(27, True), fill="white")
    y0 = y + 62
    c = [v for v in (s.get("c") or [])[: t + 1]]
    n = min(days, len(c))
    base = len(c) - n
    cl = c[base:]
    ma = []
    for i in range(n):
        w = [v for v in c[max(0, base + i - 19): base + i + 1] if v]
        ma.append(sum(w) / len(w) if len(w) >= 20 else None)
    lv = [("買進均價 %s" % h["cost"], h.get("cost"), COST), ("停損 %s" % h["stop"], h.get("stop"), STOP),
          ("目標一（先賣一半）%s" % h["t1"], h.get("t1"), T1), ("目標二 %s" % h["t2"], h.get("t2"), T2)]
    vals = [v for v in cl if v] + [v for _, v, _ in lv if v]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    L, R, T, B = PAD + 70, W - PAD - 14, y0 + 8, y0 + CH - 28

    def py(v):
        return B - (v - lo) / (hi - lo) * (B - T)

    def px(i):
        return L + i * (R - L) / max(1, n - 1)

    d.rectangle([PAD, y0, W - PAD, y0 + CH], fill=chart_img.BG)
    f = font(18)
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        d.line([L, py(v), R, py(v)], fill=chart_img.GRID, width=1)
        d.text((PAD + 8, py(v) - 10), ("%.1f" % v) if v < 100 else ("%.0f" % v), font=f, fill=SUB)
    last = -99
    for name, v, col in sorted([x for x in lv if x[1]], key=lambda x: py(x[1])):  # 價位很接近時，說明文字往下錯開，不要疊在一起
        d.line([L, py(v), R, py(v)], fill=col, width=2)
        ty = max(py(v) - 22, last + 21)
        d.text((R - d.textlength(name, font=f) - 6, ty), name, font=f, fill=col)
        last = ty
    pts = [(px(i), py(v)) for i, v in enumerate(ma) if v]
    if len(pts) > 1:
        d.line(pts, fill=chart_img.MA, width=2)
    pts = [(px(i), py(v)) for i, v in enumerate(cl) if v]
    d.line(pts, fill=INK, width=3)
    lx, ly = pts[-1]
    d.ellipse([lx - 5, ly - 5, lx + 5, ly + 5], fill=INK)
    d.text((L, B + 4), "黑＝收盤　橘＝月線（近 %d 個交易日）" % n, font=font(17), fill=SUB)
    return 62 + CH + 22


def build(sell_plan, data, date=None):
    """sell_plan：exits.build 的第二個回傳值；沒有持股或資料不足回傳空清單"""
    holds = (sell_plan or {}).get("holds") or []
    by = {s["id"]: s for s in data["stocks"]}
    t = len(data["dates"]) - 1
    rows = [h for h in holds if h["id"] in by and len([v for v in (by[h["id"]].get("c") or []) if v]) >= 30]
    if not rows:
        return []
    H = 100 + len(rows) * (62 + CH + 22) + 50
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    date = date or data.get("asOf", "")
    d.text((PAD, 22), "我的持股走勢（%s 收盤）" % date, font=font(34, True), fill=HEAD)
    d.text((PAD, 66), "只給你自己看；賣出價位依固定規則計算，不是投資建議", font=font(21), fill=SUB)
    y = 100
    for h in rows:
        y += one(d, y, h, by[h["id"]], t)
    out = os.path.join(DIR, "持股_%s.png" % date)
    im.save(out, "PNG", optimize=True)
    return [out]

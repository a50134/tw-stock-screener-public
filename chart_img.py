"""
chart_img.py - 圖卡裡的小走勢圖（近 60 個交易日收盤線＋月線，標出買進區間、停損、目標價）
用 PIL 直接畫，不用額外套件；detail_img.py 的推薦卡呼叫。
"""
from table_img import font

BG = (247, 250, 251)
LINE = (19, 27, 35)
MA = (176, 120, 20)
BUY = (214, 238, 226)
STOP = (200, 60, 50)
TGT = (22, 128, 74)
GRID = (216, 222, 227)
SUB = (79, 94, 107)

DAYS = 60
CHART_H = 250   # 2026-12-21 手機版放大（原本 200）
MINI_H = 190


def series(s, t, days=DAYS):
    """取到第 t 天為止的收盤價（含前面算月線需要的 19 天）；回傳 (收盤, 月線)，月線不足的位置是 None"""
    c = [x for x in (s.get("c") or [])[: t + 1]]
    n = min(days, len(c))
    if n < 10:
        return None, None
    ma = []
    for i in range(len(c) - n, len(c)):
        w = [x for x in c[max(0, i - 19): i + 1] if x]
        ma.append(sum(w) / len(w) if len(w) >= 20 else None)
    return c[-n:], ma


def draw(d, x, y, w, h, s, t, r):
    """在 (x, y) 畫 w×h 的小走勢圖；r 是 sop_plan 的一列（lo、hi、stop、t1）；沒資料就什麼都不畫並回傳 False"""
    c, ma = series(s, t)
    if not c:
        return False
    lv = [("買進下緣", r.get("lo")), ("買進上緣", r.get("hi")), ("停損", r.get("stop")), ("目標", r.get("t1"))]
    vals = [v for v in c if v] + [v for _, v in lv if v]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    L, R, T, B = x + 88, x + w - 14, y + 12, y + h - 34  # 左邊留價格刻度、下面留日期說明

    def py(v):
        return B - (v - lo) / (hi - lo) * (B - T)

    def px(i):
        return L + i * (R - L) / max(1, len(c) - 1)

    d.rectangle([x, y, x + w, y + h], fill=BG)
    f = font(25)
    for k in range(4):  # 價格刻度＋淡格線
        v = lo + (hi - lo) * k / 3
        d.line([L, py(v), R, py(v)], fill=GRID, width=1)
        d.text((x + 8, py(v) - 14), ("%.1f" % v) if v < 100 else ("%.0f" % v), font=f, fill=SUB)
    if r.get("lo") and r.get("hi"):  # 買進區間：淡綠色帶
        d.rectangle([L, py(r["hi"]), R, py(r["lo"])], fill=BUY)
    for key, col in (("stop", STOP), ("t1", TGT)):
        if r.get(key):
            d.line([L, py(r[key]), R, py(r[key])], fill=col, width=2)
    pts = [(px(i), py(v)) for i, v in enumerate(ma) if v]
    if len(pts) > 1:
        d.line(pts, fill=MA, width=2)
    pts = [(px(i), py(v)) for i, v in enumerate(c) if v]
    d.line(pts, fill=LINE, width=3)
    lx, ly = pts[-1]
    d.ellipse([lx - 5, ly - 5, lx + 5, ly + 5], fill=LINE)
    for key, name, col in (("stop", "停損", STOP), ("t1", "目標", TGT)):  # 標籤最後畫，不被收盤線蓋住
        if not r.get(key):
            continue
        yy = py(r[key])
        lab = "%s %s" % (name, r[key])
        ty = yy + 4 if yy - 34 < T else yy - 34  # 放線的上方，太靠上就放下方（以前停損字會壓到下面的說明）
        if ty + 30 > B:
            ty = yy - 34
        tw = d.textlength(lab, font=f)
        d.rectangle([L + 4, ty + 2, L + 14 + tw, ty + 32], fill=BG)
        d.text((L + 9, ty), lab, font=f, fill=col)
    d.text((L, B + 5), "黑＝收盤　橘＝月線　淡綠帶＝買進區間（近 60 個交易日）", font=font(24), fill=SUB)
    return True


MKT_H = 300


def _ma(c, i, n):
    w = [x for x in c[max(0, i - n + 1): i + 1] if x]
    return sum(w) / len(w) if len(w) >= n else None


def draw_market(d, x, y, w, h, s, t, days=120):
    """大盤（0050）近 120 個交易日：黑＝收盤、橘＝月線（20 日）、藍＝季線（60 日）；沒資料就不畫並回傳 False"""
    c = [v for v in (s.get("c") or [])[: t + 1]]
    n = min(days, len(c))
    if n < 30:
        return False
    base = len(c) - n
    cl = c[base:]
    m20 = [_ma(c, base + i, 20) for i in range(n)]
    m60 = [_ma(c, base + i, 60) for i in range(n)]
    vals = [v for v in cl + m20 + m60 if v]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    L, R, T, B = x + 88, x + w - 14, y + 12, y + h - 36

    def py(v):
        return B - (v - lo) / (hi - lo) * (B - T)

    def px(i):
        return L + i * (R - L) / max(1, n - 1)

    d.rectangle([x, y, x + w, y + h], fill=BG)
    f = font(25)
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        d.line([L, py(v), R, py(v)], fill=GRID, width=1)
        d.text((x + 8, py(v) - 14), "%.1f" % v, font=f, fill=SUB)
    for series_, col, wd in ((m60, (40, 100, 200), 2), (m20, MA, 2), (cl, LINE, 3)):
        pts = [(px(i), py(v)) for i, v in enumerate(series_) if v]
        if len(pts) > 1:
            d.line(pts, fill=col, width=wd)
    lx, ly = [(px(i), py(v)) for i, v in enumerate(cl) if v][-1]
    d.ellipse([lx - 5, ly - 5, lx + 5, ly + 5], fill=LINE)
    d.text((L, B + 6), "黑＝收盤　橘＝月線　藍＝季線（近 %d 個交易日）" % n, font=font(24), fill=SUB)
    return True


def market_note(s, t):
    """一句白話：0050 在月線、季線的上或下"""
    c = [v for v in (s.get("c") or [])[: t + 1]]
    if len(c) < 60:
        return ""
    m20, m60 = _ma(c, len(c) - 1, 20), _ma(c, len(c) - 1, 60)
    p = c[-1]
    a = "站上" if p >= m20 else "跌破"
    b = "站上" if p >= m60 else "跌破"
    return "0050 收 %.1f：%s月線 %.1f、%s季線 %.1f" % (p, a, m20, b, m60)

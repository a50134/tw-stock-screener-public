"""
chart_img.py - 圖卡裡的小走勢圖（近 60 個交易日日 K 棒＋5 日線、月線、季線，標出買進區間、停損、目標價；大盤另畫年線）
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
CHART_H = 280   # 2026-12-21 手機版放大（原本 200）；12-22 加均線說明列再加高
MINI_H = 220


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


# 均線顏色（2026-12-22 使用者：「均線要顯示」）：個股畫 5 日、月線（20 日）、季線（60 日），大盤畫月線、季線、年線（240 日）
MA5, MA60, MA240 = (150, 70, 170), (40, 100, 200), (120, 120, 120)
UP, DOWN = (214, 48, 49), (22, 140, 74)   # K 棒紅漲綠跌（台股習慣，跟網頁一樣）
MKT_H = 320


def _ma(c, i, n):
    w = [x for x in c[max(0, i - n + 1): i + 1] if x]
    return sum(w) / len(w) if len(w) >= n else None


def _legend(d, x, y, items, maxw):
    """圖下面的說明：色塊＋名稱＋最新數值（例如「月線 28.4」），一行放不下就換第二行；回傳用掉的高度"""
    f = font(24)
    cx, cy = x, y
    for col, txt, wd in items:
        need = 30 + d.textlength(txt, font=f) + 22
        if cx > x and cx + need > x + maxw:
            cx, cy = x, cy + 32
        if col == "K":  # K 棒圖例：一紅一綠兩根小棒
            for k, c_ in ((4, UP), (15, DOWN)):
                d.line([cx + k + 3, cy + 5, cx + k + 3, cy + 27], fill=c_, width=1)
                d.rectangle([cx + k, cy + 9, cx + k + 6, cy + 22], fill=c_)
        else:
            d.line([cx, cy + 15, cx + 24, cy + 15], fill=col, width=max(3, wd + 1))
        d.text((cx + 30, cy), txt, font=f, fill=SUB)
        cx += need
    return cy - y + 32


def _fmt(v):
    if not v:
        return "—"
    return ("%.2f" % v).rstrip("0").rstrip(".") if v < 1000 else "%.0f" % v


def legend_rows(d, items, maxw):
    """說明要幾行（給排版預留高度）"""
    f, cx, rows = font(24), 0, 1
    for _, txt, _ in items:
        need = 30 + d.textlength(txt, font=f) + 22
        if cx and cx + need > maxw:
            cx, rows = 0, rows + 1
        cx += need
    return rows


def candles(d, s, t, base, n, px, py, cw):
    """畫日 K 棒（紅漲綠跌，平盤看前一天收盤）；開高低沒資料的那天只畫一個收盤點。回傳有畫的根數"""
    o_, h_, l_, c_ = ((s.get(k) or [])[: t + 1] for k in ("o", "h", "l", "c"))
    got = 0
    for i in range(n):
        j = base + i
        c = c_[j] if j < len(c_) else None
        if not c:
            continue
        o = o_[j] if j < len(o_) else None
        hi = h_[j] if j < len(h_) else None
        lo = l_[j] if j < len(l_) else None
        prev = next((c_[k] for k in range(j - 1, -1, -1) if c_[k]), c)
        x = px(i)
        if not (o and hi and lo):
            d.ellipse([x - 2, py(c) - 2, x + 2, py(c) + 2], fill=UP if c >= prev else DOWN)
            continue
        col = UP if c > o or (c == o and c >= prev) else DOWN
        d.line([x, py(hi), x, py(lo)], fill=col, width=1)
        top, bot = py(max(o, c)), py(min(o, c))
        if bot - top < 2:
            top, bot = top - 1, top + 1
        d.rectangle([x - cw / 2, top, x + cw / 2, bot], fill=col)
        got += 1
    return got


def _hl(s, t, base, n):
    """這段期間的最高、最低（含影線），畫圖範圍用"""
    out = []
    for k in ("h", "l", "c"):
        out += [v for v in (s.get(k) or [])[: t + 1][base: base + n] if v]
    return out


def draw(d, x, y, w, h, s, t, r):
    """在 (x, y) 畫 w×h 的小走勢圖；r 是 sop_plan 的一列（lo、hi、stop、t1）；沒資料就什麼都不畫並回傳 False
    近 60 個交易日收盤（黑）＋5 日線（紫）、月線（橘）、季線（藍），下面說明寫各條均線今天的數值"""
    c_all = [x_ for x_ in (s.get("c") or [])[: t + 1]]
    n = min(DAYS, len(c_all))
    if n < 10:
        return False
    base = len(c_all) - n
    mas = [(k, col, wd, [_ma(c_all, base + i, k) for i in range(n)]) for k, col, wd in ((60, MA60, 2), (20, MA, 2), (5, MA5, 2))]
    lv = [r.get("lo"), r.get("hi"), r.get("stop"), r.get("t1")]
    vals = _hl(s, t, base, n) + [v for v in lv if v] + [v for _, _, _, m in mas for v in m if v]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    names = {5: "5日", 20: "月線", 60: "季線"}  # 說明要一行放得下（綠帶＝買進區間，數字在上面的格子）
    items = [("K", "日K", 0)] + [(col, "%s %s" % (names[k], _fmt(m[-1])), wd) for k, col, wd, m in sorted(mas) if m[-1]]
    tmp_rows = legend_rows(d, items, w - 100)
    L, R, T, B = x + 88, x + w - 14, y + 12, y + h - 8 - 32 * tmp_rows  # 左邊留價格刻度、下面留均線說明

    def py(v):
        return B - (v - lo) / (hi - lo) * (B - T)

    def px(i):  # 兩邊各留半根 K 棒的寬度
        return L + (i + 0.5) * (R - L) / n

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
    candles(d, s, t, base, n, px, py, max(3, (R - L) / n * 0.62))  # 2026-12-22 使用者：「也要有 K 線棒」
    for _, col, wd, m in mas:  # 均線畫在 K 棒上面
        pts = [(px(i), py(v)) for i, v in enumerate(m) if v]
        if len(pts) > 1:
            d.line(pts, fill=col, width=wd)
    for key, name, col in (("stop", "停損", STOP), ("t1", "目標", TGT)):  # 標籤最後畫，不被收盤線蓋住
        if not r.get(key):
            continue
        yy = py(r[key])
        lab = "%s %s" % (name, _fmt(r[key]))
        ty = yy + 4 if yy - 34 < T else yy - 34  # 放線的上方，太靠上就放下方
        if ty + 30 > B:
            ty = yy - 34
        d.text((L + 9, ty), lab, font=f, fill=col, stroke_width=4, stroke_fill=BG)  # 字加底色描邊，不整塊蓋住線
    _legend(d, L, B + 6, items, R - L)
    return True


def draw_market(d, x, y, w, h, s, t, days=120):
    """大盤（0050）近 120 個交易日：黑＝收盤、橘＝月線（20 日）、藍＝季線（60 日）、灰＝年線（240 日，資料夠才畫）；沒資料就不畫並回傳 False"""
    c = [v for v in (s.get("c") or [])[: t + 1]]
    n = min(days, len(c))
    if n < 30:
        return False
    base = len(c) - n
    cl = c[base:]
    m20 = [_ma(c, base + i, 20) for i in range(n)]
    m60 = [_ma(c, base + i, 60) for i in range(n)]
    m240 = [_ma(c, base + i, 240) for i in range(n)]
    vals = _hl(s, t, base, n) + [v for v in m20 + m60 + m240 if v]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    items = [("K", "日K 收 %s" % _fmt(cl[-1]), 0)] + [(col, "%s %s" % (nm, _fmt(m[-1])), 2)
                                                    for nm, col, m in (("月線", MA, m20), ("季線", MA60, m60), ("年線", MA240, m240)) if m[-1]]
    rows = legend_rows(d, items, w - 100)
    L, R, T, B = x + 88, x + w - 14, y + 12, y + h - 8 - 32 * rows

    def py(v):
        return B - (v - lo) / (hi - lo) * (B - T)

    def px(i):
        return L + (i + 0.5) * (R - L) / n

    d.rectangle([x, y, x + w, y + h], fill=BG)
    f = font(25)
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        d.line([L, py(v), R, py(v)], fill=GRID, width=1)
        d.text((x + 8, py(v) - 14), "%.1f" % v, font=f, fill=SUB)
    candles(d, s, t, base, n, px, py, max(2, (R - L) / n * 0.6))
    for series_, col, wd in ((m240, MA240, 2), (m60, MA60, 2), (m20, MA, 2)):
        pts = [(px(i), py(v)) for i, v in enumerate(series_) if v]
        if len(pts) > 1:
            d.line(pts, fill=col, width=wd)
    _legend(d, L, B + 6, items, R - L)
    return True


def market_note(s, t):
    """一句白話：0050 在月線、季線的上或下"""
    c = [v for v in (s.get("c") or [])[: t + 1]]
    if len(c) < 60:
        return ""
    m20, m60, m240 = _ma(c, len(c) - 1, 20), _ma(c, len(c) - 1, 60), _ma(c, len(c) - 1, 240)
    p = c[-1]
    on = lambda m: "站上" if p >= m else "跌破"
    txt = "0050 收 %.1f：%s月線 %.1f、%s季線 %.1f" % (p, on(m20), m20, on(m60), m60)
    return txt + ("、%s年線 %.1f" % (on(m240), m240) if m240 else "")

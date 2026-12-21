"""
detail_img.py - 推薦股票的「為什麼可以買」詳細圖卡（手機直接看，不用開 Word）
每檔一張卡：標題列（代號 名稱 收盤＋建議）＋入選策略、業務、上下游、優勢、為何可能上漲、走勢、基本面、法人、循環股、目標、風險
內容沿用 analysis.block（和 Word 完整版同一份文字）；最多四張、每張 1MB 內（LINE 預覽圖上限）：可買總表、今晚重點、推薦股完整原因、其餘股票精簡原因，依序裝滿（LINE 一次最多 5 則：4 張圖＋按鈕，不發文字）
2026-12-21 改成手機好讀（使用者：做成手機也方便看）：圖寬一樣 1080，但字放大約 1.4 倍（手機上約等於一般訊息的字），
總表只列可買／等拉回（觀望的名字在今晚重點），今晚重點一則一段、標題粗體、段落之間留空，循環股只留買賣價位（產業原因看 Word）。

用法：python detail_img.py   （讀 data.json、sop_plan.json、stock_profiles.json，輸出 推薦_日期_N.png）
"""
import json
import os
import re

from PIL import Image, ImageDraw

import analysis
import brief
import chart_img
from table_img import font, tag

DIR = os.path.dirname(os.path.abspath(__file__))
W, PAD, LBL = 1080, 28, 196  # 圖寬、左右留白、標籤欄寬
# 手機好讀的字級（2026-12-21）：1080 寬的圖在手機上縮成約 400 點寬，原本 23～25 像素的字只剩約 9 點，太小要放大看
FS, FS_H, LH = 33, 41, 47   # 內文字、卡片標題字、行高
C = {"head": (13, 108, 123), "ok": (22, 128, 74), "wait": (176, 120, 20), "hold": (110, 120, 130),
     "ink": (19, 27, 35), "sub": (79, 94, 107), "line": (216, 222, 227), "card": (247, 250, 251), "why": (232, 245, 240)}
SHOW = {"為何可能上漲": "為何會漲", "是循環股嗎": "循環股？", "推估目標": "目標價"}  # 標籤太長的縮短
MINI = ["建議", "為何可能上漲", "主要業務"]  # 精簡卡（其餘股票；價格區間與目標已在總表）
# 2026-12-21 手機版拿掉「入選策略」（現在都是 F，健檢分數併進基本面）和「推估目標」（停損、先賣一半已在建議與總表，一年高點在最近走勢），8 檔可買才放得進 3 張
ORDER = ["建議", "為何可能上漲", "循環位置", "主要業務", "上游", "下游", "優勢", "營收", "籌碼", "技術面", "最近走勢", "基本面", "是循環股嗎", "風險"]


NOSTART = set("，。、；：）」』！？%】,.;:)")


def wrap(d, text, f, width):
    """中文逐字換行；數字（含小數點、%、正負號）不拆開"""
    toks = re.findall(r"[0-9A-Za-z.,%+\-～~]+|.", text)
    lines, cur = [], ""
    for tk in toks:
        if cur and tk in NOSTART:
            cur += tk  # 標點不放行首（手機版字大，行首「，」「）」很明顯），寧可稍微超出一點
            continue
        if cur and d.textlength(cur + tk, font=f) > width:
            lines.append(cur)
            cur = tk.lstrip()
        else:
            cur += tk
    if cur:
        lines.append(cur)
    return lines or [""]


def fields(text):
    """analysis.block 的文字拆成 (標題, {標籤: 內容})"""
    L = text.split("\n")
    out = {}
    for x in L[1:]:
        x = x.lstrip("・")
        if x.startswith("入選策略："):
            a = x[5:].split("｜")
            out["入選策略"] = a[0] + ("（" + a[1] + "）" if len(a) > 1 else "")
        elif x.startswith("上游："):
            up, _, down = x[3:].partition("；下游：")
            out["上游"], out["下游"] = up, down
        elif "：" in x:
            k, _, v = x.partition("：")
            out[k] = v
    return L[0], out


def card(d, y, head, F, act, measure=False, order=None, chart=None):
    """畫一張卡；measure=True 只算高度"""
    f, fb, fh = font(FS), font(FS, True), font(FS_H, True)
    tw = W - 2 * PAD - LBL - 60  # 右邊留空間給「不放行首的標點」
    h0 = y
    col = C["ok"] if act.startswith("🟢") else C["hold"] if act.startswith("⚪") else C["wait"]
    if not measure:
        d.rectangle([PAD, y, W - PAD, y + 76], fill=C["head"])
        m = re.match(r"【([^】]+)】\s*(.*)", head)
        if m:  # 代號＋名稱用明體米黃標籤，後面（收盤、漲跌）照舊白字
            tw0 = tag(d, PAD + 12, y + 10, m.group(1), 37, 56)
            d.text((PAD + 12 + tw0 + 16, y + 38), m.group(2), font=fh, fill="white", anchor="lm")
        else:
            d.text((PAD + 18, y + 38), head.replace("【", "").replace("】", "  "), font=fh, fill="white", anchor="lm")
    y += 90
    if chart:  # chart = (股票資料, 第幾天, sop_plan 的一列)：標題下面放小走勢圖
        ch_h = chart_img.CHART_H if order is None else chart_img.MINI_H  # 推薦卡畫大一點、精簡卡畫小一點
        if not measure:
            chart_img.draw(d, PAD, y - 4, W - 2 * PAD, ch_h, *chart)
        y += ch_h + 10
    for k in order or ORDER:
        v = F.get(k)
        if not v:
            continue
        v = clean(v.replace("🟢 ", "").replace("🟡 ", "").replace("⚪ ", ""))  # 圖上字型沒有 emoji（原本 ➕ 會變成方框）
        rows = wrap(d, v, fb if k in ("建議", "為何可能上漲") else f, tw)
        hh = len(rows) * LH + 16
        if not measure:
            if k in ("建議", "為何可能上漲"):
                d.rectangle([PAD, y - 4, W - PAD, y + hh - 6], fill=C["why"] if k == "為何可能上漲" else (255, 255, 255))
            d.text((PAD + 14, y), SHOW.get(k, k), font=fb, fill=col if k == "建議" else C["sub"])
            for i, r in enumerate(rows):
                d.text((PAD + LBL, y + i * LH), r, font=fb if k in ("建議", "為何可能上漲") else f,
                       fill=col if k == "建議" else C["ink"])
            d.line([PAD, y + hh - 6, W - PAD, y + hh - 6], fill=C["line"], width=1)
        y += hh
    return y + 24 - h0


TCOLS = [("股票", 330), ("收盤", 130), ("買進區間", 260), ("停損", 140), ("賣一半", 164)]  # 加起來 1024＝圖寬扣左右留白


def table(d, y, rows, measure=False, n_hold=0):
    """推薦總表（只列可買＋等拉回，一檔一列；觀望的名字在今晚重點）；回傳高度
    2026-12-21 手機版：字放大、拿掉「建議」欄（綠底＝可買、黃底＝等拉回），47 列縮成 8 列左右"""
    f, R = font(32), 58
    sub = "綠底＝可買，黃底＝等拉回；可買的近 60 天股價最穩排前面，下面有每檔原因"
    if n_hold:
        sub += "。另有 %d 檔先觀望，名字在「今晚重點」" % n_hold
    if not rows:
        sub = "今晚的名單都先觀望（%d 檔），原因在「今晚重點」和下面的卡片" % n_hold
    subs = wrap(d, sub, font(26), W - 2 * PAD - 30)
    top = 58 + len(subs) * 36 + 12
    h = top + ((len(rows) + 1) * R if rows else 70) + 30
    if measure:
        return h
    n_ok = sum(1 for r in rows if r.get("state") == "ok")
    d.text((PAD, y), "今晚可買 %d 檔" % n_ok + ("、等拉回 %d 檔" % (len(rows) - n_ok) if len(rows) > n_ok else ""), font=font(38, True), fill=C["head"])
    for i, x in enumerate(subs):
        d.text((PAD, y + 58 + i * 36), x, font=font(26), fill=C["sub"])
    y += top
    if not rows:
        d.text((PAD + 8, y + 10), "今晚沒有可買的股票。", font=font(FS, True), fill=C["hold"])
        return h
    d.rectangle([PAD, y, W - PAD, y + R], fill=C["head"])
    x = PAD
    for n, w in TCOLS:
        d.text((x + 10, y + R / 2), n, font=font(30, True), fill="white", anchor="lm")
        x += w
    y += R
    for r in rows:
        ok, hold = r.get("state") == "ok", r.get("state") == "hold"
        d.rectangle([PAD, y, W - PAD, y + R], fill=(232, 245, 240) if ok else (240, 242, 244) if hold else (253, 246, 227))
        vals = ["%s%s %s" % ("⭐" * ((r.get("star") or 0)), r["id"], r["name"]), analysis.px(r["prev"]),
                "%s～%s" % (analysis.px(r["lo"]), analysis.px(r["hi"])), analysis.px(r["stop"]), analysis.px(r["t1"]) if r.get("t1") else "—"]
        x = PAD
        for (n, w), v in zip(TCOLS, vals):
            v = str(v)
            if n == "股票":
                tag(d, x + 4, y + 7, v.replace("⭐", "★"), 30, R - 14, maxw=w - 10)
                x += w
                continue
            while d.textlength(v, font=f) > w - 14 and len(v) > 2:
                v = v[:-2] + "…"
            d.text((x + 10, y + R / 2), v, font=f, fill=C["ink"], anchor="lm")
            x += w
        d.line([PAD, y + R, W - PAD, y + R], fill=C["line"], width=1)
        y += R
    return h


def clean(x):
    """圖上字型沒有 emoji：去掉表情符號"""
    return re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", x).strip()


def cycle_notes(text):
    """循環股大漲訊號（review.cycle_alerts）縮成手機版：標題＋每檔一行買賣價位；產業原因、要盯的指標留在 Word／Discord"""
    out, cur = [], None
    for x in (text or "").split("\n"):
        s = x.strip()
        if not s:
            continue
        if not x.startswith(" ") and ("強訊號" in s or "起漲訊號" in s) and " 收 " in s:
            cur = clean(s)
            out.append("・" + cur)
        elif s.startswith("建議：") and cur:
            out[-1] = "・%s：%s" % (cur, s[3:])
        elif not x.startswith(" ") and not out:
            out.append(s)
        elif s.startswith("回測") and len(out) == 1:
            out[0] = "%s：%s（每檔的產業原因、要盯的指標看完整報告）" % (clean(out[0]), s)
    return out


def _item(d, note):
    """今晚重點的一則 → [(行, 字型, 顏色, 縮排)]：「標題：內容」的標題單獨一行粗體；「・」開頭是上一則的子項目"""
    n = clean(note)
    tw = W - 2 * PAD - 66  # 右邊留一個字的空間給「不放行首的標點」
    if note.lstrip().startswith("・") or note.startswith("  "):
        f = font(FS)
        rows = wrap(d, n.lstrip("・ "), f, tw - 40)
        return [(("・" if i == 0 else "") + r, f, C["ink"], 0 if i == 0 else 33) for i, r in enumerate(rows)]
    lead, sep, rest = n.partition("：")
    if sep and 2 <= len(lead) <= 46 and rest.strip():
        fb = font(FS, True)
        return [(r, fb, C["wait"], 0) for r in wrap(d, lead, fb, tw)] + [(r, font(FS), C["ink"], 0) for r in wrap(d, rest, font(FS), tw)]
    return [(r, font(FS), C["ink"], 0) for r in wrap(d, n, font(FS), tw)]


def notes_block(d, y, notes, measure=False, title=True):
    """今晚重點（一段一則，段落之間留空，方便手機滑著看）；回傳高度。
    build() 把每一則拆成自己的區塊，換頁時可以在則與則之間切開（以前整段一塊，12/21 那張高 7,090 像素、超過 1MB）"""
    if not notes:
        return 0
    items = [_item(d, n) for n in notes]
    gap = 18
    top = 70 if title else 10
    h = top + sum(len(it) * LH for it in items) + gap * (len(items) - 1) + 20
    if not measure:
        d.rectangle([PAD, y, W - PAD, y + h], fill=(253, 246, 227))
        if title:
            d.text((PAD + 16, y + 14), "今晚重點", font=font(38, True), fill=C["wait"])
        yy = y + top
        for it in items:
            for r, f, col, ind in it:
                d.text((PAD + 16 + ind, yy), r, font=f, fill=col)
                yy += LH
            yy += gap
    return h


MAXH = 6000      # 每張圖最高（太長手機看會糊）
MAXB = 950_000   # LINE 預覽圖上限 1MB（原圖與預覽用同一張）


def save(im, out):
    """存成 1MB 以內：先試 PNG，太大改 JPEG 逐步降畫質"""
    im.save(out, "PNG", optimize=True)
    if os.path.getsize(out) <= MAXB:
        return out
    os.remove(out)
    out = out[:-4] + ".jpg"
    for q in (85, 75, 65, 55, 45):
        im.save(out, "JPEG", quality=q, optimize=True)
        if os.path.getsize(out) <= MAXB:
            return out
    while os.path.getsize(out) > MAXB and im.width > 600:  # 還是太大（例如 12/21 第 2 張 1.06MB）：整張縮小一點再存
        im = im.resize((int(im.width * 0.9), int(im.height * 0.9)), Image.LANCZOS)
        im.save(out, "JPEG", quality=70, optimize=True)
    return out


def build(plan, data, profiles, n_img=4, top_ok=8, top_wait=5, notes=None):
    """最多 n_img 張圖、每張 1MB 內，盡量放進全部資訊：
    全部名單總表 → 今晚重點 → 推薦股完整原因卡 → 其餘股票精簡卡（放不下的才省略，並註明看 Word）"""
    by = {s["id"]: s for s in data["stocks"]}
    t = len(data["dates"]) - 1
    allrows = [r for r in plan.get("rows", []) if r.get("lo") and r.get("stop") and r["id"] in by]
    if not allrows:
        return []
    ok, wait, rest = brief.pick(plan, top_ok, top_wait)
    hold = [r for r in allrows if r.get("state") == "hold"]
    key = analysis.rank
    table_rows = [r for r in ok + wait + sorted(rest, key=lambda r: (r.get("state") != "ok", key(r))) if r["id"] in by]  # 手機版總表不列觀望
    full = [r for r in ok + wait if r["id"] in by and not str(r["id"]).startswith("00")]
    mini = [r for r in table_rows + sorted(hold, key=key) if r not in full and r["id"] in by]  # 觀望的精簡卡放最後，裝得下才放

    def item(r):
        s = by[r["id"]]
        head, F = fields(analysis.block(s, analysis.facts(s, t), profiles.get(r["id"]), r))
        F["建議"] = analysis.advise(s, t, r)
        hc = re.search(r"健檢[^）)]*", F.get("入選策略", ""))
        if hc and F.get("基本面"):
            F["基本面"] += "；" + hc.group(0)
        return head, F, (s, t, r)

    tmp = ImageDraw.Draw(Image.new("RGB", (W, 10)))
    blocks = []
    m0 = by.get("0050")
    if m0 and len([v for v in (m0.get("c") or [])[: t + 1] if v]) >= 60:  # 最上面：大盤（0050）走勢圖
        note = chart_img.market_note(m0, t)
        mh = 96 + chart_img.MKT_H + 20

        def mkt(d, y, m0=m0, note=note):
            d.text((PAD, y), "大盤走勢（以 0050 代表）", font=font(36, True), fill=C["head"])
            d.text((PAD, y + 48), note, font=font(29), fill=C["sub"])
            chart_img.draw_market(d, PAD, y + 92, W - 2 * PAD, chart_img.MKT_H, m0, t)
        blocks.append((mh + 20, mkt))
    nh = len(hold)
    blocks.append((table(tmp, 0, table_rows, True, nh), lambda d, y: table(d, y, table_rows, False, nh)))
    groups = []  # 今晚重點：「・」開頭的子項目跟著上一則，其餘一則一塊（換頁可以從中間切）
    for n in notes or []:
        if n.startswith("國際新聞：") and "；" in n:  # 新聞一則一行，不要擠成一大段
            news = [x.strip() for x in n[5:].split("；") if x.strip()]
            groups.append(["國際新聞：最新 %d 則標題" % len(news)] + ["・" + x for x in news])
            continue
        if groups and (n.lstrip().startswith("・") or n.startswith("  ")):
            groups[-1].append(n)
        else:
            groups.append([n])
    for i, g in enumerate(groups):
        blocks.append((notes_block(tmp, 0, g, True, i == 0) + (0 if i < len(groups) - 1 else 24),
                       lambda d, y, g=g, i=i: notes_block(d, y, g, False, i == 0)))
    for kind, rows in (("full", full), ("mini", mini)):
        for r in rows:
            h, F, ch = item(r)
            o = None if kind == "full" else MINI
            ch = ch if len([x for x in (ch[0].get("c") or [])[: ch[1] + 1] if x]) >= 10 else None  # 每檔都放走勢圖（資料太少的不放）
            blocks.append((card(tmp, 0, h, F, F["建議"], True, o, ch), lambda d, y, h=h, F=F, o=o, ch=ch: card(d, y, h, F, F["建議"], False, o, ch)))
    # 依序裝進最多 n_img 張；每張扣掉標題 120＋頁尾 60
    pages, cur, used = [], [], 0
    for bh, fn in blocks:
        if cur and used + bh > MAXH - 200:
            pages.append(cur)
            cur, used = [], 0
            if len(pages) == n_img:
                break
        cur.append((bh, fn))
        used += bh
    else:
        pages.append(cur)
    shown = sum(len(p) for p in pages)
    left = len(blocks) - shown
    date = plan.get("date") or data.get("asOf", "")
    outs = []
    for n, part in enumerate(pages, 1):
        foot = "還有 %d 則放不下，請按「打開完整報告」看 Word。" % left if left and n == len(pages) else ""
        H = 140 + sum(bh for bh, _ in part) + (130 if foot else 80)
        im = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(im)
        d.text((PAD, 22), "條件選股室｜推薦與原因（%d/%d）" % (n, len(pages)), font=font(42, True), fill=C["head"])
        d.text((PAD, 84), "%s 收盤｜國際風險：%s｜營收獲利訊號（F）" % (date, plan.get("risk", "—")), font=font(28), fill=C["sub"])
        y = 140
        for bh, fn in part:
            fn(d, y)
            y += bh
        if foot:
            d.text((PAD, H - 112), foot, font=font(29, True), fill=C["wait"])
        d.text((PAD, H - 56), "收盤跌破停損就出場；國際風險高時只買一半。依固定規則計算，不是投資建議。", font=font(26), fill=C["sub"])
        outs.append(save(im, os.path.join(DIR, "推薦_%s_%d.png" % (date, n))))
    return outs


if __name__ == "__main__":
    ld = lambda n, dft=None: json.load(open(os.path.join(DIR, n), encoding="utf-8")) if os.path.exists(os.path.join(DIR, n)) else dft
    for p in build(ld("sop_plan.json", {}), ld("data.json"), ld("stock_profiles.json", {})):
        print(p)

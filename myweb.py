"""
myweb.py - 只有使用者能看的網頁「我的戰情室」要用的資料（2026-12-30 使用者：「discord的報告也改成網頁」）
Discord 原本發的長文字改成網頁：晚報（持股、買賣、模擬、美股、自選股＋市場段落）存 my_evening.json、早報存 my_morning.json。
兩個檔都有持股，只能存進私人專案；公開專案、site-data、公開的執行紀錄都不可以放。
網頁程式是 my-board.html（沒有任何個人資料），由 Claude 例行工作發佈到私人 Artifact；網址放私人專案 myboard_url.txt。
"""
import datetime as dt
import json
import os

DIR = os.path.dirname(os.path.abspath(__file__))
SEP = "\n\n━━━━━━━━━━\n\n"
EVENING, MORNING = "my_evening.json", "my_morning.json"


def read(name):
    p = os.path.join(DIR, name)
    return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""


def on():
    """Discord 改看網頁：流程有開 DISCORD_WEB，而且兩個網頁的網址都有；缺一個就照舊發文字"""
    return os.environ.get("DISCORD_WEB") == "1" and all(read(n).startswith("https://") for n in ("myboard_url.txt", "fboard_share.txt"))


def save(name, obj):
    p = os.path.join(DIR, name)
    json.dump(obj, open(p + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    os.replace(p + ".tmp", p)


def sections(full, priv):
    """報告文字切成段落 [{t 標題, b 內文, p 是不是只給自己}]，只給自己的排前面"""
    mine = {x.strip() for x in priv.split(SEP) if x.strip()}
    out = []
    for x in full.split(SEP):
        x = x.strip()
        if x:
            head, _, body = x.partition("\n")
            out.append({"t": head.strip(), "b": body.strip("\n"), "p": x in mine})
    return sorted(out, key=lambda s: not s["p"])


def evening(data, sell, date, asof):
    """晚報：文字段落＋持股 K 線；date＝報告日（跟 report.json 的 line_for 一樣，line_button.py 用來核對）、asof＝收盤資料日；回傳段落數（0＝沒有內容、不寫檔）"""
    old = os.path.join(DIR, EVENING)
    if os.path.exists(old):
        os.remove(old)
    secs = sections(read("report_discord.txt"), read("report_line_private.txt"))
    if not secs:
        return 0
    import report_web
    by, t, holds = {s["id"]: s for s in data["stocks"]}, len(data["dates"]) - 1, []
    for h in (sell or {}).get("holds") or []:
        x = {k: h.get(k) for k in ("id", "name", "qty", "cost", "stop", "t1", "t2", "close", "action")}
        s = by.get(h["id"])
        if s:
            x["k"], x["ma"] = report_web.kbars(s, t, 60), report_web.ma_win(s["c"], t, 60)
        holds.append(x)
    save(EVENING, {"date": str(date), "asof": str(asof), "made": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "dates": data["dates"][-60:],
                   "holds": holds, "secs": secs, "fboard": read("fboard_share.txt").split("#")[0]})
    return len(secs)


def morning(text, priv):
    """早報：開盤檢查文字＋持股開盤提醒（沒有要注意的就是空的）"""
    n = dt.datetime.now()
    save(MORNING, {"date": n.date().isoformat(), "time": n.strftime("%H:%M"), "text": text.strip(), "priv": (priv or "").strip(),
                   "fboard": read("fboard_share.txt").split("#")[0]})

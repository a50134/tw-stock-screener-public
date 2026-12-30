"""
line_button.py - 網頁發佈完才發 LINE 按鈕（2026-12-25 使用者要求）
用法：python line_button.py evening|morning|weekly [--force] [--dry-run]
- 2026-12-30 起同時發 Discord 連結（我的戰情室＋F 戰情室），LINE 只有 F 戰情室、不會有私人網頁的連結
- 週末晚報（2026-12-25）：存股週報按鈕併在 evening 那一則；weekly 保留給手動用
- weekly（2026-12-24 使用者要求）：存股高息週報網頁（hy-data 的 hy.json）發佈到 F 戰情室後，LINE 發按鈕、Discord 發連結
流程：Claude 例行工作把網頁發佈到 F 戰情室之後，執行 line_button.yml 呼叫這支；這裡才發 LINE（只有一則按鈕），所以點開一定是最新內容。
- evening：site-data 的 report.json 要有 line_for（晚報有發送的那晚才會寫），而且還沒發過
- morning：site-data 的 am.json 的 date 要是今天（休市日不會產生）、而且還沒發過
- 已發過的記錄在 line-state 分支的 line_sent.json（同一個晚上／早上不重複發；--force 強制重發）
- 網址放在私人專案的 fboard_share.txt（不放進公開專案），沒有網址就不發
"""
import datetime as dt
import json
import os
import subprocess
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
KIND = sys.argv[1] if len(sys.argv) > 1 else ""
FORCE, DRY = "--force" in sys.argv, "--dry-run" in sys.argv


def sh(*a, **k):
    return subprocess.run(a, cwd=DIR, capture_output=True, text=True, **k)


def show(branch, name):
    sh("git", "fetch", "-q", "--depth", "1", "origin", branch)
    r = sh("git", "show", "FETCH_HEAD:" + name)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def mine_info(kind, key):
    """我的戰情室（只有使用者能看）的網址，和這次的資料有沒有更新成功；內容不印出來（執行紀錄是公開的）"""
    try:
        url = open(os.path.join(DIR, "myboard_url.txt"), encoding="utf-8").read().strip().split("#")[0]
    except OSError:
        return "", False
    try:
        d = json.load(open(os.path.join(DIR, "priv", "my_evening.json" if kind == "evening" else "my_morning.json"), encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return (url if url.startswith("https://") else ""), d.get("date") == key[:10]


def discord_text(kind, key, base, hy):
    """Discord 只發連結（2026-12-30 使用者：「discord的報告也改成網頁」）；沒有私人網頁網址就回傳空字串，不發"""
    url, fresh = mine_info(kind, key)
    if not url:
        return ""
    L = ["📱 **%s 早報**" % key if kind == "morning" else "📱 **%s 晚報**" % key]
    L.append("🔒 持股與買賣（只有你能開）：<%s#%s>" % (url, kind) + ("" if fresh else "\n　⚠️ 這頁這次沒有更新成功，看到的是上一次的內容"))
    L.append("📋 %s：<%s#%s>" % (("早上檢查", base, "am") if kind == "morning" else ("今晚選股報告", base, "report")))
    if hy:
        L.append("💰 存股週報（資料到 %s）：<%s#hy>" % (hy, base))
    return "\n".join(L)


def flex(title, note, label, uri, small, more=()):
    return {"type": "flex", "altText": title, "contents": {"type": "bubble",
            "body": {"type": "box", "layout": "vertical", "contents": [
                {"type": "text", "text": "條件選股室", "weight": "bold", "size": "lg"},
                {"type": "text", "text": note, "size": "sm", "color": "#666666", "wrap": True}]
                + ([{"type": "text", "text": small, "size": "xs", "color": "#999999", "wrap": True, "margin": "md"}] if small else [])},
            "footer": {"type": "box", "layout": "vertical", "spacing": "sm", "contents": [
                {"type": "button", "style": "primary", "color": "#0D6C7B", "action": {"type": "uri", "label": label, "uri": uri}}]
                + [{"type": "button", "style": "secondary", "action": {"type": "uri", "label": a, "uri": u}} for a, u in more]}}}


def main():
    if KIND not in ("evening", "morning", "weekly"):
        sys.exit("用法：python line_button.py evening|morning|weekly [--force] [--dry-run]")
    try:
        base = open(os.path.join(DIR, "fboard_share.txt"), encoding="utf-8").read().strip().split("#")[0]
    except OSError:
        base = ""
    if not base.startswith("https://"):
        print("沒有 F 戰情室網址（私人專案的 fboard_share.txt），不發 LINE")
        return
    today = (dt.datetime.utcnow() + dt.timedelta(hours=8)).date().isoformat()
    with_hy = None
    if KIND == "evening":
        rep = show("site-data", "report.json") or {}
        key = rep.get("line_for")
        if not key:
            print("report.json 沒有 line_for（今晚晚報沒有發送、或網頁資料還沒產生），不發 LINE")
            return
        note, more = "%s 的推薦、原因與 K 線圖都在網頁裡" % key, []
        hy = show("hy-data", "hy.json") or {}
        if hy.get("made") and 0 <= (dt.date.fromisoformat(hy["made"]) - dt.date.fromisoformat(key[:10])).days <= 1:
            with_hy = hy["date"]  # 週末晚報：存股高息週報併在同一則（2026-12-25 使用者要求），LINE 只算一次
            note += "；本週的存股高息週報也出了"
            more = [("打開存股週報", base + "#hy")]
        msg = flex("條件選股室｜%s 晚報" % key, note, "打開今晚報告", base + "#report", "", more)
    elif KIND == "weekly":
        hy = show("hy-data", "hy.json")
        if not hy:
            print("hy-data 沒有 hy.json，不發")
            return
        key = hy["date"]
        top = "、".join("%s %s" % (x["id"], x["name"]) for x in hy["items"][:3])
        msg = flex("條件選股室｜存股高息週報", "資料到 %s。前 3 名：%s。10 檔的原因與日 K 線都在網頁裡" % (key, top), "打開存股週報", base + "#hy", "")
    else:
        am = show("site-data", "am.json") or {}
        key = am.get("date")
        if key != today:
            print("am.json 的日期是 %s、不是今天 %s（休市日或還沒產生），不發 LINE" % (key, today))
            return
        msg = flex("條件選股室｜早上檢查", "昨晚名單今天的開盤價、買賣點與選股策略都在網頁裡", "打開早上檢查", base + "#am", "")
    st = show("line-state", "line_sent.json") or {}
    dkey = KIND + "_discord"
    dtext = discord_text(KIND, key, base, with_hy) if KIND in ("evening", "morning") else ""
    need_line, need_dc = FORCE or st.get(KIND) != key, bool(dtext) and (FORCE or st.get(dkey) != key)
    if not need_line and not need_dc:
        print("%s %s 已經發過了，不重複發" % (KIND, key))
        return
    if DRY:
        print("（試跑）LINE %s：" % ("會發" if need_line else "已發過"), json.dumps(msg, ensure_ascii=False)[:300])
        print("（試跑）Discord %s" % ("會發連結 %d 行" % len(dtext.splitlines()) if need_dc else "不發"))
        return

    def done(k):
        st[k] = key
        with open(os.path.join(DIR, "line_sent.json"), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)

    err = []
    hook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if need_dc and hook:  # Discord 和 LINE 各自記錄，一邊失敗不影響另一邊
        try:
            import send_report
            send_report.send_discord(hook, dtext)
            done(dkey)
            print("已發 Discord 連結：%s %s" % (KIND, key))
        except Exception as e:
            err.append("Discord 發送失敗（%s）" % type(e).__name__)
    if not need_line:
        if err:
            sys.exit("、".join(err))
        return
    with open(os.path.join(DIR, "line_btn.txt"), "w", encoding="utf-8") as f:
        f.write("條件選股室 %s 按鈕" % KIND)
    with open(os.path.join(DIR, "line_btn.json"), "w", encoding="utf-8") as f:
        json.dump([msg], f, ensure_ascii=False)
    env = dict(os.environ, LINE_KIND=KIND)
    r = subprocess.run([sys.executable, "send_report.py", "line_btn.txt", "--line-only", "--images-only", "--extra", "line_btn.json"], cwd=DIR, env=env)
    if r.returncode:
        sys.exit("、".join(err + ["LINE 發送失敗"]))
    if (KIND == "weekly" or with_hy) and not dtext:  # 有 dtext 時週報連結已經在同一則
        import send_report
        if hook:
            send_report.send_discord(hook, "📱 存股高息週報網頁版（資料到 %s）：%s#hy" % (with_hy or key, base))
    done(KIND)
    print("已發 LINE 按鈕：%s %s" % (KIND, key))
    if err:
        sys.exit("、".join(err))


if __name__ == "__main__":
    main()

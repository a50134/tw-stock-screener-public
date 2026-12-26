"""
tv_fetch.py - 抓財經節目（錢線百分百、理財達人秀、財經皓角）最近幾集的 YouTube 標題、簡介、自動字幕（給 Claude 讀，整理節目提到的選股策略再回測）

用法：python research/tv_fetch.py 輸出資料夾 [天數=3]
結果：輸出資料夾/日期_影片代號.json（title、date、url、desc、subs 純文字），已經抓過的會跳過
需要：pip install yt-dlp
"""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import time

OUT = sys.argv[1] if len(sys.argv) > 1 else "tv"
DAYS = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 3
# YouTube 登入資料（cookies.txt，存在 GitHub Secrets 的 YT_COOKIES）：有的話用備用帳號身分看影片，才抓得到字幕
CK = os.environ.get("YT_COOKIES_FILE") or ""
HAS_CK = bool(CK and os.path.exists(CK) and os.path.getsize(CK) > 100)


def _logged_in(path):
    """登入資料裡有沒有真正登入用的 cookie（LOGIN_INFO 或 SID）；不完整的登入資料反而容易被當機器人"""
    try:
        rows = [r[len("#HttpOnly_"):] if r.startswith("#HttpOnly_") else r for r in open(path, encoding="utf-8", errors="ignore").read().splitlines()]
        names = {r.split("\t")[5] for r in rows if r.strip() and not r.startswith("#") and len(r.split("\t")) >= 7 and "youtube.com" in r.split("\t")[0]}
    except OSError:
        return False
    return "LOGIN_INFO" in names  # youtube.com 的 LOGIN_INFO 才是真的登入


# 2026-12-02 使用者：「每次都要一直登入太麻煩」→ 先試不登入：用 bgutil PO Token 外掛（工作流程開一個本機服務）通過機器人檢查；
# 登入資料不完整（沒有 LOGIN_INFO／SID）就不用它
USE_CK = HAS_CK and _logged_in(CK) and os.environ.get("YT_NO_COOKIES") != "1"
YT = ["yt-dlp", "--sleep-requests", "3", "--sleep-subtitles", "5"] + (["--cookies", CK] if USE_CK else [])
# 追蹤的節目：（名稱、YouTube 搜尋字、標題一定要有的字）；搜尋結果依上傳日期排序，只留 20 分鐘以上的完整集數
SHOWS = [
    ("錢線百分百", "錢線百分百 完整版", "錢線百分百"),
    ("財經週日趴", "財經週日趴", "週日趴"),
    ("理財達人秀", "理財達人秀", "理財達人秀"),  # 2026-12-25 使用者要求四大節目都看（12/06 曾移除，這次加回；沒有字幕，用語音辨識）
    ("57股市同學會", "57股市同學會", "股市同學會"),  # 2026-12-24 使用者要求加入（57 為頻道名，標題只要有「股市同學會」就收）
    # 2026-12-06 使用者：「只留錢線百分百和財經週日趴」→ 已移除理財達人秀、財經皓角、財經週末趴、台股達人秀
    # （節目說法回測幾乎都沒有優勢，追蹤越多越花時間）
]


def cookie_check(path):
    """只看格式與 cookie 名稱（不印出內容），用來判斷登入資料有沒有貼對"""
    lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
    rows = [(x[len("#HttpOnly_"):] if x.startswith("#HttpOnly_") else x).split("\t") for x in lines
            if x.strip() and (x.startswith("#HttpOnly_") or not x.startswith("#"))]  # HttpOnly 的 cookie 前面會加 #HttpOnly_
    ok = [r for r in rows if len(r) >= 7]
    yt = [r for r in ok if "youtube.com" in r[0]]
    names = {r[5] for r in yt}
    need = ["SID", "__Secure-3PSID", "LOGIN_INFO", "SAPISID"]
    now = time.time()
    expired = sum(1 for r in yt if r[4].isdigit() and 0 < int(r[4]) < now)
    head = "Netscape 格式" if lines and "Netscape" in lines[0] else "第一行不是 Netscape 格式（可能貼錯檔案或格式）"
    return "%s；共 %d 行、正確格式 %d 行、youtube.com %d 個、已過期 %d 個；登入用的 cookie：%s" % (
        head, len(lines), len(ok), len(yt), expired, "、".join("%s %s" % (n, "有" if n in names else "沒有") for n in need))


def search_url(q):
    import urllib.parse
    return "https://www.youtube.com/results?search_query=%s&sp=CAI%%253D" % urllib.parse.quote_plus(q)


def title_date(t):
    """標題裡的日期：20261123、2026/11/23、2026.11.23、2026-11-23"""
    m = re.search(r"(20\d{2})[./-]?(\d{1,2})[./-]?(\d{1,2})", t or "")
    if not m:
        return ""
    y, mo, d = m.groups()
    if not (1 <= int(mo) <= 12 and 1 <= int(d) <= 31):
        return ""
    return "%s%02d%02d" % (y, int(mo), int(d))


def vtt_text(path):
    """字幕檔 → 去掉時間碼與重複行的純文字"""
    out, last = [], ""
    for line in open(path, encoding="utf-8", errors="ignore"):
        line = re.sub(r"<[^>]+>", "", line).strip()
        if not line or "-->" in line or line.startswith(("WEBVTT", "Kind:", "Language:")) or line.isdigit():
            continue
        if line != last:
            out.append(line)
            last = line
    return "".join(x if re.search(r"[，。！？]$", x) else x + "，" for x in out)


KEEP_DAYS = 14  # 保險用：逐字稿平常由每天的例行「讀完整集、做完報告」後用 --purge 刪掉；超過 14 天沒讀的才自動刪（2026-12-25 前是 3 天，補抓的舊集數會還沒讀就被刪）
WEEKLY = {"財經週日趴": 28}  # 每週一集的節目往回看幾天（漏抓的會補）
MAX_ASR = 8  # 每次最多語音辨識幾集（一集約 1 小時，辨識要 6～10 分鐘；四大節目每天約 5 集，2026-12-25 由 5 調到 8）
_MODEL = []


def decode16k(path):
    """聲音檔 → 16kHz 單聲道數字陣列（自己解碼；新版 av 套件拿掉了 faster-whisper 內建解碼用的參數）"""
    import av
    import numpy as np
    out = []
    rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(path) as c:
        for fr in c.decode(audio=0):
            for f in rs.resample(fr):
                out.append(f.to_ndarray().reshape(-1))
        for f in rs.resample(None):
            out.append(f.to_ndarray().reshape(-1))
    return (np.concatenate(out).astype(np.float32) / 32768.0) if out else np.zeros(0, np.float32)


def transcribe(url, tmp):
    """下載聲音 → faster-whisper 轉文字 → 轉成繁體；失敗回傳空字串"""
    for f in glob.glob(tmp + "/a.*"):
        os.remove(f)
    # 直接下載原始聲音檔（不轉檔，GitHub 的機器沒有 ffmpeg；faster-whisper 自己會解碼）
    r = subprocess.run(YT + ["-f", "bestaudio[ext=m4a]/bestaudio", "-o", tmp + "/a.%(ext)s", url], capture_output=True, text=True)
    aud = [f for f in glob.glob(tmp + "/a.*") if not f.endswith(".part")]
    if r.returncode or not aud:
        err = [x for x in r.stderr.splitlines() if "ERROR" in x]
        print("聲音下載失敗：", (err[-1] if err else r.stderr[-200:])[:200], flush=True)
        return ""
    try:
        from faster_whisper import WhisperModel
        if not _MODEL:
            _MODEL.append(WhisperModel("small", device="cpu", compute_type="int8"))
        t0 = time.time()
        segs, _ = _MODEL[0].transcribe(decode16k(aud[0]), language="zh", vad_filter=True, beam_size=1,
                                       initial_prompt="以下是台灣的股市財經節目，使用繁體中文。")
        text = "，".join(x.text.strip() for x in segs if x.text.strip())
        try:
            import opencc
            text = opencc.OpenCC("s2twp").convert(text)
        except Exception:
            pass
        print("語音辨識完成：%d 字、%.0f 秒" % (len(text), time.time() - t0), flush=True)
        os.remove(aud[0])  # 使用者要求：資料收集好就刪掉下載的檔案
        return text
    except Exception as ex:
        print("語音辨識失敗：", type(ex).__name__, str(ex)[:150], flush=True)
        return ""


def purge(ids):
    """讀完整集、做完報告後刪掉逐字稿全文，只留標題與日期（2026-12-25 使用者要求）：python research/tv_fetch.py 資料夾 --purge 影片代號 ..."""
    for p in glob.glob(os.path.join(OUT, "*_*.json")):
        if os.path.basename(p).split("_", 1)[1][:-5] in ids:
            rec = json.load(open(p, encoding="utf-8"))
            rec["subs"], rec["purged"] = "", True
            json.dump(rec, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print("已刪逐字稿：", rec.get("date"), (rec.get("title") or "")[:40])


def mark(vid, date, show, title):
    """用 Firecrawl 讀完字幕的集數（2026-12-26 使用者同意）：只記標題與日期，之後不再重複抓：--mark 影片代號 日期 節目 標題"""
    json.dump({"id": vid, "show": show, "title": title, "date": date, "subs": "", "asr": False, "purged": True, "via": "firecrawl"},
              open(os.path.join(OUT, "%s_%s.json" % (date, vid)), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("已記錄讀過：", date, title[:40])


def norm(t):
    return re.sub(r"\s+", "", t or "")


def main():
    os.makedirs(OUT, exist_ok=True)
    keep = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    done, titles = set(), set()
    for p in glob.glob(os.path.join(OUT, "*_*.json")):
        rec = json.load(open(p, encoding="utf-8"))
        if rec.get("subs") and (rec.get("date") or "9") < keep:
            # 使用者要求：資訊收集好（每天的例行分析已讀過）就刪掉下載的內容，只留標題、日期
            rec["subs"], rec["purged"] = "", True
            json.dump(rec, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if rec.get("subs") or rec.get("purged"):
            done.add(os.path.basename(p).split("_", 1)[1][:-5])  # 沒字幕的下次再試
            titles.add(norm(rec.get("title")))
    since = (dt.date.today() - dt.timedelta(days=DAYS)).strftime("%Y%m%d")
    items = []
    for show, q, key in SHOWS:
        r = subprocess.run(YT + ["--flat-playlist", "--playlist-end", "25", "-J", search_url(q)], capture_output=True, text=True)
        if r.returncode:
            print("搜尋失敗：", show, r.stderr[-300:])
            continue
        got = [dict(e, show=show) for e in json.loads(r.stdout).get("entries") or []
               if len(e.get("id") or "") == 11 and key in (e.get("title") or "") and (e.get("duration") or 9999) >= 1200]  # 只要影片（頻道、播放清單也會出現在搜尋結果）
        print("%s：搜尋到 %d 支" % (show, len(got)))
        items += got
    # 之前存過、但還沒有字幕的集數（例如被擋或語音辨識沒輪到）：不管這次搜尋有沒有出現都重試
    for p in glob.glob(os.path.join(OUT, "*_*.json")):
        rec = json.load(open(p, encoding="utf-8"))
        vid = os.path.basename(p).split("_", 1)[1][:-5]
        if not rec.get("subs") and not rec.get("purged") and (rec.get("date") or "").replace("-", "") >= since:
            items.append({"id": vid, "title": rec.get("title"), "show": rec.get("show"), "duration": rec.get("duration"),
                          "description": rec.get("desc")})
    seen = set()
    items = [e for e in items if not (e["id"] in seen or seen.add(e["id"]))]  # 同一支影片只處理一次
    # 各節目輪流抓：被 YouTube 擋時才不會永遠只試到排第一的節目（2026-12-24 理財達人秀整天沒輪到）
    nth = {}
    for e in items:
        nth[e["show"]] = nth.get(e["show"], -1) + 1
        e["_k"] = nth[e["show"]]
    items.sort(key=lambda e: e["_k"])
    op = os.path.join(OUT, "old.json")  # 查過確定太舊的影片：以後不再問 YouTube（少問就比較不會被擋）
    old = set(json.load(open(op, encoding="utf-8"))) if os.path.exists(op) else set()
    if not items:
        print("沒有搜尋到任何節目（YouTube 搜尋頁可能暫時失敗），只做清除")
        return
    print("登入資料：", ("有，使用中" if USE_CK else "有，但不完整或設定不用，改用不登入＋PO Token") if HAS_CK else "沒有，用不登入＋PO Token")
    if HAS_CK:
        print("登入資料檢查：", cookie_check(CK))
    blocked, asr_n, streak = 0, 0, 0
    tmp = "/tmp/tvsub"
    os.makedirs(tmp, exist_ok=True)
    n = 0
    for e in items:
        vid = e["id"]
        if vid in done or vid in old or norm(e.get("title")) in titles:  # 同一集重複上傳的只抓一次
            continue
        lim = min(since, (dt.date.today() - dt.timedelta(days=WEEKLY.get(e["show"], 0))).strftime("%Y%m%d"))
        url = "https://www.youtube.com/watch?v=" + vid
        d = title_date(e.get("title"))
        if d and d < lim:  # 標題就看得出太舊：不去問 YouTube（問太多次會被當機器人擋）
            continue
        time.sleep(4)
        rec = {"show": e["show"], "title": e.get("title"), "date": "%s-%s-%s" % (d[:4], d[4:6], d[6:]) if d else "", "url": url,
               "duration": e.get("duration"), "desc": e.get("description") or "", "chapters": [], "subs": ""}
        # 單支影片頁：YouTube 常擋 GitHub 的機器（要登入確認不是機器人），擋掉就只存搜尋頁的標題
        info = subprocess.run(YT + ["-J", "--skip-download", url], capture_output=True, text=True)
        if info.returncode and any(k in info.stderr for k in ("Requested format is not available", "Premieres in", "live event", "This live event")):
            # 2026-12-25：剛上傳還在處理（沒有可下載的格式）、首播還沒開始：不是被擋，不算連續被擋，下次再試
            print("還不能下載（影片可能還在處理）：", e["show"], vid, flush=True)
            continue
        if info.returncode:
            blocked += 1
            streak += 1
            err = [x for x in info.stderr.splitlines() if "ERROR" in x]
            print("讀不到：", e["show"], vid, (err[-1] if err else info.stderr[-200:])[:200], flush=True)
            if streak >= 2:  # 連續被擋：先停，避免一直問 YouTube 讓帳號被標成機器人
                print("連續被 YouTube 擋，這次先停（下次排程再試）")
                break
            continue  # 被擋就不存（不要蓋掉之前的紀錄）
        else:
            streak = 0
            j = json.loads(info.stdout)
            u = j.get("upload_date") or d
            rec.update(date="%s-%s-%s" % (u[:4], u[4:6], u[6:]), desc=j.get("description") or rec["desc"],
                       chapters=[c.get("title") for c in j.get("chapters") or []])
            for f in glob.glob(tmp + "/*"):
                os.remove(f)
            subprocess.run(YT + ["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "zh-Hant,zh-TW,zh-Hans,zh.*",
                            "--sub-format", "vtt", "-o", tmp + "/%(id)s.%(ext)s", url], capture_output=True, text=True)
            subs = sorted(glob.glob(tmp + "/*.vtt"), key=lambda p: ("Hant" not in p and "TW" not in p, p))
            rec["subs"] = vtt_text(subs[0]) if subs else ""
            if not rec["subs"] and asr_n < MAX_ASR and rec["date"].replace("-", "") >= lim:
                # 有些頻道（理財達人秀、週日趴）沒有字幕：下載聲音，用語音辨識（Whisper）轉成文字
                asr_n += 1
                rec["subs"] = transcribe(url, tmp)
                rec["asr"] = bool(rec["subs"])
        if not rec["date"] or rec["date"].replace("-", "") < lim:
            old.add(vid)
            json.dump(sorted(old), open(op, "w", encoding="utf-8"))
            continue
        json.dump(rec, open(os.path.join(OUT, "%s_%s.json" % (rec["date"], vid)), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("存好：", rec["date"], rec["title"][:50], "字幕 %d 字" % len(rec["subs"]))
        n += 1
        if rec["subs"]:
            titles.add(norm(rec["title"]))
    print("新增 %d 集；被 YouTube 擋 %d 次；語音辨識 %d 集" % (n, blocked, asr_n))
    if blocked and USE_CK:
        print("⚠️ 有登入資料還是被擋：登入資料可能過期了，請重新匯出 cookies 存到 YT_COOKIES")


if __name__ == "__main__":
    if "--purge" in sys.argv:
        purge(set(sys.argv[sys.argv.index("--purge") + 1:]))
    elif "--mark" in sys.argv:
        mark(*sys.argv[sys.argv.index("--mark") + 1:][:4])
    else:
        main()

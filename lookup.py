"""
lookup.py - 查個股：輸入代號或名稱，馬上從 FinMind 抓資料分析（不用等早晚的排程）

內容跟晚上報告的個股分析一樣：主要業務、上下游、為何可能上漲、最近走勢、營收、籌碼（外資／投信／融資）、
技術面（均線、支撐、壓力）、基本面、是否循環股（低點買、高點賣的價位）、推估目標、買賣建議，再加最近新聞（利多／利空）
你有持股的話，Discord 版會多一段「持股賣出提醒」（只發 Discord，不印在公開的執行紀錄）

用法：python lookup.py 1605 台積電 2603      # 代號或名稱都可以，空白或逗號分隔
      python lookup.py 1605 --deep          # 加深入分析（大事件反應、預約單掛多少、幾點下單、1 萬次模擬）
      python lookup.py 1605 --dry           # 只印在畫面，不發 Discord
      python lookup.py 1605 --no-bt         # 不做 5 年回測（比較快）
結果：lookup.txt（公開版，不含持股）、Discord（含持股提醒）
"""
import json
import os
import re
import subprocess
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
DRY = "--dry" in sys.argv


def resolve(words):
    """名稱 → 代號；回傳 (代號清單, 找不到的字)"""
    import fetch_finmind
    fetch_finmind.TOKEN = (os.environ.get("FINMIND_TOKEN") or "").strip()
    ids, miss, info = [], [], None
    for w in words:
        if re.fullmatch(r"\d{4,6}[A-Z]?", w):
            ids.append(w)
            continue
        if info is None:
            info = fetch_finmind.get("TaiwanStockInfo")
        hit = [d["stock_id"] for d in info if d.get("stock_name") == w] or \
              [d["stock_id"] for d in info if w in str(d.get("stock_name", "")) and re.fullmatch(r"\d{4}", d["stock_id"])]
        if hit:
            ids.append(hit[0])
        else:
            miss.append(w)
    return list(dict.fromkeys(ids)), miss


def add_band(sid):
    """循環股但還沒有「近 5 年平均高低點」：現在算一份（只放在這次執行，不存檔）"""
    import analysis
    import cycle
    import datetime as dt
    bands = analysis._ld("cycle_bands.json", {}).setdefault("bands", {})
    if sid in bands or not analysis.is_cyc(analysis._ld("stock_profiles.json", {}).get(sid)):
        return
    y = dt.date.today().year
    try:
        ys = cycle.twse_years(sid)
    except Exception:
        ys = {}
    if len(ys) < 4:
        try:
            ys = cycle.finmind_years(sid, y - cycle.YEARS - 1)
        except Exception:
            ys = {}
    b = cycle.band(ys, y)
    if b:
        bands[sid] = b


def news_lines(s, n=5):
    import datetime as dt
    cut = (dt.date.today() - dt.timedelta(days=10)).isoformat()
    out = []
    seen = set()
    for x in s.get("news") or []:
        if str(x.get("d", ""))[:10] < cut:  # 太舊的不算（2026-12-12 審查：之前全是 30 天前的）
            continue
        k = x["title"].rsplit(" - ", 1)[0]
        if k in seen or "個股概覽" in k:  # 重複的、沒內容的股價頁不算新聞
            continue
        seen.add(k)
        if len(out) >= n:
            break
        out.append("　%s %s" % (x["d"][5:].replace("-", "/"), x["title"].rsplit(" - ", 1)[0]))
    return out


# 第 3 階段新聞檢查（2026-12-12 使用者要求）：每檔候選股看近 7 天新聞，只做「一票否決」與「事件提醒」，利多不加分（利多多半已反映在股價、沒有歷史資料可回測）
VETO = ("掏空", "違約", "跳票", "檢調", "搜索", "起訴", "約談", "處置", "全額交割", "暫停交易", "停止買賣", "下市", "破產", "重整", "財報不實",
        "保留意見", "更正財報", "火災", "停工", "召回", "取消收購", "砍單", "下修財測", "下修展望", "出口管制", "禁令", "裁罰", "遭罰", "虧損擴大")
EVENT = ("法說會", "除權息", "除息", "除權", "股東會", "現金增資", "增資", "可轉債", "公司債")


def news_check(s, days=7):
    """回傳 (否決理由清單, 事件提醒清單, 看了幾則)；只看近 days 天、標題去重"""
    import datetime as dt
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    veto, event, seen, n = [], [], set(), 0
    for x in s.get("news") or []:
        title = x["title"].rsplit(" - ", 1)[0]
        if x["d"] < cut or title in seen or "個股概覽" in title:
            continue
        seen.add(title)
        n += 1
        for w in VETO:
            if w in title:
                veto.append("%s「%s」%s" % (x["d"][5:].replace("-", "/"), w, title[:40]))
                break
        else:
            for w in EVENT:
                if w in title:
                    event.append("%s「%s」%s" % (x["d"][5:].replace("-", "/"), w, title[:40]))
                    break
    return veto, event, n


def news_check_line(s):
    veto, event, n = news_check(s)
    if veto:
        return "・📰 新聞檢查（近 7 天 %d 則）：⛔ 有可能一票否決的消息，先弄清楚再買：" % n + "；".join(veto[:3])
    if event:
        return "・📰 新聞檢查（近 7 天 %d 則）：⚠️ 有事件要小心（法說會／除權息／增資等，前後容易跳空，可縮小或避開）：" % n + "；".join(event[:3])
    if n == 0:
        return "・📰 新聞檢查：⚪ 近 7 天沒抓到這檔的新聞（不代表沒事，下單前自己看一眼公開資訊觀測站的重大訊息）"
    return "・📰 新聞檢查（近 7 天 %d 則）：✅ 沒看到否決或事件消息（只是標題關鍵字，新聞沒有涵蓋公開資訊觀測站的重大訊息，下單前仍要自己看一眼）" % n


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--event" in sys.argv:  # GitHub 手動執行：從事件檔讀輸入，不經過環境變數（執行紀錄不會顯示查了什麼）
        args = [str((json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8")).get("inputs") or {}).get("ids", ""))]
    words = [w for a in args for w in re.split(r"[\s,，、]+", a) if w]
    if not words:
        print("請輸入股票代號或名稱，例如：python lookup.py 1605 台積電")
        return
    # 美股代號（英文字母，例如 KO、MMM、VOO）：另外用 us.py 查（Yahoo Finance，不佔 FinMind 額度）
    usw = [w.upper() for w in words if re.fullmatch(r"[A-Za-z]{1,5}(\.[A-Za-z])?", w)]
    words = [w for w in words if w.upper() not in usw]
    us_txt = []
    if usw:
        try:
            import us
            us_txt = [us.lookup(t) for t in usw]
        except Exception as e:
            print("美股查詢失敗：", type(e).__name__)
        print("美股 %d 檔" % len(us_txt))
    if not words:
        head = "🔍 查美股（%s）" % __import__("datetime").date.today().isoformat()
        tail = "依 Yahoo Finance 公開資料與固定規則整理，不是投資建議。"
        txt = "\n\n".join([head] + us_txt + [tail])
        open(os.path.join(DIR, "lookup.txt"), "w", encoding="utf-8").write(txt)
        open(os.path.join(DIR, "lookup_full.txt"), "w", encoding="utf-8").write(txt)
        if DRY:
            print(txt)
            return
        url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
        if url:
            import send_report
            send_report.send_discord(url, txt)
        return
    ids, miss = resolve(words)
    if miss:
        print("有 %d 個找不到（名稱打錯或已下市）" % len(miss))  # 不印查了什麼（公開執行紀錄）
    if not ids:
        sys.exit(1)
    # 抓一年多的日K、法人、融資、營收、財報、新聞，以及國際／原料新聞
    r = subprocess.run([sys.executable, os.path.join(DIR, "fetch_finmind.py")] + ids + ["--days", "260", "--out", "lookup.json"], cwd=DIR)
    if r.returncode or not os.path.exists(os.path.join(DIR, "lookup.json")):
        print("FinMind 資料抓取失敗")
        sys.exit(1)
    try:  # 集保大戶持股：用每晚存的歷史（沒有就現在抓最新一週）
        import tdcc
        if not os.path.exists(tdcc.HIST):
            tdcc.update()
        tdcc.merge(os.path.join(DIR, "lookup.json"))
    except Exception as e:
        print("集保大戶資料失敗，略過：", type(e).__name__)
    try:  # 內部人申報：用每晚存的歷史（沒有就現在抓最新一天）
        import insider
        if not os.path.exists(insider.HIST):
            insider.update()
        insider.merge(os.path.join(DIR, "lookup.json"))
    except Exception as e:
        print("內部人申報資料失敗，略過：", type(e).__name__)
    data = json.load(open(os.path.join(DIR, "lookup.json"), encoding="utf-8"))
    json.dump({"macro": data.get("macro") or []}, open(os.path.join(DIR, "macro.json"), "w", encoding="utf-8"), ensure_ascii=False)
    import analysis
    import exits
    prof = analysis._ld("stock_profiles.json", {})
    cfg = json.load(open(os.path.join(DIR, "sop_config.json"), encoding="utf-8")) if os.path.exists(os.path.join(DIR, "sop_config.json")) else {}
    H = exits.holdings(cfg)
    live = {}
    try:  # 證交所即時報價（盤中約 5 秒更新；收盤後就是今天收盤價）
        import datetime as dt
        from morning_check import quotes
        live = quotes([x["id"] for x in data["stocks"]])
        live_t = dt.datetime.now().strftime("%m/%d %H:%M")
    except Exception as e:
        print("即時報價抓取失敗，只用收盤資料：", type(e).__name__)
    pub, priv = [], []
    for s in data["stocks"]:
        t = len(s["c"]) - 1
        if t < 60:
            pub.append("【%s %s】上市不到 3 個月，資料太少，先不分析" % (s["id"], s["name"]))
            priv.append(pub[-1])
            continue
        add_band(s["id"])
        L = [analysis.block(s, analysis.facts(s, t), prof.get(s["id"]))]
        o, z, y = live.get(s["id"], (None, None, None))
        if z or o:
            p_ = z or o
            L.append("・即時價（%s 證交所）：%s%s，開盤 %s%s" % (
                live_t, exits.px(p_), "（%+.2f%%）" % ((p_ / y - 1) * 100) if y else "", exits.px(o) if o else "—",
                "" if z else "（收盤集合競價中，最新價用開盤價）"))
        if "--no-bt" not in sys.argv:  # 買股前 5 年回測（買了抱著、照規則買賣、現在位置、適不適合）
            try:
                import fetch_finmind
                import pretrade
                pretrade.LAST.clear()
                L.append(pretrade.run(s["id"], s["name"], fetch_finmind.get))
            except Exception as e:
                print("5 年回測失敗，略過：", type(e).__name__)
        try:  # 情境機率：歷史上跟現在很像的日子，隔天／20 天怎麼走（2026-11-25 使用者要求判斷要有數字）
            import odds
            L.append(odds.run(dict(s, dates=data["dates"]), None))
        except Exception as e:
            print("情境機率失敗，略過：", type(e).__name__)
        try:  # 急跌警示（2026-12-12 審查：0050 五天跌 10% 以上時，全市場有 38～46% 的股票隔天跌超過 5%，平常只有 6%；上面的情境機率沒把這個算進去）
            etf = next((x for x in data["stocks"] if str(x["id"]) == "0050"), None)
            if etf and len(etf["c"]) > 6:
                r5 = (etf["c"][-1] / etf["c"][-6] - 1) * 100
                if r5 <= -6:
                    L.append("⚠️ 急跌警示：0050 近 5 天跌 %.1f%%。歷史上這種時候全市場%s隔天跌超過 5%%（平常約 6%%）；上面的「隔天跌幾％」機率會偏低，下單量減半、不要追、掛單不要在開盤前。" % (-r5, "約 4 成股票" if r5 <= -10 else "有明顯更多股票"))
        except Exception as e:
            print("急跌警示失敗，略過：", type(e).__name__)
        nl = news_lines(s, 10 if "--deep" in sys.argv else 5)
        if nl:
            L.append("・最近新聞：\n" + "\n".join(nl))
        try:  # 第 3 階段新聞檢查：一票否決＋事件提醒
            L.append(news_check_line(s))
        except Exception as e:
            print("新聞檢查失敗，略過：", type(e).__name__)
        if "--deep" in sys.argv:  # 深入分析：財報趨勢、大事件反應、預約單價位（真實紀錄＋1 萬次模擬）、幾點下單、適合你的做法
            try:
                import deepdive
                L.append(deepdive.run(s, prof.get(s["id"])))
            except Exception as e:
                print("深入分析失敗，略過：", type(e).__name__)
        pub.append("\n".join(L))
        if s["id"] in H:  # 你的持股：加上賣出提醒（只發 Discord）
            lv, act, rs, tips, P = exits.check(s, data["dates"], H[s["id"]], prof.get(s["id"]))
            L.append("・你的持股：%s｜%s｜收盤跌破 %s 停損%s" % (act, "；".join(rs) if rs else "照計畫抱著", exits.px(P["stop"]),
                                                       "，%s 先賣一半" % exits.px(P["t1"]) if P.get("hf") and P["close"] < P["t1"] else ""))
        try:  # 依你的資金買多少＋下單前檢查表（只發 Discord）
            import pretrade
            import sizing
            ck = sizing.checklist(s, len(s["c"]) - 1, analysis.facts(s, len(s["c"]) - 1), prof.get(s["id"]), None, cfg, data,
                                  bt=dict(pretrade.LAST) if pretrade.LAST else None)
            L.extend(ck)
        except Exception as e:
            print("下單前檢查表失敗，略過：", type(e).__name__)
        priv.append("\n".join(L))
    head = "🔍 查個股（%s 收盤資料）" % data["asOf"]
    try:  # 前一晚美股、台指期夜盤、美股期貨、政策新聞（2026-11-25：只看前一天收盤會漏掉隔天開盤的大方向）
        import premarket
        pm, _ = premarket.overview()
        if pm:
            head += "\n\n" + pm.replace("🌙 開盤前觀察", "🌙 大盤氣氛（美股、台指期夜盤）")
    except Exception as e:
        print("美股／夜盤資料失敗，略過：", type(e).__name__)
    tail = "依 FinMind 公開資料與固定規則整理，不是投資建議。"
    pub += us_txt
    priv += us_txt
    text_pub = "\n\n".join([head] + pub + [tail])
    open(os.path.join(DIR, "lookup.txt"), "w", encoding="utf-8").write(text_pub)
    open(os.path.join(DIR, "lookup_full.txt"), "w", encoding="utf-8").write("\n\n".join([head] + priv + [tail]))  # 完整版（存回私人專案給 Claude 讀）
    if DRY:
        print("\n\n".join([head] + priv + [tail]))
        return
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if url:
        import send_report
        send_report.send_discord(url, "\n\n".join([head] + priv + [tail]))
        print("已發到 Discord：%d 檔" % len(priv))
    else:
        print("沒有設定 DISCORD_WEBHOOK_URL，只存成 lookup.txt")


if __name__ == "__main__":
    main()

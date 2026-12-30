"""
daily_run.py - 每日自動報告：抓資料 → 產生 SOP 報告 → 發到 Discord 和 LINE

用法：
  python daily_run.py            # 正常執行（沒開盤的日子會自動跳過，不發送）
  python daily_run.py --dry-run  # 只產生報告，不發送
  python daily_run.py --force    # 沒開盤也照發

設定檔 sop_config.json（可選）：
  universe   要抓的股票代號清單（沒寫就用 fetch_finmind.py 的預設 20 檔）
  state      網頁「每日 SOP」→「複製排程設定」貼上的內容（你的策略、淘汰條件、健檢門檻）
  onlyBuy    true 時報告只列「可買」和「待開盤」
紀錄寫在 logs/ 資料夾。
"""
import datetime as dt
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request

# 2026-11-27 使用者要求「資料沒收齊不下結論」：只用 1.5 年（或 2018 年起）資料驗證的規則先暫停，等 10 年歷史（hist-data）驗證完再決定
PAUSED = {"guard_drop", "dip_nightly", "rocket", "morning_star", "handoff", "cycle"}  # morning_star（跌深晨星）、handoff（斷頭後法人接手）、cycle（循環股大漲訊號）：2026-12-24 七套策略重測後停掉（使用者：「刪3套」；research/strat7_bt.py）；guard_drop：2026-11-28 回測沒比較好維持暫停；dip_nightly（好公司跌深抄底）、rocket（飆股前兆）：2026-12-22 策略總檢討停掉（使用者選「照建議全部改」）；futopt、handoff① 2026-11-28 回測通過恢復（research/full_bt.py）
DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(DIR, "logs")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
os.makedirs(LOG_DIR, exist_ok=True)
LOG = os.path.join(LOG_DIR, "daily_%s.log" % dt.date.today().strftime("%Y%m%d"))


def log(*a):
    line = "[%s] %s" % (dt.datetime.now().strftime("%H:%M:%S"), " ".join(str(x) for x in a))
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(cmd, timeout):
    log("執行：", " ".join(cmd))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, cwd=DIR, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
                       creationflags=NO_WINDOW)  # 背景執行，不跳出命令視窗（視窗被關掉會中斷程式）
    for s in (p.stdout, p.stderr):
        if s.strip():
            log(s.strip()[-3000:])
    if p.returncode != 0:
        raise RuntimeError("%s 失敗（代碼 %s）" % (cmd[1] if len(cmd) > 1 else cmd[0], p.returncode))


def extra_holidays():
    """臨時休市（颱風假等，證交所假日表沒有）：
    1. sop_config.json 的 extra_holidays（手動加，例如 ["2026-10-23"]）
    2. 全市場行情 market_hist.json 裡，平日卻沒有成交資料的日子（自動偵測）"""
    out = set()
    try:
        cfg = json.load(open(os.path.join(DIR, "sop_config.json"), encoding="utf-8"))
        out |= {dt.date.fromisoformat(x) for x in cfg.get("extra_holidays") or []}
    except Exception:
        pass
    try:
        days = sorted(json.load(open(os.path.join(DIR, "market_hist.json"), encoding="utf-8")).get("hist") or {})
        if len(days) >= 2:
            have, d, end = set(days), dt.date.fromisoformat(days[0]), dt.date.fromisoformat(days[-1])
            while d < end:
                if d.weekday() < 5 and d.isoformat() not in have:
                    out.add(d)
                d += dt.timedelta(days=1)
    except Exception:
        pass
    return out


def twse_holidays():
    """證交所休市日（set of date），再加上臨時休市（extra_holidays）；假日表抓不到就只用週末＋臨時休市判斷"""
    return _twse_holidays() | extra_holidays()


# 每年固定的國定假日（股市一定休市；農曆年、清明、端午、中秋與補假仍靠證交所的表）。
# 2026-12-25 行憲紀念日：證交所的表沒列到今年 12/25，早上照舊跑了開盤檢查，所以多這一層保險
FIXED_HOL = [(1, 1), (2, 28), (5, 1), (9, 28), (10, 10), (10, 25), (12, 25)]


def _hol_days(rows):
    """休市表的每一列 → 休市日。「開始交易日」「最後交易日」照常交易，不算休市；
    rows 可以是 openapi 的字典（Name/Date/Description，民國日期）或網站版的清單（日期 YYYY-MM-DD、名稱、說明）"""
    out = set()
    for x in rows:
        if isinstance(x, dict):
            name, desc, d = x.get("Name", ""), x.get("Description", ""), str(x.get("Date", ""))
            d = "%d-%s-%s" % (int(d[:-4]) + 1911, d[-4:-2], d[-2:]) if d.isdigit() and len(d) == 7 else d
        else:
            d, name, desc = str(x[0]), str(x[1]), str(x[2]) if len(x) > 2 else ""
        if "交易日" not in name and ("放假" in desc or "補假" in desc or "無交易" in name):
            try:
                out.add(dt.date.fromisoformat(d))
            except ValueError:
                pass
    return out


def _twse_holidays():
    y = dt.date.today().year
    out = {dt.date(k, m, d) for k in (y - 1, y, y + 1) for m, d in FIXED_HOL}
    for url in ("https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule",
                "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
                j = json.loads(r.read().decode("utf-8-sig"))
            got = _hol_days(j if isinstance(j, list) else j.get("data") or [])
            log("證交所休市表：%d 天（%s～%s）" % (len(got), min(got) if got else "-", max(got) if got else "-"))
            out |= got
        except Exception as e:
            log("查證交所休市日失敗，改用固定假日與週末判斷：", e)
    return out


STATE = os.path.join(DIR, "sent_state.json")  # 記錄當天是否已發送（雲端會存回專案，避免重複發送）


def report_day():
    """晚上的報告屬於哪一天：GitHub 排程常延遲，21:07 的排程可能過午夜才跑，
    中午以前執行一律算前一天晚上的那一份（避免週六晚上的排程拖到週日凌晨，誤以為「明天開盤」而發送）。"""
    now = dt.datetime.now()
    return now.date() - dt.timedelta(days=1) if now.hour < 12 else now.date()


def sent_today(kind, day=None):
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f).get(kind) == (day or dt.date.today()).isoformat()
    except (OSError, ValueError):
        return False


def mark_sent(kind, day=None):
    try:
        with open(STATE, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    st[kind] = (day or dt.date.today()).isoformat()
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f)


def is_trading(d, hol):
    return d.weekday() < 5 and d not in hol


def main():
    dry, force = "--dry-run" in sys.argv, "--force" in sys.argv
    cfg_path = os.path.join(DIR, "sop_config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8")) if os.path.exists(cfg_path) else {}
    ids = [str(x) for x in (cfg.get("universe") or [])]
    # 一定要抓：0050（大盤替身：大跌撿好股、國安基金、正2、偏弱判斷都靠它）＋國安基金護盤股
    # （2026-11-12 0050 被全市場成交量排名擠出名單，那晚這幾段全部沒出來）
    ids = list(dict.fromkeys(["0050", "00631L", "00632R", "2330", "2317", "2308", "2382", "2454"] + ids))  # 正2、反1：報告和盤中通知要寫價位
    if cfg.get("state") and cfg["state"].get("watch"):
        ids += [x for x in cfg["state"]["watch"] if x not in ids]
    oc = cfg.get("orders") or {}
    olist = list((oc.get("list") if isinstance(oc, dict) else oc) or []) + list((cfg.get("state") or {}).get("orders") or [])
    ids += list(dict.fromkeys(str(o["id"]) for o in olist if str(o["id"]) not in ids))  # 模擬下單的股票一定要抓
    try:  # 2026-12-20 晚報「可買」改用營收獲利訊號 F：前一晚 22:10 全市場 F 名單（ftrack-data 分支）一起抓，名單才不會只剩清單內的
        import fpick
        fx = [x for x in fpick.extra_ids(os.path.join(DIR, "ftrack_prev.json")) if x not in ids]
        ids += fx
        log("前一晚營收獲利訊號名單另外加抓 %d 檔" % len(fx))
    except Exception as e:
        log("前一晚營收獲利訊號名單讀取失敗，略過：", e)
    py = sys.executable.replace("pythonw.exe", "python.exe")  # 子程式用一般 python（在背景、不開視窗）
    try:
        rday = report_day()
        if sent_today("daily", rday) and not force:
            log("今天的報告已經發送過，不重複發送。")
            return
        # 規則：明天有開盤才發；資料用最後一個交易日（今天休市就往前找）
        hol = twse_holidays()
        today = rday  # 報告所屬的那天（過午夜才跑的算前一天）
        tomorrow = today + dt.timedelta(days=1)
        if not is_trading(tomorrow, hol) and not force:
            log("明天（%s）沒有開盤，今晚不發送。" % tomorrow)
            return
        last = today
        while not is_trading(last, hol):
            last -= dt.timedelta(days=1)
        expect = last.isoformat()
        log("今天：", today, "明天開盤；報告基準日（最後收盤日）：", expect)
        try:  # 全市場粗篩（上市、上櫃、ETF）：把符合條件、但不在清單裡的也一起抓；失敗就只用原本清單
            import market_scan
            extra = market_scan.run(skip=ids)
            ids = ids + extra
            log("全市場粗篩另外加抓 %d 檔，今天共抓 %d 檔" % (len(extra), len(ids)))
        except Exception as e:
            log("全市場粗篩失敗（照原本清單跑）：", e)
        for attempt in range(3):
            cache = next((p for p in ("data_prev.json", "data.json") if os.path.exists(os.path.join(DIR, p))), None)
            run([py, "fetch_finmind.py"] + ids + ["--lite"] + (["--cache", cache] if cache else []), timeout=14400)  # 清單＋全市場粗篩約 270 檔：只抓選股需要的資料（個股 6 次、ETF 3 次請求），避免超過 FinMind 額度
            with open(os.path.join(DIR, "data.json"), encoding="utf-8") as f:
                as_of = json.load(f).get("asOf")
            log("FinMind 資料日：", as_of)
            if as_of >= expect or force:
                break
            if attempt < 2:
                log("FinMind 還沒更新到 %s，30 分鐘後重試" % expect)
                time.sleep(1800)
        else:
            raise RuntimeError("FinMind 仍沒有 %s 的資料" % expect)
        try:  # 提早到晚上 8 點跑：看最後一天的法人、融資資料齊不齊（不齊的隔晚會自動補）
            with open(os.path.join(DIR, "data.json"), encoding="utf-8") as f:
                st = [x for x in json.load(f)["stocks"] if not x["id"].startswith("00")]
            n_fi = sum(1 for x in st if (x.get("fi") or [0])[-1])
            n_mg = sum(1 for x in st if (x.get("mg") or [None])[-1] is not None)
            log("最後一天資料齊全度：法人 %d／%d 檔、融資 %d／%d 檔" % (n_fi, len(st), n_mg, len(st)))
        except Exception as e:
            log("資料齊全度檢查失敗，略過：", e)
        try:  # 國際新聞（Google 新聞，不佔 FinMind 額度）；失敗不影響報告
            gap = (today - last).days  # 週日晚上是 2（週五收盤到週日），連假更多
            run([py, "fetch_finmind.py", "--macro", "--news-days", str(max(3, gap + 1))], timeout=600)
        except Exception as e:
            log("國際新聞抓取失敗，略過：", e)
        try:  # 集保大戶持股（每週，集保開放資料）：存進歷史、填進 data.json；失敗不影響報告
            import tdcc
            try:
                tdcc.update()
            except Exception as e:
                log("集保最新一週抓取失敗，用已有的歷史：", e)
            tdcc.merge(os.path.join(DIR, "data.json"))
        except Exception as e:
            log("集保大戶資料失敗，略過：", e)
        try:  # 內部人申報（事前申報轉讓、董監持股）：存進歷史、填進 data.json；失敗不影響報告
            import insider
            try:
                insider.update()
            except Exception as e:
                log("內部人申報抓取失敗，用已有的歷史：", e)
            insider.merge(os.path.join(DIR, "data.json"))
        except Exception as e:
            log("內部人申報資料失敗，略過：", e)
        try:  # 財報健檢（現金流量、負債比；fin_health.yml 每季更新、存在 fin-data 分支）
            import fin_health
            log("財報健檢資料：%d 檔" % fin_health.merge(os.path.join(DIR, "data.json")))
            log("股利公告：%d 檔" % fin_health.merge_div(os.path.join(DIR, "data.json")))
        except Exception as e:
            log("財報健檢資料失敗，略過：", e)
        run(["node", "daily_report.js", "data.json", "sop_config.json"], timeout=900)
        ld0 = lambda n, d=None: json.load(open(os.path.join(DIR, n), encoding="utf-8")) if os.path.exists(os.path.join(DIR, n)) else d
        try:  # 2026-12-20 使用者決定：晚報「可買」改用營收獲利訊號 F（舊策略已在 sop_config.json 的 skip 停掉）
            import fpick
            pp = os.path.join(DIR, "sop_plan.json")
            if os.path.exists(pp):
                P = json.load(open(pp, encoding="utf-8"))
                info = fpick.apply(P, ld0("data.json"))
                json.dump(P, open(pp, "w", encoding="utf-8"), ensure_ascii=False)
                log("營收獲利訊號 F：%d 檔（%s）；排除處置／注意股 %d 檔%s" % (info["n"], info["flag"], len(info["dropped"]),
                    "；風險名單沒抓到：" + "、".join(info["miss"]) if info["miss"] else ""))
        except Exception as e:
            log("營收獲利訊號名單失敗，略過（照網頁名單）：", e)
        try:  # 大盤偏弱（國際風險高或 0050 跌破季線）時，只因量價突破入選的改成先觀望
            import analysis
            pp = os.path.join(DIR, "sop_plan.json")
            if os.path.exists(pp):
                P = json.load(open(pp, encoding="utf-8"))
                weak = analysis.market_weak(P)
                dj = json.load(open(os.path.join(DIR, "data.json"), encoding="utf-8"))
                n = analysis.guard_breakout(P, weak, dj)  # 只因跌破季線偏弱時，權值股（市值前 50）照常推薦
                nc = analysis.guard_cycle(P, dj)  # 循環股在平均高點附近
                nd, r5 = (0, analysis.drop5(dj)) if "guard_drop" in PAUSED else analysis.guard_drop(P, dj)  # 大盤急跌中（0050 5 天跌 3% 以上）：全部等止穩（暫停中）
                nm = analysis.guard_ma20(P, dj)  # 0050 在月線下：部位減半（2026-12-20 使用者決定；原本 12-02 起是全部先觀望）
                npz = 0  # 自動暫停規則 2026-12-22 拿掉（使用者選「照建議全部改」；2026-12-18 研究：最近勝率差就暫停反而更差）
                nl = analysis.limit_ok(P, dj)  # 「可買」只留前 8 檔（2026-12-04 使用者同意；2026-12-20 起依近 60 天波動由低到高）
                ne = analysis.apply_exit(P)  # 停損 −12%、漲 10% 先賣一半（2026-12-04 使用者同意）
                ncore = analysis.guard_core(P)  # 2026-12-22：晚報改 0050 為主，F 可買改成參考名單
                log("0050 為主：F 可買改參考名單 %d 檔" % ncore)
                json.dump(P, open(pp, "w", encoding="utf-8"), ensure_ascii=False)
                log("大盤：%s；追強勢（量價突破／穩健動能）改先觀望 %d 檔（權值股照常）；循環股在高檔改先觀望 %d 檔；0050 5 天 %s，急跌改先觀望 %d 檔；0050 在月線下部位減半 %d 檔；停損 −12%%、漲 10%% 先賣一半 改 %d 檔；自動暫停策略改觀望 %d 檔；可買只留前 8 檔、其餘改觀望 %d 檔" % (
                    weak or "不弱", n, nc, "%+.1f%%" % (r5 * 100) if r5 is not None else "—", nd, nm, ne, npz, nl))
                if P.get("fsig"):  # report_discord.txt 的名單段落換成 F（網頁產生的是網頁版本的篩選結果）
                    rp = os.path.join(DIR, "report_discord.txt")
                    old = open(rp, encoding="utf-8").read() if os.path.exists(rp) else ""
                    head = old.split("\n策略：")[0].strip() if "\n策略：" in old else ""
                    head = head or "📈 條件選股室｜%s 收盤｜國際風險：%s" % (P.get("date") or dj.get("asOf", ""), P.get("risk", "—"))
                    open(rp, "w", encoding="utf-8").write((head + "\n\n" if head else "") + analysis.CORE_NOTE + "\n\n" + fpick.text(P) + "\n\n依固定規則計算的參考價位，不是投資建議。")
        except Exception as e:
            log("大盤偏弱檢查失敗，略過：", e)
        PRIV = "report_line_private.txt"  # 只給自己（發 Discord，不佔 LINE 額度）：持股、買賣紀錄；群發的 report_line.txt 不放持股
        open(os.path.join(DIR, PRIV), "w", encoding="utf-8").close()

        def add(names, text, front=False):
            for name in names:
                p = os.path.join(DIR, name)
                old = open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""
                with open(p, "w", encoding="utf-8") as f:
                    f.write((text + ("\n\n━━━━━━━━━━\n\n" + old if old else "")) if front else ((old + "\n\n━━━━━━━━━━\n\n" if old else "") + text))

        ld = lambda n, d=None: json.load(open(os.path.join(DIR, n), encoding="utf-8")) if os.path.exists(os.path.join(DIR, n)) else d
        try:  # 選舉日前後 10 天提醒（2026-12-02 使用者同意）
            import election
            etext = election.note()
            if etext:
                add(["report_discord.txt"], etext)
                log("選舉提醒已加入報告")
        except Exception as e:
            log("選舉提醒失敗，略過：", e)
        try:  # 重點個股解析：業務、上下游、為何可能上漲、循環股與否、目標價（接在名單後面）
            import analysis
            data, plan, prof = ld("data.json"), ld("sop_plan.json", {}), ld("stock_profiles.json", {})
            atext = analysis.build(data, cfg, plan, prof)  # Discord：持股＋名單前幾檔
            if atext:
                add(["report_discord.txt"], atext)
            log("重點個股解析已加入報告")
        except Exception as e:
            log("重點個股解析失敗，略過：", e)
        hold_imgs = []
        try:  # 持股賣出提醒：已實際買進的股票該不該賣、為什麼（放在最前面）；sell_plan.json 給隔天開盤檢查用
            import exits
            xtext, xplan = exits.build(ld("data.json"), cfg, ld("stock_profiles.json", {}))
            with open(os.path.join(DIR, "sell_plan.json"), "w", encoding="utf-8") as f:
                json.dump(xplan or {"date": None, "holds": []}, f, ensure_ascii=False, indent=1)
            if xtext:
                add(["report_discord.txt", PRIV], xtext, front=True)
                log("持股賣出提醒已加入報告（只給自己）")
            try:  # 持股走勢圖：只附在發給自己的 Discord 訊息，不進 LINE
                import hold_img
                hold_imgs = hold_img.build(xplan, ld("data.json"))
                if hold_imgs:
                    log("持股走勢圖 %d 張（只給自己）" % len(hold_imgs))
            except Exception as e:
                log("持股走勢圖失敗，略過：", e)
        except Exception as e:
            log("持股賣出提醒失敗，略過：", e)
        try:  # 持股相關新聞（公司＋原料，例如華新看銅、鎳、不銹鋼）整理，附利多／利空（只給自己）
            import alert
            ntext = alert.digest(cfg, ld("stock_profiles.json", {}), ld("sell_plan.json", {}))
            if ntext:
                add(["report_discord.txt", PRIV], ntext)
                log("持股相關新聞已加入報告（只給自己）")
        except Exception as e:
            log("持股相關新聞失敗，略過：", type(e).__name__)
        try:  # 模擬下單（daily_report.js 產生）：有沒有成交、今天賺多少（只給自己）
            op = os.path.join(DIR, "report_orders.txt")
            otext = open(op, encoding="utf-8").read().strip() if os.path.exists(op) else ""
            if otext:
                add(["report_discord.txt", PRIV], otext)
                log("模擬下單已加入報告（只給自己）")
        except Exception as e:
            log("模擬下單計算失敗，略過：", e)
        try:  # 模擬交易復盤：每筆模擬單的表現、進場檢討、理由還在嗎、計畫執行、學到什麼（只給自己）
            import journal
            jtext = journal.daily_review(ld("data.json"), cfg, ld("stock_profiles.json", {}))
            if jtext:
                add(["report_discord.txt", PRIV], jtext)
                open(os.path.join(DIR, "journal_latest.txt"), "w", encoding="utf-8").write(jtext)  # 存回私人專案給 Claude 讀
                log("模擬交易復盤已加入報告（只給自己）")
        except Exception as e:
            log("模擬交易復盤失敗，略過：", e)
        try:  # 推薦準確度：每晚「可買」的每一檔自動模擬下單，算勝率、平均報酬（2026-12-02 使用者要的；只給自己，存私人專案 auto_sim.json）
            import autosim
            na, atext = autosim.nightly(ld("sop_plan.json", {}), ld("data.json"))
            if atext:
                add(["report_discord.txt", PRIV], atext)
                log("推薦準確度已加入報告（只給自己），今晚新增 %d 筆" % na)
        except Exception as e:
            log("推薦準確度失敗，略過：", e)
        try:  # 美股：持股、跌深配息候選、依預算買幾股（只給自己；Yahoo Finance，不佔 FinMind 額度）
            if cfg.get("us"):
                import us
                utext = us.report(cfg)
                add(["report_discord.txt", PRIV], utext)
                open(os.path.join(DIR, "us_latest.txt"), "w", encoding="utf-8").write(utext)  # 存回私人專案給 Claude 讀
                log("美股段落已加入報告（只給自己）")
        except Exception as e:
            log("美股段落失敗，略過：", e)
        try:  # 潛力成長股：財報挑名單（存 growth_pool.json，私人專案同步）→ VCP／短線買訊／網球型態抓買點 → 季線／ATR 抓賣點
            import growth
            gtext, _ = growth.nightly(ld("data.json"), ld("stock_profiles.json", {}))
            if gtext:
                add(["report_discord.txt"], gtext)
                log("潛力成長股追蹤已加入報告")
        except Exception as e:
            log("潛力成長股追蹤失敗，略過：", e)
        try:  # 大跌撿好股（3-3-4 分批）：0050 五日跌 6% 以上後 30 個交易日內才出現
            import crash
            reg = crash.regime()  # 系統性衰退判斷（美股 200 日線＋美債殖利率），兩段共用
            log("系統性衰退判斷：", {True: "⚠️ 有警訊", False: "暫時性大跌", None: "抓不到資料"}[reg[0]], reg[1])
            ctext = crash.nightly(ld("data.json"), reg)
            if ctext:
                add(["report_discord.txt", "report_line.txt"], ctext)
                log("大跌撿好股已加入報告")
            try:  # 月結算提醒：外資台指期淨空單 7 萬口以上、結算前 3 個交易日內
                stext = crash.settle_line(ld("data.json")["dates"][-1])
                if stext:
                    add(["report_discord.txt", "report_line.txt"], stext)
                    log("月結算提醒已加入報告")
            except Exception as e:
                log("月結算提醒失敗，略過：", e)
            try:  # 期貨籌碼燈號（外資台指期 5 天加減碼、選擇權 P/C 比；大盤資訊，可發 LINE；2026-11-26 使用者同意）
                import futopt
                fotext = "" if "futopt" in PAUSED else futopt.line(ld("data.json"))
                if fotext:
                    add(["report_discord.txt", "report_line.txt"], fotext)
                    log("期貨籌碼燈號：", fotext.split("\n")[0][:60])
            except Exception as e:
                log("期貨籌碼燈號失敗，略過：", e)
            try:  # 台幣由貶轉升提醒（大盤資訊，可發 LINE；回測 20 次之後 120 天大盤平均 +11%）
                import fx
                ftext = fx.line()
                if ftext:
                    add(["report_discord.txt", "report_line.txt"], ftext)
                    log("台幣提醒：", ftext[:60])
            except Exception as e:
                log("台幣提醒失敗，略過：", e)
            try:  # 盤中提醒用的 0050 價位（國安基金買點、年線、正2 能不能買）存進開盤檢查名單
                pp = os.path.join(DIR, "sop_plan.json")
                if os.path.exists(pp):
                    P2 = json.load(open(pp, encoding="utf-8"))
                    P2["levels"] = crash.intraday_levels(ld("data.json"), reg)
                    json.dump(P2, open(pp, "w", encoding="utf-8"), ensure_ascii=False)
                    log("盤中價位：", P2["levels"])
            except Exception as e:
                log("盤中價位計算失敗，略過：", e)
            ltext = crash.lev_line(ld("data.json"), reg)  # 0050 正2 能不能買（反1 不建議）
            if ltext:
                add(["report_discord.txt", "report_line.txt"], ltext)
            dtext = "" if "dip_nightly" in PAUSED else crash.dip_nightly(ld("data.json"), reg)  # 2026-12-22 停掉（10 年回測簡化版勝率 56%、每筆 −0.4%）
            if dtext:
                add(["report_discord.txt", "report_line.txt"], dtext)
                log("好公司跌深抄底已加入報告")
            drtext = crash.deep_rebound(ld("data.json"), reg)  # 大跌時的跌深反彈（站回 5 日線才買；2026-11-21 使用者同意）
            if drtext:
                add(["report_discord.txt", "report_line.txt"], drtext)
            try:  # 急跌日弱勢股抄底（2026-12-11 使用者說先小額試用、不好就刪）
                wdtext = "" if "weak_dip" in PAUSED else crash.weak_dip(ld("data.json"), reg)
                if wdtext:
                    add(["report_discord.txt", "report_line.txt"], wdtext)
                    log("急跌日弱勢股抄底已加入報告：", wdtext.split("\n")[0][:60])
            except Exception as e:
                log("急跌日弱勢股抄底失敗，略過：", e)
            try:  # 跌深晨星（大盤在月線下才有效；2026-12-11 使用者同意先加、算算看、不好就刪）
                mstext = "" if "morning_star" in PAUSED else crash.morning_star(ld("data.json"), reg)
                if mstext:  # 2026-12-22 策略總檢討：每筆不錯（69%、+3.9%）但訊號少，平常抱 0050 再加它反而拉低總報酬，改成參考
                    mstext = "（參考）" + mstext
                    add(["report_discord.txt", "report_line.txt"], mstext)
                    log("跌深晨星已加入報告：", mstext.split("\n")[0][:60])
            except Exception as e:
                log("跌深晨星失敗，略過：", e)
            try:  # 斷頭後法人接手、反彈日先站回前高（2026-11-26 使用者同意；市場資訊，可發 LINE）
                hotext = "" if "handoff" in PAUSED else crash.handoff(ld("data.json"))
                if hotext:
                    add(["report_discord.txt", "report_line.txt"], hotext)
                    log("斷頭後法人接手名單已加入報告")
            except Exception as e:
                hotext = ""
                log("斷頭後法人接手名單失敗，略過：", e)
                log("跌深反彈已加入報告")
        except Exception as e:
            log("大跌撿好股／跌深抄底失敗，略過：", e)
        try:  # 加碼計畫監控：等低點、看起漲訊號再加碼（只給自己）
            import addwatch
            atext = addwatch.nightly(ld("data.json"), cfg, ld("stock_profiles.json", {}))
            if atext:
                add(["report_discord.txt", PRIV], atext)
                log("加碼計畫監控已加入報告（只給自己）")
        except Exception as e:
            log("加碼計畫監控失敗，略過：", e)
        try:  # 自選觀察：走勢、法人、營收、近 3 天新聞（只給自己）
            import watch
            wids = [str(x) for x in ((cfg.get("state") or {}).get("watch") or [])]
            if wids:
                import fetch_finmind
                fetch_finmind.load_env()
                fetch_finmind.TOKEN = os.environ.get("FINMIND_TOKEN") or os.environ.get("TSL_FINMIND_TOKEN", "")
                wtx = watch.build(ld("data.json"), wids, ld("stock_profiles.json", {}), fetch_finmind.get,
                                  plan_rows={r["id"]: r for r in ld("sop_plan.json", {}).get("rows", [])})
                if wtx:
                    add(["report_discord.txt", PRIV], wtx)
                    log("自選觀察已加入報告（只給自己）")
        except Exception as e:
            log("自選觀察失敗，略過：", e)
        cycle = ""
        try:  # 循環股谷底轉強（復盤學到的規則）；每檔附建議
            import review
            cycle = "" if "cycle" in PAUSED else review.cycle_alerts(ld("data.json"), ld("stock_profiles.json", {}))  # 2026-12-24 停掉（重測勝率 37%、搭 0050 年化 +5.2%）
            if cycle:
                add(["report_discord.txt"], cycle)
                log("循環股谷底轉強提醒已加入報告")
        except Exception as e:
            log("循環股谷底轉強掃描失敗，略過：", e)
        try:  # 早上檢查網頁（2026-12-23 使用者要求）：今晚各段落列出的股票存進開盤檢查名單，早上用開盤價判斷並附策略條件與買賣點
            import sys as _sys
            ex = list(getattr(_sys.modules.get("crash"), "PICKS", []) or []) + list(getattr(_sys.modules.get("review"), "PICKS", []) or [])
            pp = os.path.join(DIR, "sop_plan.json")
            if os.path.exists(pp):
                P2 = json.load(open(pp, encoding="utf-8"))
                P2["extra"] = ex
                json.dump(P2, open(pp, "w", encoding="utf-8"), ensure_ascii=False)
                log("早上檢查網頁用的其他策略名單：%d 檔" % len(ex))
        except Exception as e:
            log("其他策略名單存檔失敗，略過：", e)
        try:  # 飆股前兆（2026-10 研究：長紅 K＋營收創新高／投信連買）；2026-12-22 策略總檢討停掉（10 年回測勝率 45%）
            import rocket
            rk = "" if "rocket" in PAUSED else rocket.scan(ld("data.json"), ld("stock_profiles.json", {}))
            if rk:
                add(["report_discord.txt"], rk)
                log("飆股前兆已加入報告")
        except Exception as e:
            log("飆股前兆掃描失敗，略過：", e)
        if (today - last).days >= 2:  # 每週復盤（週日或連假最後一天晚上）：檢討每筆買賣，賺的賠的都記到 lessons.json
            try:
                import review
                rtext, les = review.review_trades(ld("data.json"), cfg, ld("stock_profiles.json", {}))
                if rtext:
                    add(["report_discord.txt", PRIV], rtext)
                    new = review.save_lessons(les)
                    log("每週復盤已加入報告，新增 %d 條教訓" % len(new))
            except Exception as e:
                log("每週復盤失敗，略過：", e)
        try:  # 依你的資金：今晚可買的股票各買多少（只給自己）
            import analysis
            import sizing
            P = ld("sop_plan.json", {})
            stx = sizing.nightly(ld("data.json"), cfg, P.get("rows", []), ld("stock_profiles.json", {}), weak=analysis.market_weak(P))
            if stx:
                add(["report_discord.txt", PRIV], stx)
                log("依資金買多少已加入報告（只給自己）")
        except Exception as e:
            log("依資金買多少失敗，略過：", e)
        if os.path.getsize(os.path.join(DIR, PRIV)):
            add([PRIV], "🔒 只給你：持股與買賣（%s 收盤）" % expect, front=True)
        if (today - last).days >= 2:  # 週日或連假最後一天晚上：整合休市期間的國際新聞與名單個股新聞
            try:
                import fetch_finmind
                import weekend
                fetch_finmind.load_env()
                fetch_finmind.TOKEN = os.environ.get("FINMIND_TOKEN") or os.environ.get("TSL_FINMIND_TOKEN", "")
                wtext = weekend.build(last, today, fetch_finmind.get)
                add(["report_discord.txt"], wtext)
                log("週末綜合已加入報告")
            except Exception as e:
                log("週末綜合失敗，略過：", e)
        web_ok = False
        try:  # 2026-12-30 使用者要求：Discord 的報告也改成網頁（含持股，只存私人專案；公開的執行紀錄不印內容）
            import myweb
            n_sec = myweb.evening(ld("data.json"), ld("sell_plan.json", {}), rday, expect)
            web_ok = n_sec > 0 and myweb.on()
            log("我的戰情室網頁資料：%d 段；Discord %s" % (n_sec, "改發網頁連結（網頁更新後才發）" if web_ok else "照舊發文字"))
        except Exception as e:
            log("我的戰情室網頁資料產生失敗，Discord 照舊發文字：", type(e).__name__)
        try:  # 精簡版：LINE 群發與 Discord 本文都用這份（一檔一行、每檔有建議）；完整版當 Discord 附檔
            import brief
            btext = brief.build(ld("sop_plan.json", {}), ld("data.json"), ld("stock_profiles.json", {}), cycle)
            if (today - last).days >= 2 and "wtext" in locals():  # 週末只放國際新聞重點，個股新聞在附檔
                btext += "\n\n" + "\n".join(wtext.split("名單個股新聞")[0].strip().splitlines()[:12])
            with open(os.path.join(DIR, "report_line.txt"), "w", encoding="utf-8") as f:
                f.write(btext)
            log("精簡版報告 %d 字（完整版 %d 字當附檔）" % (len(btext), os.path.getsize(os.path.join(DIR, "report_discord.txt"))))
        except Exception as e:
            log("精簡版產生失敗，用完整版：", e)
        if dry:
            log("--dry-run：只產生報告，不發送。報告在 report_discord.txt、report_line.txt")
            return
        size = lambda n: os.path.getsize(os.path.join(DIR, n)) if os.path.exists(os.path.join(DIR, n)) else 0
        if not size("report_line.txt") and not size("report_line_private.txt"):
            log("今天所有策略都沒有選出股票、也沒有持股，不發送。")
            return
        att, imgs = ["report_discord.txt"], []
        try:  # 完整版做成 Word 檔：你的完整版（含持股）＋家人的分享版（不含持股）；Discord 改看網頁後就不用做
            if web_ok:
                raise InterruptedError("Discord 改看網頁，不做 Word")
            import fullreport
            att = [os.path.relpath(fullreport.main(True), DIR), os.path.relpath(fullreport.main(False), DIR)]
            log("Word 檔：", "、".join(att))
        except InterruptedError as e:
            log(str(e))
        except Exception as e:
            log("Word 檔產生失敗，改附文字檔：", e)
        try:  # 推薦總表＋前幾檔「為什麼可以買」詳細原因，畫成四張圖（LINE 直接看，不用開檔案）
            import detail_img
            P = ld("sop_plan.json", {})
            allh = [r for r in P.get("rows", []) if r.get("state") == "hold"]
            drop_h = [r for r in allh if str(r.get("hold_why", "")).startswith("大盤急跌")]
            hold = [r for r in allh if not str(r.get("hold_why", "")).startswith(("循環股", "大盤急跌", "參考名單"))]
            ref_h = [r for r in allh if str(r.get("hold_why", "")).startswith("參考名單")]
            cyc_h = [r for r in allh if str(r.get("hold_why", "")).startswith("循環股")]
            import fpick
            notes = ["先觀望（%s）：%s" % (why, "、".join(names)) for why, names in fpick.group_hold(hold)]
            if P.get("half"):  # 0050 在月線下：部位減半（2026-12-20 使用者決定）
                notes.insert(0, P["half"])
            if (P.get("fsig") or {}).get("mood"):
                notes.insert(0, "營收獲利訊號（F）：" + P["fsig"]["mood"][2:])
            if ref_h:  # 2026-12-22：F 改成參考名單
                notes.insert(0, "營收獲利訊號 F 參考名單（不建議用主要資金）：" + "、".join(r["name"] for r in ref_h[:12]))
            if P.get("core"):
                notes.insert(0, P["core"])
            if drop_h:
                notes.insert(0, "%s：今晚名單 %d 檔都先不買（%s）" % (drop_h[0]["hold_why"], len(drop_h), "、".join(r["name"] for r in drop_h[:12])))
            if cyc_h:
                notes.append("循環股在高檔先觀望（已到近 5 年平均高點附近）：%s" % "、".join(r["name"] for r in cyc_h[:12]))
            # 國安基金買點、0050 正2：什麼時候買、多少錢（2026-11-13 使用者要 LINE 也看得到）
            buy_now = [x.strip() for t_ in (locals().get("ctext") or "", locals().get("ltext") or "") for x in t_.split("\n")
                       if x.strip().startswith(("⏳", "🟢", "🟠", "🟡", "🔴", "👉", "📊")) and "歷史 9 次" not in x]
            notes = [x.split("（歷史")[0] for x in buy_now] + notes
            rtx = [x.strip() for x in (locals().get("drtext") or "").split("\n") if x.strip()]
            if rtx:  # 跌深反彈：標題＋今天站回 5 日線的（🟢）＋最多 3 檔還在等的（⏳），市場資訊可發 LINE
                notes = [rtx[0]] + [x for x in rtx if x.startswith("・🟢")][:5] + [x for x in rtx if x.startswith("・⏳")][:3] + notes
            fox = [x.strip() for x in (locals().get("fotext") or "").split("\n") if x.strip()]
            if fox:  # 期貨籌碼燈號：標題＋急跌時的提醒（👉／⏳）
                notes = [fox[0].split("｜")[0] + "｜" + fox[1].lstrip("・")] + [x.lstrip("・") for x in fox[2:]] + notes
            hox = [x.strip() for x in (locals().get("hotext") or "").split("\n") if x.strip()]
            if hox:  # 斷頭後法人接手、反彈日先站回前高：標題＋前 3 檔
                notes = [x for x in hox if x.startswith(("🔄", "🚀"))] + [x for x in hox if x.startswith("・🟢")][:3] + notes
            ftx = locals().get("ftext") or ""
            if ftx:  # 台幣：有訊號放最前面，沒訊號放後面
                notes = ([ftx] + notes) if "訊號 " in ftx and "出現" in ftx else (notes + [ftx.split("（過去")[0]])
            notes += detail_img.cycle_notes(cycle)  # 循環股谷底轉強：手機版只留每檔買賣價位（產業原因在 Word／Discord）
            macro = [m.get("title", "") for m in (ld("data.json", {}).get("macro") or [])[:5] if m.get("title")]
            if macro:
                notes += ["國際新聞：" + "；".join(macro)]
            imgs = [os.path.relpath(x, DIR) for x in detail_img.build(P, ld("data.json"), ld("stock_profiles.json", {}), notes=notes)]
            log("推薦圖卡：", "、".join(imgs))
            try:  # 晚報網頁版資料（2026-12-22）：和 LINE 圖卡同一份內容（只有選股與行情，沒有持股資金），存進 site-data 給網頁讀
                import report_web
                rw = report_web.build(P, ld("data.json"), ld("stock_profiles.json", {}), notes=notes)
                if rw:
                    rw["line_for"] = str(rday)  # 晚報有發送的那晚才有；LINE 按鈕等網頁發佈完才由 line_button.yml 發（2026-12-25）
                    _rj = os.path.join(DIR, "report.json")  # 先寫暫存檔再換名：序列化失敗時不會留下寫到一半的 report.json（2026-12-24 line_for 是日期物件造成截斷）
                    json.dump(rw, open(_rj + ".tmp", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                    os.replace(_rj + ".tmp", _rj)
                    log("晚報網頁資料：%d 檔" % len(rw["items"]))
            except Exception as e2:
                log("晚報網頁資料產生失敗，不影響發送：", e2)
        except Exception as e:
            log("推薦圖卡產生失敗，改用總表圖片：", e)
            try:
                import table_img
                R = json.load(open(os.path.join(DIR, "report_full_share.json"), encoding="utf-8"))
                imgs = [os.path.relpath(x, DIR) for x in table_img.build(R["summary"], R["date"], R["risk"])]
            except Exception as e2:
                log("總表圖片也失敗，略過：", e2)
        lp = os.path.join(DIR, "discord_files.json")
        if os.path.exists(lp):
            os.remove(lp)
        cmd = [py, "send_report.py", "report_line.txt", "--discord-only"]
        for a in att + imgs:
            cmd += ["--attach", a]
        web_ok = web_ok and os.path.exists(os.path.join(DIR, "report.json"))  # 晚報網頁資料沒產生就不會有連結，照舊發文字
        try:
            if not web_ok:
                run(cmd, timeout=180)  # Discord：本文精簡版＋Word 與總表圖片附檔（同時取得檔案網址給 LINE 用）
        except Exception as e:  # Discord 失敗不影響 LINE
            log("Discord 發送失敗：", e)
        ex_pub = ex_priv = None
        try:  # LINE 不能傳檔案：推薦總表與原因放圖片、Word 放「打開完整報告」按鈕（檔案在 Discord，約 24 小時內有效）
            links = json.load(open(lp, encoding="utf-8")) if os.path.exists(lp) else {}
            fboard = ""  # F 訊號戰情室網址：使用者在 Claude 分享選單打開「有連結的人可檢視」後，把網址存進 fboard_share.txt 才會出現在 LINE 按鈕（2026-12-18）
            try:
                fboard = open(os.path.join(DIR, "fboard_share.txt"), encoding="utf-8").read().strip()
            except OSError:
                pass

            def button(url, title, label="打開完整報告", note="全部股票的詳細說明與買賣建議（Word 檔，24 小時內有效，記得存到手機）", with_f=False):
                if len(url) > 1000:
                    return None
                return {"type": "flex", "altText": title, "contents": {"type": "bubble",
                        "body": {"type": "box", "layout": "vertical", "contents": [
                            {"type": "text", "text": title, "weight": "bold", "size": "md", "wrap": True},
                            {"type": "text", "text": note, "size": "sm", "color": "#666666", "wrap": True}]},
                        "footer": {"type": "box", "layout": "vertical", "spacing": "sm", "contents": [
                            {"type": "button", "style": "primary", "color": "#0D6C7B", "action": {"type": "uri", "label": label, "uri": url}}] +
                            ([{"type": "button", "style": "secondary", "action": {"type": "uri", "label": "F 訊號戰情室（每晚更新）", "uri": fboard}}] if with_f and fboard.startswith("https://") else [])}}}
            pics = [{"type": "image", "originalContentUrl": links[os.path.basename(x)], "previewImageUrl": links[os.path.basename(x)]}
                    for x in imgs if os.path.basename(x) in links][:4]
            pub = next((u for n, u in links.items() if "分享版" in n and n.endswith(".docx")), None)
            mine = next((u for n, u in links.items() if n.endswith(".docx") and "分享版" not in n), None)
            ex_pub = pics + [b for b in [pub and button(pub, "📄 完整報告（%s）" % expect, with_f=True)] if b]
            if fboard.startswith("https://"):  # 2026-12-22 使用者要求：LINE 只發按鈕（不發圖、不發文字），報告改看網頁
                base = fboard.split("#")[0]
                rows = [{"type": "button", "style": "primary", "color": "#0D6C7B", "action": {"type": "uri", "label": "打開今晚報告（%s）" % expect, "uri": base + "#report"}},
                        {"type": "button", "style": "secondary", "action": {"type": "uri", "label": "F 訊號名單", "uri": base + "#f"}}]
                if pub and len(pub) <= 1000:
                    rows.append({"type": "button", "style": "secondary", "action": {"type": "uri", "label": "Word 完整報告", "uri": pub}})
                ex_pub = [{"type": "flex", "altText": "條件選股室｜%s 報告" % expect, "contents": {"type": "bubble",
                           "body": {"type": "box", "layout": "vertical", "contents": [
                               {"type": "text", "text": "條件選股室", "weight": "bold", "size": "lg"},
                               {"type": "text", "text": "%s 的推薦、原因與 K 線圖都在網頁裡" % expect, "size": "sm", "color": "#666666", "wrap": True},
                               {"type": "text", "text": "網頁約晚上 23:45 前後更新；較早打開可能是前一晚的內容", "size": "xs", "color": "#999999", "wrap": True, "margin": "md"}]},
                           "footer": {"type": "box", "layout": "vertical", "spacing": "sm", "contents": rows}}}]
                pics = []
            ex_priv = [b for b in [mine and button(mine, "📄 你的完整報告（含持股）")] if b]
            for name, ex in (("line_extra.json", ex_pub), ("line_extra_private.json", ex_priv)):
                with open(os.path.join(DIR, name), "w", encoding="utf-8") as f:
                    json.dump(ex, f, ensure_ascii=False)
            log("LINE 附加：圖卡 %d 張、其他 %d 則" % (len(pics), len(ex_pub) - len(pics)))
            if imgs and not pics and not ex_pub:
                log("⚠️ 圖卡有產生但拿不到 Discord 檔案網址，LINE 只會發文字；Discord 回傳的檔名：", list(links))
        except Exception as e:
            log("LINE 圖片／按鈕準備失敗，只發文字：", e)
        if size("report_line.txt") and os.environ.get("LINE_DEFER") != "1":
            run([py, "send_report.py", "report_line.txt", "--line-only", "--images-only"] + (["--extra", "line_extra.json"] if ex_pub else []), timeout=120)  # 群發給所有好友
        if size("report_line_private.txt") and not web_ok:
            run([py, "send_report.py", "report_line_private.txt", "--discord-only"] + [x for hi in hold_imgs for x in ("--attach", hi)], timeout=120)  # 持股與買賣只給自己：發 Discord，不佔 LINE 額度（你的完整版 Word 已在 Discord 附檔）
        mark_sent("daily", rday)
        if (today - last).days >= 2:  # 週末／連假晚報發完 → daily.yml 接著發存股高息週報（2026-12-25 使用者要求合在一起發）
            with open(os.path.join(DIR, "weekly_due"), "w", encoding="utf-8") as f:
                f.write(str(rday))
        log("完成")
    except Exception as e:
        log("錯誤：", e)
        if not dry:  # 失敗時送一則簡短通知到 Discord，方便知道今天沒發成功
            try:
                with open(os.path.join(DIR, "report_error.txt"), "w", encoding="utf-8") as f:
                    f.write("⚠️ 條件選股室每日報告失敗：%s\n請查看 logs/%s" % (e, os.path.basename(LOG)))
                subprocess.run([py, "send_report.py", "report_error.txt", "--discord-only"], cwd=DIR, timeout=120, creationflags=NO_WINDOW)
            except Exception:
                pass
        sys.exit(1)


if __name__ == "__main__":
    main()

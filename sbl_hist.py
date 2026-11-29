"""
sbl_hist.py - 借券賣出餘額＋大盤融資金額 10 年歷史（2026-11-29 使用者：「先把資料補齊再回測」）
給回測用：① 外資借券賣出餘額下降＝空單回補、軋空（錢線 11/27 陳龍）② 大盤融資維持率掉到 120%＝斷頭完、籌碼乾淨
資料：證交所 TWT93U（上市，融券＋借券賣出餘額，股）、櫃買 margin_sbl（上櫃借券）、證交所 MI_MARGN selectType=MS（信用交易統計：融資金額仟元）
存法：輸出資料夾/sbl_YYYY.json.gz：{日期: {代號: 借券賣出當日餘額（張）}}
     輸出資料夾/mkt_margin.json：{日期: {"amt": 上市融資金額（仟元）, "sbl": 上市借券賣出餘額合計（張）}}
     輸出資料夾/sbl_meta.json：{"fail": {日期: 次數}, "first": 證交所最早有資料的日期}
日期清單用 hist/YYYY.json.gz 已有行情的交易日；從最近往回補，最多跑 MAX 分鐘
用法：python sbl_hist.py 輸出資料夾 [最多幾分鐘=300]
"""
import datetime as dt
import glob
import gzip
import json
import os
import sys
import time

import market

OUT = sys.argv[1] if len(sys.argv) > 1 else "hist"
MAX = float(sys.argv[2]) if len(sys.argv) > 2 else 300
SAVE_EVERY = 20


def idx(fields, *keys, start=0):
    for i, f in enumerate(fields or []):
        if i >= start and all(k in str(f) for k in keys):
            return i
    return None


FIRST = [True]


def twse_sbl(ymd):
    """→ ({代號: 借券賣出餘額張}, 合計張)；沒資料回傳 (None, None)"""
    j = market.get("https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date=%s&response=json" % ymd)
    if j.get("stat") != "OK":
        return None, None
    tabs = j.get("tables") or [{"fields": j.get("fields"), "data": j.get("data")}]
    tab = max(tabs, key=lambda t: len(t.get("data") or []), default={})
    f, rows = tab.get("fields") or [], tab.get("data") or []
    if FIRST[0]:
        print("TWT93U 欄位：", f, "第一列：", rows[:1], flush=True)
    # 欄位：代號 名稱 [融券 前日餘額 賣出 買進 現券 今日餘額 限額] [借券賣出 前日餘額 當日賣出 當日還券 當日調整 當日餘額 次一營業日可限額] 備註
    k = None
    hits = [i for i, x in enumerate(f) if "當日餘額" in str(x)]
    if hits:
        k = hits[-1]
    elif len(f) >= 13:
        k = 12
    out = {}
    for r in rows:
        c = str(r[0]).strip()
        if market.keep_id(c) and k is not None and len(r) > k:
            v = market.num(r[k])
            if v is not None:
                out[c] = round(v / 1000)  # 股 → 張
    return out, sum(out.values())


def tpex_sbl(roc):
    try:
        o = market.get("https://www.tpex.org.tw/web/stock/margin_trading/margin_sbl/margin_sbl_result.php?l=zh-tw&o=json&d=%s" % roc)
    except Exception:
        return {}
    tabs = o.get("tables") or [{"fields": o.get("fields"), "data": o.get("aaData")}]
    tab = max(tabs, key=lambda t: len(t.get("data") or []), default={})
    f, rows = tab.get("fields") or [], tab.get("data") or []
    if FIRST[0]:
        print("櫃買借券欄位：", f, "第一列：", rows[:1], flush=True)
    hits = [i for i, x in enumerate(f) if "當日餘額" in str(x)]
    k = hits[-1] if hits else (12 if rows and len(rows[0]) > 12 else None)
    out = {}
    for r in rows:
        c = str(r[0]).strip()
        if market.keep_id(c) and k is not None and len(r) > k:
            v = market.num(r[k])
            if v is not None:
                out[c] = round(v / 1000)
    return out


def twse_margin_amt(ymd):
    """上市融資金額今日餘額（仟元）"""
    j = market.get("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date=%s&selectType=MS&response=json" % ymd)
    if j.get("stat") != "OK":
        return None
    for t in (j.get("tables") or [{"fields": j.get("fields"), "data": j.get("data")}]):
        f = t.get("fields") or []
        if FIRST[0]:
            print("MI_MARGN MS 欄位：", f, "資料：", (t.get("data") or [])[:4], flush=True)
        k = idx(f, "今日餘額")
        for r in t.get("data") or []:
            if "融資金額" in str(r[0]) and k is not None and len(r) > k:
                return market.num(r[k])
    return None


def main():
    mp = os.path.join(OUT, "sbl_meta.json")
    meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"fail": {}}
    kp = os.path.join(OUT, "mkt_margin.json")
    MK = json.load(open(kp, encoding="utf-8")) if os.path.exists(kp) else {}
    days = set()
    for f in glob.glob(os.path.join(OUT, "20*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            days |= set(json.load(g))
    SB = {}
    for y in sorted({d[:4] for d in days}):
        p = os.path.join(OUT, "sbl_%s.json.gz" % y)
        if os.path.exists(p):
            with gzip.open(p, "rt", encoding="utf-8") as g:
                SB[y] = json.load(g)
    have = {k for v in SB.values() for k in v}
    first = meta.get("first")
    todo = [d for d in sorted(days, reverse=True) if (d not in have or d not in MK) and meta["fail"].get(d, 0) < 3 and not (first and d < first)]
    print("借券／融資金額：已有 %d 天，還要抓 %d 天" % (len(have), len(todo)), flush=True)
    t0, n, dirty, err = time.time(), 0, set(), 0

    def flush():
        for y in dirty:
            p = os.path.join(OUT, "sbl_%s.json.gz" % y)
            with gzip.open(p + ".tmp", "wt", encoding="utf-8", compresslevel=9) as g:
                json.dump(SB[y], g, separators=(",", ":"))
            os.replace(p + ".tmp", p)
        json.dump(MK, open(kp, "w", encoding="utf-8"), separators=(",", ":"))
        json.dump(meta, open(mp, "w", encoding="utf-8"), separators=(",", ":"))
        dirty.clear()

    miss_run = 0
    for d in todo:
        if (time.time() - t0) / 60 > MAX:
            print("借券：時間到，先存檔", flush=True)
            break
        dd = dt.date.fromisoformat(d)
        ymd, roc = dd.strftime("%Y%m%d"), "%d/%02d/%02d" % (dd.year - 1911, dd.month, dd.day)
        try:
            tw, tot = twse_sbl(ymd)
            time.sleep(3)
            amt = twse_margin_amt(ymd)
            time.sleep(3)
            ot = tpex_sbl(roc) if tw is not None else {}
            time.sleep(2)
            FIRST[0] = False
            err = 0
        except Exception as e:
            err += 1
            print(d, "抓取失敗：", str(e)[:100], flush=True)
            if err >= 8:
                print("借券：連續失敗太多次，先停", flush=True)
                break
            time.sleep(30)
            continue
        if tw is None:
            meta["fail"][d] = meta["fail"].get(d, 0) + 1
            miss_run += 1
            if miss_run >= 15:  # 連續 15 天證交所都沒有借券資料：當成資料起點，之前不再抓
                meta["first"] = d
                print("借券：%s 之前證交所沒有資料，當成起點" % d, flush=True)
                break
            continue
        miss_run = 0
        tw.update(ot)
        SB.setdefault(d[:4], {})[d] = tw
        MK[d] = {"amt": amt, "sbl": tot}
        dirty.add(d[:4])
        n += 1
        if n % SAVE_EVERY == 0:
            flush()
            print("借券進度：本次 %d 天，最新 %s，%.0f 分鐘" % (n, d, (time.time() - t0) / 60), flush=True)
    flush()
    allk = sorted(k for v in SB.values() for k in v)
    print("借券／融資金額：本次 %d 天；共 %d 天（%s～%s）" % (n, len(allk), allk[0] if allk else "—", allk[-1] if allk else "—"), flush=True)


if __name__ == "__main__":
    main()

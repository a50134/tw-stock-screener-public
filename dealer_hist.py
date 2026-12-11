"""
dealer_hist.py - 自營商買賣超 10 年歷史（2026-12-11 使用者要求「補自營商」：CMoney 溫首盛的「三大法人同買」要用到）
資料：證交所 T86（上市，欄位用名稱找「自營商買賣超股數」合計）、櫃買 3itrade_hedge（上櫃，自營商合計買賣超）；不用金鑰
存法：輸出資料夾/dl_YYYY.json.gz：{日期: {代號: 自營商買賣超（張）}}；dl_meta.json：{"fail": {日期: 次數}, "first": 證交所最早有資料的日期}
日期清單用 hist/YYYY.json.gz 已有行情的交易日；從最近往回補，最多跑 MAX 分鐘就存檔，下次接著補
用法：python dealer_hist.py 輸出資料夾 [最多幾分鐘=300]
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
FIRST = [True]


def find(fields, *must, bad=()):
    for i, f in enumerate(fields or []):
        s = str(f)
        if all(k in s for k in must) and not any(b in s for b in bad):
            return i
    return None


def twse_dealer(ymd):
    """→ {代號: 自營商買賣超張}；沒資料回傳 None"""
    j = market.get("https://www.twse.com.tw/rwd/zh/fund/T86?date=%s&selectType=ALLBUT0999&response=json" % ymd)
    if j.get("stat") != "OK" or not j.get("data"):
        return None
    f = j.get("fields") or []
    if FIRST[0]:
        print("T86 欄位：", f, "第一列：", (j.get("data") or [[]])[0], flush=True)
    k = find(f, "自營商買賣超股數", bad=("自行", "避險", "外資"))
    if k is None:  # 欄位名稱不同時，用「自行買賣」＋「避險」兩欄相加
        a, b = find(f, "自營商買賣超股數", "自行"), find(f, "自營商買賣超股數", "避險")
        if a is None or b is None:
            return None
    out = {}
    for r in j["data"]:
        c = str(r[0]).strip()
        if not market.keep_id(c):
            continue
        v = market.num(r[k]) if k is not None else (market.num(r[a]) or 0) + (market.num(r[b]) or 0)
        if v is not None:
            out[c] = round(v / 1000)
    return out


def tpex_dealer(roc):
    try:
        o = market.get("https://www.tpex.org.tw/web/stock/3insti/daily_trade/3itrade_hedge_result.php?l=zh-tw&se=EW&t=D&d=%s&o=json" % roc)
    except Exception:
        return {}
    tab = next((x for x in (o.get("tables") or []) if (x.get("fields") or [None])[0] == "代號"), None) or {}
    f, rows = tab.get("fields") or [], tab.get("data") or []
    if FIRST[0]:
        print("櫃買法人欄位：", f, "第一列：", rows[:1], flush=True)
    k = find(f, "自營商", "買賣超", bad=("自行", "避險", "外資"))
    if k is None and rows and len(rows[0]) > 22:
        k = 22  # 欄位順序：...[19]避險買賣超、[20～22]自營商合計買進、賣出、買賣超
    out = {}
    for r in rows:
        c = str(r[0]).strip()
        if market.keep_id(c) and k is not None and len(r) > k:
            v = market.num(r[k])
            if v is not None:
                out[c] = round(v / 1000)
    return out


def main():
    mp = os.path.join(OUT, "dl_meta.json")
    meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"fail": {}}
    days = set()
    for f in glob.glob(os.path.join(OUT, "20*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            days |= set(json.load(g))
    DL = {}
    for y in sorted({d[:4] for d in days}):
        p = os.path.join(OUT, "dl_%s.json.gz" % y)
        if os.path.exists(p):
            with gzip.open(p, "rt", encoding="utf-8") as g:
                DL[y] = json.load(g)
    have = {k for v in DL.values() for k in v}
    first = meta.get("first")
    todo = [d for d in sorted(days, reverse=True) if d not in have and meta["fail"].get(d, 0) < 3 and not (first and d < first)]
    print("自營商：已有 %d 天，還要抓 %d 天" % (len(have), len(todo)), flush=True)
    t0, n, dirty, err, miss_run = time.time(), 0, set(), 0, 0

    def flush():
        for y in dirty:
            p = os.path.join(OUT, "dl_%s.json.gz" % y)
            with gzip.open(p + ".tmp", "wt", encoding="utf-8", compresslevel=9) as g:
                json.dump(DL[y], g, separators=(",", ":"))
            os.replace(p + ".tmp", p)
        json.dump(meta, open(mp, "w", encoding="utf-8"), separators=(",", ":"))
        dirty.clear()

    for d in todo:
        if (time.time() - t0) / 60 > MAX:
            print("自營商：時間到，先存檔", flush=True)
            break
        dd = dt.date.fromisoformat(d)
        ymd, roc = dd.strftime("%Y%m%d"), "%d/%02d/%02d" % (dd.year - 1911, dd.month, dd.day)
        try:
            tw = twse_dealer(ymd)
            time.sleep(3)
            ot = tpex_dealer(roc) if tw is not None else {}
            time.sleep(3)
            FIRST[0] = False
            err = 0
        except Exception as e:
            err += 1
            print(d, "抓取失敗：", str(e)[:100], flush=True)
            if err >= 8:
                print("自營商：連續失敗太多次，先停", flush=True)
                break
            time.sleep(30)
            continue
        if tw is None:
            meta["fail"][d] = meta["fail"].get(d, 0) + 1
            miss_run += 1
            if miss_run >= 15:
                meta["first"] = d
                print("自營商：%s 之前證交所沒有資料，當成起點" % d, flush=True)
                break
            continue
        miss_run = 0
        tw.update(ot)
        DL.setdefault(d[:4], {})[d] = tw
        dirty.add(d[:4])
        n += 1
        if n % SAVE_EVERY == 0:
            flush()
            print("自營商進度：本次 %d 天，最新 %s，%.0f 分鐘" % (n, d, (time.time() - t0) / 60), flush=True)
    flush()
    allk = sorted(k for v in DL.values() for k in v)
    print("自營商：本次 %d 天；共 %d 天（%s～%s）" % (n, len(allk), allk[0] if allk else "—", allk[-1] if allk else "—"), flush=True)


if __name__ == "__main__":
    main()

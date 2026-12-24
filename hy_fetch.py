"""
hy_fetch.py - 存股高息版週報要用的資料（2026-12-24 使用者要的）：
  每月底的本益比／殖利率／股價淨值比（證交所 BWIBBU_d、櫃買本益比表）與除權息結果（證交所 TWT49U、櫃買除權息計算結果表），2014 年起
  存 輸出資料夾/hy.json.gz：{"pe": {日期: {代號: [本益比, 殖利率%, 股價淨值比]}}, "div": {代號: [[除息日, 現金股利, 除息前收盤, 參考價]]}}
  已經抓過的月份／年度不重抓（今年的除權息與最近一天每次重抓）
用法：python hy_fetch.py hist資料夾 輸出資料夾
"""
import datetime as dt
import gzip
import json
import os
import re
import sys
import time

import market

HIST, OUT = sys.argv[1], sys.argv[2]


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def get(url):
    time.sleep(2.5)
    try:
        return market.get(url)
    except Exception as e:
        print("抓取失敗", url[:90], type(e).__name__, flush=True)
        return {}


def table(j, key):
    """回應裡含某個欄位名稱的表 → (欄位, 資料列)"""
    for t in (j.get("tables") or []) + [j]:
        f = [re.sub(r"<[^>]+>|\s", "", str(x)) for x in (t.get("fields") or [])]
        if any(key in x for x in f) and t.get("data"):
            return f, t["data"]
    return None, None


def col(f, *names):
    for n in names:
        for i, x in enumerate(f):
            if n in x:
                return i
    return None


def pe_day(d):
    out, n = {}, [0, 0]
    urls = ["https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date=%s&selectType=ALL&response=json" % d.replace("-", ""),
            "https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?date=%s&response=json" % d.replace("-", "%2F")]
    for m, u in enumerate(urls):
        f, rows = table(get(u), "殖利率")
        if not f:
            continue
        ic, ip, iy, ib = col(f, "代號"), col(f, "本益比"), col(f, "殖利率"), col(f, "淨值比")
        for r in rows:
            out[str(r[ic]).strip()] = [num(r[ip]), num(r[iy]), num(r[ib]) if ib is not None else None]
            n[m] += 1
    return out, n


def roc(s):
    m = re.match(r"\s*(\d+)\D(\d+)\D(\d+)", str(s))
    return "%d-%02d-%02d" % (int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))) if m else None


def div_year(y):
    out, n = [], [0, 0]
    urls = ["https://www.twse.com.tw/rwd/zh/exRight/TWT49U?startDate=%d0101&endDate=%d1231&response=json" % (y, y),
            "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate=%d%%2F01%%2F01&endDate=%d%%2F12%%2F31&response=json" % (y, y)]
    for m, u in enumerate(urls):
        f, rows = table(get(u), "參考價")
        if not f:
            print(y, "市場", m, "沒有除權息資料", flush=True)
            continue
        if y == 2025:
            print("欄位", m, f, rows[0], flush=True)
        ic, idt = col(f, "代號"), col(f, "資料日期", "除權息日期", "日期")
        pre = col(f, "除權息前收盤價", "前收盤價")
        ref = col(f, "除權息參考價", "減除股利參考價", "參考價")
        kind = col(f, "權/息", "權／息")
        cash, rights = col(f, "現金股利", "息值"), col(f, "權值")
        for r in rows:
            code, d, p, q = str(r[ic]).strip(), roc(r[idt]), num(r[pre]), num(r[ref])
            if not (market.keep_id(code) and d and p and q):
                continue
            k = str(r[kind]) if kind is not None else ""
            c = num(r[cash]) if m == 1 and cash is not None else None
            if c is None:
                c = p - q if "權" not in k else (0.0 if "息" not in k else None)  # None＝權息同時，下面再估
            out.append([code, d, None if c is None else round(c, 4), p, q])
            n[m] += 1
    return out, n


def save(path, data):
    with gzip.open(path + ".tmp", "wt", encoding="utf-8", compresslevel=6) as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def main():
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "hy.json.gz")
    data = json.load(gzip.open(path, "rt", encoding="utf-8")) if os.path.exists(path) else {"pe": {}, "div": {}, "years": []}
    days = []
    for fn in sorted(os.listdir(HIST)):
        if re.match(r"\d{4}\.json\.gz$", fn):
            days += sorted(json.load(gzip.open(os.path.join(HIST, fn), "rt", encoding="utf-8")))
    ends = {}
    for d in days:
        ends[d[:7]] = d
    want = sorted(ends.values())  # 每月最後一個交易日（本月＝最新一天）
    have = {d[:7]: d for d in data["pe"]}
    for i, d in enumerate(want):
        if have.get(d[:7]) == d:
            continue
        x, n = pe_day(d)
        latest = d == want[-1]
        if latest and not all(n):
            x, n = pe_day(d)
            if not all(n):
                raise SystemExit("最新一天的本益比有一個市場抓不到（%s），這次不出，避免名單漏掉整個市場" % d)
        if x and all(n):
            data["pe"].pop(have.get(d[:7]), None)
            data["pe"][d] = x
        print("本益比", d, "上市", n[0], "上櫃", n[1], flush=True)
        if i % 6 == 5:
            save(path, data)
    this = dt.date.today().year
    for y in range(2014, this + 1):
        if y in data["years"] and y < this - 1:  # 今年、去年每次重抓
            continue
        rows, n = div_year(y)
        print("除權息", y, "上市", n[0], "上櫃", n[1], flush=True)
        if not all(n):  # 有一個市場沒抓到：再試一次
            rows, n = div_year(y)
        if not rows:
            continue
        if not all(n) and any(int(e[0][:4]) == y for v in data["div"].values() for e in v):
            print("除權息", y, "有市場抓不到，保留原本的資料", flush=True)
            continue
        for code in list(data["div"]):
            data["div"][code] = [e for e in data["div"][code] if int(e[0][:4]) != y]
        for code, d, c, p, q in rows:
            data["div"].setdefault(code, []).append([d, c, p, q])
        if n[0] and n[1] and y not in data["years"]:
            data["years"].append(y)
        save(path, data)
    for code in data["div"]:
        data["div"][code].sort()
    save(path, data)
    print("完成：%d 個月、%d 檔有除權息" % (len(data["pe"]), len(data["div"])))


if __name__ == "__main__":
    main()

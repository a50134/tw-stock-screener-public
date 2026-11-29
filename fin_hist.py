"""
fin_hist.py - 全市場季財報 10 年歷史（2026-11-29 使用者：「先把資料補齊再回測」）
給回測用：EPS 年增、前三季 EPS 超越去年全年（理財 11/27 維泰）、毛利率連升、財報健檢等條件
資料：FinMind TaiwanStockFinancialStatements（綜合損益表，一檔一次，2013 年起）；代號用 hist/meta.json（含已下市）
存法：輸出資料夾/fin.json.gz：{代號: {"YYYY-Qn": {"eps": 單季 EPS, "rev": 營收, "gp": 毛利, "op": 營業利益, "ni": 稅後淨利}}}
     輸出資料夾/fin_meta.json：{"done": {代號: 抓的月份}, "empty": [FinMind 沒資料的]}
FinMind 每小時上限：碰到就每 5 分鐘再試，最多跑 MAX 分鐘；補完後每季公布期（3、5、8、11 月 16 日後）還在交易的再抓一次
用法：FINMIND_TOKEN=… python fin_hist.py 輸出資料夾 [最多幾分鐘=150]
"""
import datetime as dt
import gzip
import json
import os
import sys
import time

import requests

OUT = sys.argv[1] if len(sys.argv) > 1 else "hist"
MAX = float(sys.argv[2]) if len(sys.argv) > 2 else 150
API = "https://api.finmindtrade.com/api/v4/data"
TOKEN = (os.environ.get("FINMIND_TOKEN") or "").strip()
KEYS = {"EPS": "eps", "Revenue": "rev", "OperatingRevenue": "rev", "GrossProfit": "gp", "OperatingIncome": "op", "IncomeAfterTaxes": "ni", "NetIncome": "ni"}


def get(sid):
    params = {"dataset": "TaiwanStockFinancialStatements", "data_id": sid, "start_date": "2013-01-01"}
    if TOKEN:
        params["token"] = TOKEN
    for k in range(3):
        try:
            r = requests.get(API, params=params, timeout=40)
            j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if r.status_code == 200 and j.get("status") == 200:
                return j.get("data") or [], "ok"
            if r.status_code == 402 or "limit" in str(j.get("msg", "")).lower():
                return [], "limit"
        except requests.RequestException:
            pass
        time.sleep(3 * (k + 1))
    return [], "fail"


def parse(rows):
    """FinMind 每列：date（季底日）、type、value → {"YYYY-Qn": {...}}"""
    out = {}
    for r in rows:
        k = KEYS.get(r.get("type"))
        d = r.get("date") or ""
        if not k or len(d) < 7 or r.get("value") is None:
            continue
        q = "%s-Q%d" % (d[:4], (int(d[5:7]) - 1) // 3 + 1)
        out.setdefault(q, {})[k] = r["value"]
    return out


def save(F, meta, p, mp):
    with gzip.open(p + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(F, f, separators=(",", ":"))
    os.replace(p + ".tmp", p)
    json.dump(meta, open(mp, "w", encoding="utf-8"), separators=(",", ":"))


def main():
    p, mp = os.path.join(OUT, "fin.json.gz"), os.path.join(OUT, "fin_meta.json")
    F = json.load(gzip.open(p, "rt", encoding="utf-8")) if os.path.exists(p) else {}
    meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"done": {}, "empty": []}
    names = json.load(open(os.path.join(OUT, "meta.json"), encoding="utf-8"))["names"]
    today = dt.date.today()
    cur = today.strftime("%Y-%m")
    recent = (today - dt.timedelta(days=15)).isoformat()
    codes = sorted(c for c in names if not c.startswith("0") and len(c) == 4)
    empty = set(meta["empty"])
    todo = [c for c in codes if c not in meta["done"] and c not in empty]
    season = today.month in (3, 5, 8, 11) and today.day >= 16
    if not todo and season:
        todo = [c for c in codes if c not in empty and names[c][3] >= recent and meta["done"].get(c, "") < cur]
    print("季財報：已抓 %d 檔、FinMind 沒資料 %d 檔，這次要抓 %d 檔（代號共 %d 檔，含已下市）%s" % (
        len(meta["done"]), len(empty), len(todo), len(codes), "" if TOKEN else "；沒有 FINMIND_TOKEN"), flush=True)
    t0, n, fails = time.time(), 0, 0
    for c in todo:
        if MAX - (time.time() - t0) / 60 < 1:
            print("季財報：時間到，先存檔", flush=True)
            break
        rows, st = get(c)
        if st == "limit":
            save(F, meta, p, mp)
            print("季財報：碰到 FinMind 每小時上限，等到恢復（本次已抓 %d 檔）" % n, flush=True)
            while st == "limit" and MAX - (time.time() - t0) / 60 > 6:
                time.sleep(300)
                rows, st = get(c)
            if st == "limit":
                print("季財報：時間不夠等，先停", flush=True)
                break
        if st == "fail":
            fails += 1
            if fails >= 10:
                print("季財報：連續失敗太多次，先停", flush=True)
                break
            continue
        fails = 0
        q = parse(rows)
        if q:
            F[c] = q
            meta["done"][c] = cur
        else:
            empty.add(c)
            meta["empty"] = sorted(empty)
        n += 1
        if n % 50 == 0:
            save(F, meta, p, mp)
            print("季財報進度：本次 %d 檔，%.0f 分鐘" % (n, (time.time() - t0) / 60), flush=True)
    meta["empty"] = sorted(empty)
    save(F, meta, p, mp)
    qs = sorted({q for v in F.values() for q in v})
    dl = sum(1 for c in meta["done"] if names.get(c, [0, 0, 0, "9999"])[3] < recent)
    print("季財報：本次 %d 檔；共 %d 檔有資料（其中已下市 %d 檔）、%s～%s；FinMind 沒資料 %d 檔" % (
        n, len(F), dl, qs[0] if qs else "—", qs[-1] if qs else "—", len(empty)), flush=True)


if __name__ == "__main__":
    main()

"""
hy_collect.py - 存股高息版週報的平日收集（2026-12-24 使用者：平常收集資訊、大約一週一版）
每個交易日收盤後抓：全市場重大訊息、除權息預告、本益比／殖利率（證交所＋櫃買開放資料），累積在 news.json（hy-data 分支，保留 14 天）
用法：python hy_collect.py news.json
"""
import datetime as dt
import json
import os
import re
import sys

import market

SOURCES = {
    "news": ["https://openapi.twse.com.tw/v1/opendata/t187ap04_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"],
    "exdiv": ["https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL", "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost"],
}
KEY = re.compile("股利|除息|盈餘|虧損|減資|增資|處分|取得|停工|火災|訴訟|裁罰|董事長|總經理|自結|庫藏股|合併|收購|下市|停止買賣|財務報告|營收")


def fld(row, *names):
    for n in names:
        for k, v in row.items():
            if n.lower() in k.strip().lower():
                return str(v or "").strip()
    return ""


def day(s):
    """民國 1151224／115/12/24、西元 20261224 → 2026-12-24"""
    x = re.sub(r"\\D", "", str(s))
    try:
        if len(x) == 7:
            return dt.date(int(x[:3]) + 1911, int(x[3:5]), int(x[5:7])).isoformat()
        return dt.date(int(x[:4]), int(x[4:6]), int(x[6:8])).isoformat()
    except ValueError:
        return ""


def fetch(url):
    try:
        return market.get(url) or []
    except Exception as e:
        print("抓取失敗", url.rsplit("/", 1)[-1], type(e).__name__)
        return []


def collect(old, today=None):
    today = today or dt.date.today()
    cut = (today - dt.timedelta(days=14)).isoformat()
    news = {(n["id"], n["date"], n["title"]): n for n in old.get("news", []) if n["date"] >= cut}
    got = 0
    for u in SOURCES["news"]:
        for r in fetch(u):
            c = fld(r, "公司代號", "SecuritiesCompanyCode", "Code")
            t = re.sub(r"\\s+", "", fld(r, "主旨", "Subject"))
            d = day(fld(r, "發言日期", "Date"))
            if len(c) == 4 and t and d and KEY.search(t):
                news[(c, d, t[:80])] = {"id": c, "date": d, "title": t[:80]}
                got += 1
    ex = {}
    for u in SOURCES["exdiv"]:
        for r in fetch(u):
            c = fld(r, "SecuritiesCompanyCode", "股票代號", "Code")
            d = day(fld(r, "ExRrightsExDividendDate", "ExDividendDate", "除權除息日期", "除權息日期", "Date"))
            cash = fld(r, "CashDividend", "現金股利")
            try:
                cash = float(cash)
            except ValueError:
                cash = 0.0
            if c and d >= today.isoformat() and cash > 0:
                ex[c] = {"ex": d, "cash": round(cash, 4)}
    print("重大訊息 %d 則、累積 %d 則；除息預告 %d 檔" % (got, len(news), len(ex)))
    return {"updated": today.isoformat(), "news": sorted(news.values(), key=lambda n: n["date"]), "exdiv": ex or old.get("exdiv", {})}


if __name__ == "__main__":
    p = sys.argv[1]
    old = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    json.dump(collect(old), open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

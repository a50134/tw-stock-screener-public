"""
inst_repair.py - 修復 2014-01 ～ 2017-12-15 的外資／投信買賣超（2026-12-12 審查員發現舊版欄位位置寫死，舊年份欄位錯位）
做法：用 market.parse_t86／parse_otc_inst（用欄名＋「三法人相加＝合計」驗證找欄位）重抓該區間，只改 hist/YYYY.json.gz 每檔的第 6、7 欄（外資、投信）
抓不到／驗證不過 → 設成 None（回測當缺值，不當 0）。進度記在 inst_fix.json，可分次跑
用法：python inst_repair.py hist資料夾 [最多幾分鐘=300] [截止日=2017-12-15]
"""
import datetime as dt
import glob
import gzip
import json
import os
import sys
import time

import market

H = sys.argv[1] if len(sys.argv) > 1 else "hist"
MAX = float(sys.argv[2]) if len(sys.argv) > 2 else 300
CUT = sys.argv[3] if len(sys.argv) > 3 else "2017-12-15"


def load(y):
    with gzip.open(os.path.join(H, "%s.json.gz" % y), "rt", encoding="utf-8") as g:
        return json.load(g)


def save(y, px):
    p = os.path.join(H, "%s.json.gz" % y)
    with gzip.open(p + ".tmp", "wt", encoding="utf-8", compresslevel=9) as g:
        json.dump(px, g, separators=(",", ":"))
    os.replace(p + ".tmp", p)


def main():
    mp = os.path.join(H, "inst_fix.json")
    meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"done": {}}
    years = sorted(os.path.basename(f)[:4] for f in glob.glob(os.path.join(H, "20??.json.gz")))
    t0, n = time.time(), 0
    for y in years:
        if y > CUT[:4]:
            break
        px = load(y)
        todo = [d for d in sorted(px) if d <= CUT and d not in meta["done"]]
        print(y, "還要修", len(todo), "天", flush=True)
        dirty = False
        for d in todo:
            if (time.time() - t0) / 60 > MAX:
                break
            dd = dt.date.fromisoformat(d)
            ymd, roc = dd.strftime("%Y%m%d"), "%d/%02d/%02d" % (dd.year - 1911, dd.month, dd.day)
            try:
                tw = market.parse_t86(market.get("https://www.twse.com.tw/rwd/zh/fund/T86?date=%s&selectType=ALLBUT0999&response=json" % ymd))
                time.sleep(3)
                oi = market.get("https://www.tpex.org.tw/web/stock/3insti/daily_trade/3itrade_hedge_result.php?l=zh-tw&se=EW&t=D&d=%s&o=json" % roc)
                tab = next((x for x in (oi.get("tables") or []) if (x.get("fields") or [None])[0] == "代號"), None)
                if tab is None and oi.get("aaData"):  # 舊格式沒有欄名，無法驗證 → 當缺值
                    tab = {}
                ot = market.parse_otc_inst(tab or {})
                time.sleep(3)
            except Exception as e:
                print(d, "失敗：", str(e)[:120], flush=True)
                time.sleep(10)
                continue
            if n < 3 or n % 100 == 0:
                print(d, "上市有法人", len(tw), "檔、上櫃", len(ot), "檔", flush=True)
            for c, r in px[d].items():
                v = tw.get(c) or ot.get(c)
                r[5], r[6] = (v[0], v[1]) if v else (None, None)
            meta["done"][d] = [len(tw), len(ot)]
            dirty = True
            n += 1
            if n % 20 == 0:
                save(y, px)
                json.dump(meta, open(mp, "w", encoding="utf-8"), separators=(",", ":"))
        if dirty:
            save(y, px)
        json.dump(meta, open(mp, "w", encoding="utf-8"), separators=(",", ":"))
        if (time.time() - t0) / 60 > MAX:
            print("時間到，先存檔", flush=True)
            break
    print("本次修了", n, "天；累計", len(meta["done"]), "天", flush=True)


main()

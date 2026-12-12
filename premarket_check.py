"""
premarket_check.py - 開盤前查指定股票：處置股、注意股、當日重大訊息、近期除權息（2026-12-12 使用者要求）
用法：python premarket_check.py 3023 6446 1605
來源（官方公開資料，不用金鑰）：證交所 openapi（處置、注意、重大訊息、除權息預告）、櫃買 openapi。任何一個來源抓不到就明講「沒查到」，不當成沒事
"""
import json
import sys
import urllib.request

IDS = sys.argv[1:] or ["3023", "6446", "1605"]
SRC = [
    ("證交所 處置股", "https://openapi.twse.com.tw/v1/announcement/punish"),
    ("證交所 注意股", "https://openapi.twse.com.tw/v1/announcement/notice"),
    ("上市 每日重大訊息", "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"),
    ("上櫃 每日重大訊息", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"),
    ("上市 除權除息預告", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"),
    ("上櫃 處置股", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information"),
    ("上櫃 注意股", "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information"),
]


def get(u):
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8-sig", "replace"))


for name, u in SRC:
    try:
        rows = get(u)
    except Exception as e:
        print("【%s】沒查到（%s）" % (name, str(e)[:80]))
        continue
    hit = [r for r in rows if isinstance(r, dict) and any(str(v).strip() in IDS for v in r.values())]
    print("【%s】共 %d 筆，與 %s 有關 %d 筆" % (name, len(rows), "、".join(IDS), len(hit)))
    for r in hit[:10]:
        print("　", json.dumps(r, ensure_ascii=False)[:600])
    if not rows or len(rows) == 0:
        continue
    if not hit:
        print("　（欄位：%s）" % "、".join(list(rows[0].keys())[:10]) if isinstance(rows[0], dict) else "")

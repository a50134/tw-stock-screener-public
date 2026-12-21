"""
autosim.py - 推薦自動模擬下單、算準確度（2026-12-02 使用者要的：「你推薦給我的，你每天都檢視且模擬下單，來看看你的準確度」）
每晚把報告裡「🟢 可買」的每一檔記到 auto_sim.json（私人專案，只給自己），照報告寫的方法模擬：
  買：下個交易日掛買進區間上緣（hi），當天最低價 ≤ hi 就成交（開盤就比 hi 低用開盤價）；沒碰到＝沒買到
  賣（2026-12-04 起，使用者同意）：漲到買價 +10%（盤中碰到）先賣一半；收盤跌破停損（買價 −12%）→ 隔天開盤賣；賣一半後剩下的停損拉到成本、
      從最高收盤回落 10% 也賣；最多抱 40 個交易日，到期收盤賣（舊賣法：到目標全賣、最多 20 天，sim_one(rule="orig") 還在）
  成本：手續費 0.1425% × 2＋證交稅 0.3%
每筆投入一樣的錢（用報酬率算），準確度＝勝率、平均報酬、每筆期望值、跟同期抱 0050 比
用法：
  python autosim.py                          # 用 sop_plan.json＋data.json 記錄今晚推薦並印出成績
  python autosim.py --backfill 歷史目錄 data.json   # 用 sop_plan.json 的 git 歷史補過去的推薦（歷史目錄放 日期.json）
"""
import glob
import json
import os
import sys

DIR = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(DIR, "auto_sim.json")
HOLD = 40  # 2026-12-04 改賣法（使用者同意）：最多抱 40 天
COST = 0.001425 * 2 + 0.003


def load(p=None):
    p = p or STORE
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"recs": []}


def record(store, plan):
    """把今晚「可買」的股票加進紀錄（同一天同一檔不重複）；回傳新增幾筆"""
    d = plan.get("date")
    if not d:
        return 0
    have = {(r["date"], r["id"]) for r in store["recs"]}
    n = 0
    for r in plan.get("rows") or []:
        if r.get("state") != "ok" or str(r.get("id", "")).startswith("00") or (d, r["id"]) in have:
            continue
        if not (r.get("hi") and r.get("stop")):
            continue
        rec = {"date": d, "id": r["id"], "name": r.get("name", ""), "lo": r.get("lo"), "hi": r["hi"],
               "stop": r["stop"], "t1": r.get("t1"), "strat": r.get("strategies") or []}
        if r.get("f"):  # 2026-12-20 起營收獲利訊號 F：放寬賣法（回落 15%、最多 90 天），部位減半也記下來
            rec.update(trail=0.15, hold=90)
            if r.get("size"):
                rec["size"] = r["size"]
        store["recs"].append(rec)
        n += 1
    return n


STOP, HALF, TRAIL = 0.12, 0.10, 0.10


def sim_one(rec, s, D, rule="half"):
    """一筆推薦的模擬結果 dict：status＝nofill／open／closed
    rule="half"（2026-12-04 起）：停損＝買價 −12%（收盤跌破，隔天開盤賣）；漲到 +10%（盤中碰到）先賣一半；
      賣一半後剩下的停損拉到成本，漲到 +10% 後從最高收盤回落 10% 也賣；最多抱 40 天，到期收盤賣。報酬＝兩半的平均
      買進區間用推薦當時的 lo／hi，停損與賣一半的價位都從買進區間中間價算（跟 analysis.apply_exit 一致）
    rule="orig"：當初報告的舊賣法（rec 裡的 stop／t1，到目標全賣，最多 20 天）"""
    if rec["date"] not in D:
        return {"status": "nodata"}
    t0 = D.index(rec["date"]) + 1
    if t0 >= len(D):
        return {"status": "pending"}  # 還沒到下個交易日
    o, h, l, c = s["o"], s["h"], s["l"], s["c"]
    if not (l[t0] and l[t0] <= rec["hi"]):
        return {"status": "nofill", "day": D[t0]}
    buy = min(o[t0] or rec["hi"], rec["hi"])
    if rule == "orig":
        return _sim_orig(rec, s, D, t0, buy)
    mid = ((rec.get("lo") or rec["hi"]) + rec["hi"]) / 2
    stop, tgt = mid * (1 - STOP), mid * (1 + HALF)
    half_px, peak = None, buy
    hold, trail = int(rec.get("hold") or HOLD), float(rec.get("trail") or TRAIL)  # F 推薦用放寬賣法（2026-12-20）
    for k in range(t0, min(len(D), t0 + hold)):
        if k > t0 and c[k - 1] and c[k - 1] < stop:  # 前一天收盤跌破停損 → 今天開盤賣
            px = o[k] or c[k - 1]
            return _fin(buy, px, half_px, D, t0, k, "賣一半後出場" if half_px else "停損")
        if half_px is None and h[k] and h[k] >= tgt:
            half_px = max(o[k] or tgt, tgt) if k > t0 else tgt
            stop = max(stop, buy)  # 剩下的停損拉到成本
        if c[k] and c[k] > peak:
            peak = c[k]
        if half_px is not None and peak >= buy * (1 + HALF):
            stop = max(stop, peak * (1 - trail))
    last = t0 + hold - 1
    if last <= len(D) - 1:
        return _fin(buy, c[last], half_px, D, t0, last, "抱滿 %d 天" % hold if half_px is None else "賣一半後抱滿")
    last = len(D) - 1
    r = {"status": "open", "buy": buy, "now": c[last], "in": D[t0], "days": last - t0, "half": half_px}
    return r


def _fin(buy, px, half_px, D, t0, k, why):
    return {"status": "closed", "buy": buy, "sell": px, "half": half_px, "in": D[t0], "out": D[k], "why": why, "days": k - t0}


def _sim_orig(rec, s, D, t0, buy):
    o, h, l, c = s["o"], s["h"], s["l"], s["c"]
    t1, stop = rec.get("t1"), rec["stop"]
    for k in range(t0, min(len(D), t0 + 20)):
        if k > t0 and c[k - 1] and c[k - 1] < stop:
            px = o[k] or c[k - 1]
            return {"status": "closed", "buy": buy, "sell": px, "in": D[t0], "out": D[k], "why": "停損", "days": k - t0}
        if t1 and h[k] and h[k] >= t1:
            px = max(o[k] or t1, t1) if k > t0 else t1
            return {"status": "closed", "buy": buy, "sell": px, "in": D[t0], "out": D[k], "why": "到目標", "days": k - t0}
    last = min(len(D) - 1, t0 + 19)
    if t0 + 19 <= len(D) - 1:
        return {"status": "closed", "buy": buy, "sell": c[last], "in": D[t0], "out": D[last], "why": "抱滿 20 天", "days": 19}
    return {"status": "open", "buy": buy, "now": c[last], "in": D[t0], "days": last - t0}


def ret(x):
    p = x.get("sell", x.get("now"))
    if not (p and x.get("buy")):
        return None
    r = p / x["buy"] - 1
    if x.get("half"):  # 賣一半：一半照賣一半的價、另一半照最後賣價（還在抱就用現價）
        r = 0.5 * (x["half"] / x["buy"] - 1) + 0.5 * r
    return r - COST


def evaluate(store, data):
    D = data["dates"]
    by = {s["id"]: s for s in data["stocks"]}
    m = by.get("0050")
    out = []
    for rec in store["recs"]:
        s = by.get(rec["id"])
        r = sim_one(rec, s, D) if s else {"status": "nodata"}
        r.update(rec=rec)
        if r.get("buy") and m and r.get("in") in D:
            a = D.index(r["in"])
            b = D.index(r.get("out")) if r.get("out") in D else len(D) - 1
            if m["o"][a] and m["c"][b]:
                r["bench"] = m["c"][b] / m["o"][a] - 1
        out.append(r)
    return out


def paused_strategies(store, data, window=30, min_n=15, win_max=0.30):
    """自動暫停名單：每個策略最近 window 筆（依買進日）、至少 min_n 筆、勝率低於 win_max 就暫停（2026-12-04 使用者同意）。回傳 {策略: (筆數, 勝率)}
    還在抱的也算（用目前價算損益）：賣法有分批賣、最多抱 40 天，只算「已結束」會偏向只看到快停損的，勝率被低估"""
    res = [r for r in evaluate(store, data) if r["status"] in ("closed", "open")]
    res.sort(key=lambda r: r.get("in") or "")
    by = {}
    for r in res:
        x = ret(r)
        if x is None:
            continue
        for s in r["rec"].get("strat") or []:
            by.setdefault(s, []).append(x)
    out = {}
    for s, v in by.items():
        v = v[-window:]
        if len(v) >= min_n and sum(1 for x in v if x > 0) / len(v) < win_max:
            out[s] = (len(v), sum(1 for x in v if x > 0) / len(v))
    return out


def pct(x):
    return "%+.1f%%" % (x * 100)


def report(store, data, detail=True):
    res = evaluate(store, data)
    done = [r for r in res if r["status"] == "closed"]
    opn = [r for r in res if r["status"] == "open"]
    nofill = [r for r in res if r["status"] == "nofill"]
    if not res:
        return ""
    first = min(r["rec"]["date"] for r in res)
    L = ["🎯 推薦準確度（自動模擬：每一檔「可買」都照報告的買法、停損、賣法（漲 10%% 先賣一半）模擬；%s 起，共推薦 %d 檔次）" % (first, len(res))]
    if done:
        rr = [ret(r) for r in done]
        win = sum(1 for x in rr if x > 0) / len(rr)
        bench = [r.get("bench") for r in done if r.get("bench") is not None]
        sl = sum(1 for r in done if r["why"] == "停損")
        hf = sum(1 for r in done if r.get("half"))
        L.append("・已結束 %d 筆：勝率 %d%%、平均每筆 %s（扣手續費和稅）；其中漲到 +10%% 有賣一半的 %d 筆、沒漲到就停損 %d 筆、抱滿 40 天沒動 %d 筆%s" % (
            len(done), round(win * 100), pct(sum(rr) / len(rr)), hf, sl, len(done) - hf - sl,
            "；同期抱 0050 平均 %s" % pct(sum(bench) / len(bench)) if bench else ""))
    if opn:
        ro = [ret(r) for r in opn]
        L.append("・還在抱 %d 筆：目前平均 %s，賺錢的 %d 筆" % (len(opn), pct(sum(ro) / len(ro)), sum(1 for x in ro if x > 0)))
    if nofill:
        L.append("・沒買到 %d 筆（隔天價格沒回到買進區間）" % len(nofill))
    if detail:
        recent = sorted([r for r in res if r["status"] in ("closed", "open")], key=lambda r: r.get("out") or "9999", reverse=True)[:8]
        for r in recent:
            rc = r["rec"]
            if r["status"] == "closed":
                L.append("  ・%s %s（%s 推薦）%s 買 %s → %s %s 賣 %s，%s" % (rc["id"], rc["name"], rc["date"][5:], r["in"][5:], fmt(r["buy"]),
                                                                    r["why"], r["out"][5:], fmt(r["sell"]), pct(ret(r))))
            else:
                L.append("  ・%s %s（%s 推薦）%s 買 %s，抱第 %d 天，目前 %s" % (rc["id"], rc["name"], rc["date"][5:], r["in"][5:], fmt(r["buy"]),
                                                                  r["days"] + 1, pct(ret(r))))
    if done and len(done) < 30:
        L.append("・樣本還少（%d 筆），至少要幾十筆才看得出準不準" % len(done))
    return "\n".join(L)


def fmt(x):
    return ("%.2f" % x).rstrip("0").rstrip(".") if x < 100 else ("%.1f" % x).rstrip("0").rstrip(".")


def nightly(plan, data):
    store = load()
    n = record(store, plan)
    json.dump(store, open(STORE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    text = report(store, data)
    open(os.path.join(os.path.dirname(STORE), "autosim_latest.txt"), "w", encoding="utf-8").write(text)
    return n, text


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--backfill":
        store = load()
        for f in sorted(glob.glob(os.path.join(sys.argv[2], "*.json"))):
            print(os.path.basename(f), record(store, json.load(open(f, encoding="utf-8"))))
        json.dump(store, open(STORE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(report(store, json.load(open(sys.argv[3], encoding="utf-8"))))
    else:
        ld = lambda n: json.load(open(os.path.join(DIR, n), encoding="utf-8"))  # noqa: E731
        print(nightly(ld("sop_plan.json"), ld("data.json"))[1])

"""
research/hy_bt.py - 存股高息版挑股條件回測（2026-12-24 使用者要的：存股高息版週報）
資料：hist-data（日 K、月營收）＋ hy-data（每月底本益比、除權息結果），2014 年起全部上市櫃（含已下市）
算法：含息還原（除權息日用 除息前收盤÷參考價 補回；其他單日超過 ±11% 的減資、分割當天不算漲跌）；條件只用當時已知資料；
  2019-01 起比（前 5 年拿來算配息紀錄）；前段 2019～2022、後段 2023～2026 分開看
  ① 每一檔的結果：月底入選、隔天開盤買、抱 1 年（含息）→ 勝率、平均、贏 0050 的比例、實拿殖利率
  ② 組合：每次挑前 N 檔平均買，每月／每季／每年換股，扣換股成本 0.585%
用法：python research/hy_bt.py hist資料夾 hy.json.gz [輸出.json]
"""
import datetime as dt
import gzip
import json
import os
import sys

import numpy as np

COST = 0.00585
ETFS = ["0050", "0056", "00878", "00713", "00919"]


class Data:
    def __init__(self, hist, hy, y0=2014):
        days = {}
        y = y0
        while os.path.exists(os.path.join(hist, "%d.json.gz" % y)):
            days.update(json.load(gzip.open(os.path.join(hist, "%d.json.gz" % y), "rt", encoding="utf-8")))
            y += 1
        H = json.load(gzip.open(hy, "rt", encoding="utf-8"))
        self.meta = json.load(open(os.path.join(hist, "meta.json"), encoding="utf-8"))["names"]
        self.D = sorted(days)
        T = len(self.D)
        codes = sorted({c for d in days.values() for c in d if (len(c) == 4 and c.isdigit() and c[0] != "0") or c in ETFS})
        self.codes = codes
        self.idx = {c: j for j, c in enumerate(codes)}
        S = len(codes)
        self.C, self.O, self.V = np.full((T, S), np.nan), np.full((T, S), np.nan), np.full((T, S), np.nan)
        for t, d in enumerate(self.D):
            for c, r in days[d].items():
                j = self.idx.get(c)
                if j is not None and r[3]:
                    self.C[t, j], self.O[t, j], self.V[t, j] = r[3], r[0] or r[3], r[4] or 0
        self.HI, self.LO = self.C.copy(), self.C.copy()
        for t, d in enumerate(self.D):
            for c, r in days[d].items():
                j = self.idx.get(c)
                if j is not None and r[3]:
                    self.HI[t, j], self.LO[t, j] = r[1] or r[3], r[2] or r[3]
        di = {d: t for t, d in enumerate(self.D)}
        self.CF = self.C.copy()
        for t in range(1, T):
            m = np.isnan(self.CF[t])
            self.CF[t, m] = self.CF[t - 1, m]
        # 除權息
        self.ev = {}  # j -> [(t, 現金, 前收, 參考)]
        fac = np.ones((T, S))
        self.mixed = set()  # (j, t)：同時配股又配息、拆不開，金額含配股
        for c, L in H["div"].items():
            j = self.idx.get(c)
            if j is None:
                continue
            seen = set()
            for d, cash, pre, ref in L:
                t = di.get(d)
                if t is None or d in seen or not pre or not ref:
                    continue
                seen.add(d)
                if cash is None:
                    self.mixed.add((j, t))
                    cash = max(0.0, pre - ref)
                fac[t, j] = pre / ref
                self.ev.setdefault(j, []).append((t, cash, pre, ref))
            if j in self.ev:
                self.ev[j].sort()
        with np.errstate(invalid="ignore", divide="ignore"):
            r = self.CF[1:] * fac[1:] / self.CF[:-1] - 1
        r[~np.isfinite(r)] = 0
        jump = np.abs(r) > 0.11
        # 沒有除權息紀錄的大跳動（減資、分割、新上市前 5 天）不算
        r[jump] = 0
        self.R = np.vstack([np.zeros((1, S)), r])
        self.TR = np.cumprod(1 + self.R, axis=0)
        # 月底特徵
        self.M = [di[d] for d in sorted(H["pe"]) if d in di]
        nm = len(self.M)
        self.PE, self.PB = np.full((nm, S), np.nan), np.full((nm, S), np.nan)
        for k, t in enumerate(self.M):
            for c, (pe, yl, pb) in H["pe"][self.D[t]].items():
                j = self.idx.get(c)
                if j is not None:
                    if pe and pe > 0:
                        self.PE[k, j] = pe
                    if pb:
                        self.PB[k, j] = pb
        self.features()
        self.revenue(hist)

    def features(self):
        nm, S = len(self.M), len(self.codes)
        z = lambda v=np.nan: np.full((nm, S), v)
        self.YLD, self.YEARS, self.FILL, self.NFILL, self.AVGY, self.CUT = z(), z(0.0), z(), z(0.0), z(), z(0.0)
        for j, E in self.ev.items():
            raw = self.CF[:, j]
            filled = []  # (知道結果的日子, 有沒有填息)
            for t, cash, pre, ref in E:
                if cash <= 0:
                    continue
                w = raw[t:t + 60]
                hit = np.where(w >= pre - 1e-9)[0]
                if len(hit):
                    filled.append((t + hit[0], t, 1))
                elif t + 60 <= len(self.D):
                    filled.append((t + 59, t, 0))
            for k, t in enumerate(self.M):
                d = dt.date.fromisoformat(self.D[t])
                a = (d - dt.timedelta(days=365)).isoformat()
                px = raw[t]
                if not np.isfinite(px):
                    continue
                ttm = sum(c for i, c, p, q in E if i <= t and self.D[i] > a)
                self.YLD[k, j] = ttm / px
                yr = {}
                for i, c, p, q in E:
                    if i <= t and c > 0:
                        yr[int(self.D[i][:4])] = yr.get(int(self.D[i][:4]), 0) + c
                n, y = 0, d.year if d.year in yr else d.year - 1
                while y in yr:
                    n, y = n + 1, y - 1
                self.YEARS[k, j] = n
                full = [yr.get(d.year - i, 0) for i in range(1, 6)]
                self.AVGY[k, j] = sum(full) / 5 / px  # 近 5 年平均股利 ÷ 現價
                if d.year - 4 in yr or d.year - 3 in yr:
                    past = [yr.get(d.year - i, 0) for i in range(2, 5)]
                    avg = sum(past) / 3
                    self.CUT[k, j] = 1 if avg and yr.get(d.year - 1, 0) < avg * 0.7 else 0
                got = [f for kn, ex, f in filled if kn <= t and ex >= t - 1250]
                self.NFILL[k, j] = len(got)
                if got:
                    self.FILL[k, j] = sum(got) / len(got)
        V = np.nan_to_num(self.V)
        self.AV = np.array([V[max(0, t - 59):t + 1].mean(axis=0) for t in self.M])
        self.MA240 = np.array([np.mean(self.CF[max(0, t - 239):t + 1], axis=0) for t in self.M])
        self.PX = np.array([self.C[t] for t in self.M])
        with np.errstate(invalid="ignore"):
            self.VOL = np.array([np.std(self.R[max(0, t - 249):t + 1], axis=0) * np.sqrt(250) for t in self.M])

    def revenue(self, hist):
        rev = json.load(gzip.open(os.path.join(hist, "rev.json.gz"), "rt", encoding="utf-8"))
        nm, S = len(self.M), len(self.codes)
        self.REV = np.full((nm, S), np.nan)  # 近 12 個月營收年增
        months = sorted(rev)
        A = np.full((len(months), S), np.nan)
        for i, m in enumerate(months):
            for c, v in rev[m].items():
                j = self.idx.get(c)
                if j is not None and v:
                    A[i, j] = v
        for k, t in enumerate(self.M):
            y, m = int(self.D[t][:4]), int(self.D[t][5:7])
            # 月底時最新公布的是上個月營收
            py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
            key = "%d-%02d" % (py, pm)
            if key not in rev:
                continue
            i = months.index(key)
            if i < 23:
                continue
            with np.errstate(invalid="ignore", divide="ignore"):
                self.REV[k] = A[i - 11:i + 1].sum(axis=0) / A[i - 23:i - 11].sum(axis=0) - 1

    # ---------- 條件 ----------
    def stock(self):
        return np.array([c not in ETFS for c in self.codes])

    def conds(self):
        with np.errstate(invalid="ignore", divide="ignore"):
            pay = self.YLD * self.PE  # 配息率
            med = np.full(self.PE.shape, np.nan)
            for k in range(12, len(self.M)):
                w = self.PE[max(0, k - 24):k]
                ok = (np.isfinite(w).sum(axis=0) >= 12)
                med[k, ok] = np.nanmedian(w[:, ok], axis=0)
            return {
                "基本": self.stock() & (self.AV >= 300) & np.isfinite(self.PX),
                "殖利率5%": self.YLD >= 0.05, "殖利率6%": self.YLD >= 0.06, "殖利率7%": self.YLD >= 0.07,
                "5年均殖利率5%": self.AVGY >= 0.05,
                "殖利率不超過10%": self.YLD <= 0.10,
                "連配5年": self.YEARS >= 5, "連配10年": self.YEARS >= 10,
                "本益比12以下": self.PE <= 12, "本益比15以下": self.PE <= 15, "本益比20以下": self.PE <= 20,
                "本益比比自己2年便宜": self.PE <= med,
                "配息率90%以下": pay <= 0.9, "配息率40～90%": (pay >= 0.4) & (pay <= 0.9),
                "填息率60%": (self.FILL >= 0.6) & (self.NFILL >= 3), "填息率80%": (self.FILL >= 0.8) & (self.NFILL >= 3),
                "沒大砍股利": self.CUT == 0,
                "營收沒衰退": self.REV >= 0,
                "年線上": self.PX >= self.MA240,
                "波動低30%": self.VOL <= 0.30, "波動低25%": self.VOL <= 0.25,
                "股價淨值比2以下": self.PB <= 2,
            }

    # ---------- 存股高息版挑股規則（週報 hy_weekly.py 與回測共用） ----------
    RULE = ["基本", "殖利率5%", "殖利率不超過10%", "連配5年", "本益比15以下", "配息率40～90%", "沒大砍股利", "營收沒衰退"]

    def rule(self):
        """→ (符合條件, 排序分數)：分數＝殖利率排名＋低波動排名（越高越前面）"""
        C = self.conds()
        m = C[self.RULE[0]].copy()
        for k in self.RULE[1:]:
            m &= C[k]

        def pct_rank(x):
            y = np.where(np.isfinite(x), x, -1e18)
            return np.argsort(np.argsort(y, axis=1), axis=1) / x.shape[1]
        return m, pct_rank(self.YLD) + pct_rank(-self.VOL)

    # ---------- ① 每檔抱 1 年 ----------
    def picks_stat(self, mask, score, n=10, hold=250, k0=None):
        k0 = self.start() if k0 is None else k0
        b = self.idx["0050"]
        rows = []
        for k in range(k0, len(self.M)):
            t = self.M[k]
            if t + 1 + hold >= len(self.D):
                break
            for j in self.top(mask, score, k, n):
                o = self.O[t + 1, j]
                if not np.isfinite(o):
                    continue
                e = t + 1
                first = self.CF[e, j] / o  # 買進當天
                tr = first * self.TR[e + hold, j] / self.TR[e, j] - 1 - COST
                br = self.TR[e + hold, b] / self.TR[e, b] - 1
                cash = sum(c for i, c, p, q in self.ev.get(j, []) if e < i <= e + hold) / o
                rows.append((self.D[t], tr, br, cash))
        out = {}
        for name, sel in (("全部", lambda d: True), ("前段", lambda d: d < "2023"), ("後段", lambda d: d >= "2023")):
            x = [r for r in rows if sel(r[0])]
            if not x:
                continue
            a = np.array([r[1] for r in x])
            out[name] = {"n": len(x), "win": float((a > 0).mean()), "avg": float(a.mean()), "med": float(np.median(a)),
                         "beat": float(np.mean([r[1] > r[2] for r in x])), "cash": float(np.mean([r[3] for r in x])),
                         "bench": float(np.mean([r[2] for r in x])), "worst": float(np.percentile(a, 5))}
        return out

    def top(self, mask, score, k, n):
        ok = np.where(mask[k] & np.isfinite(score[k]))[0]
        return ok[np.argsort(-score[k, ok], kind="stable")][:n]

    def start(self):
        return next(k for k, t in enumerate(self.M) if self.D[t] >= "2018-12")

    # ---------- ② 組合 ----------
    def port(self, mask, score, n=10, every=3, k0=None, keep=2.0):
        """每 every 個月換股：原本持股還在前 n×keep 名就續抱（減少換股），掉出去才換"""
        k0 = self.start() if k0 is None else k0
        S = len(self.codes)
        w = np.zeros(S)
        cash = 1.0
        eq, ds = [], []
        nxt = {self.M[k] + 1: k for k in range(k0, len(self.M), every) if self.M[k] + 1 < len(self.D)}
        hold = []
        turn = 0.0
        for t in range(self.M[k0] + 1, len(self.D)):
            w = w * (1 + self.R[t])
            if t in nxt:
                k = nxt[t]
                ranked = list(self.top(mask, score, k, int(n * keep)))
                new = [j for j in hold if j in ranked]
                for j in ranked:
                    if len(new) >= n:
                        break
                    if j not in new:
                        new.append(j)
                total = w.sum() + cash
                tgt = np.zeros(S)
                for j in new:
                    tgt[j] = total / n
                trade = np.abs(tgt - w).sum() / 2
                turn += trade / total
                cash = total - tgt.sum() - trade * COST
                w, hold = tgt, new
            eq.append(w.sum() + cash)
            ds.append(self.D[t])
        st = curve(ds, eq)
        st["turn"] = turn / ((len(eq)) / 250)
        return st

    def bench(self, code, k0=None):
        k0 = self.start() if k0 is None else k0
        j = self.idx[code]
        t0 = self.M[k0] + 1
        first = np.where(np.isfinite(self.C[:, j]))[0][0]
        t0 = max(t0, first + 5)
        return curve(self.D[t0:], self.TR[t0:, j] / self.TR[t0, j])


def curve(ds, eq):
    eq = np.asarray(eq, dtype=float)
    days = (dt.date.fromisoformat(ds[-1]) - dt.date.fromisoformat(ds[0])).days
    cagr = lambda a, b, n: (b / a) ** (365.25 / n) - 1 if n > 200 else None
    out = {"from": ds[0], "cagr": cagr(eq[0], eq[-1], days), "dd": float((eq / np.maximum.accumulate(eq) - 1).min())}
    cut = next((i for i, d in enumerate(ds) if d >= "2023"), 0)
    out["front"] = cagr(eq[0], eq[cut], (dt.date.fromisoformat(ds[cut]) - dt.date.fromisoformat(ds[0])).days) if cut else None
    out["back"] = cagr(eq[cut], eq[-1], (dt.date.fromisoformat(ds[-1]) - dt.date.fromisoformat(ds[cut])).days)
    yrs, prev = {}, eq[0]
    for i, d in enumerate(ds):
        if i + 1 == len(ds) or ds[i + 1][:4] != d[:4]:
            yrs[d[:4]] = float(eq[i] / prev - 1)
            prev = eq[i]
    out["yrs"] = yrs
    return out


def main():
    d = Data(sys.argv[1], sys.argv[2])
    m, sc = d.rule()
    res = {"rule": d.RULE, "picks": d.picks_stat(m, sc, 10), "port": d.port(m, sc, 10, 3)}
    res["bench"] = {e: d.bench(e) for e in ETFS}
    k0 = next(k for k, t in enumerate(d.M) if d.D[t] >= "2020-07")  # 00878 上市後同期
    res["same_2020_07"] = {"port": d.port(m, sc, 10, 3, k0), **{e: d.bench(e, k0) for e in ETFS[:4]}}
    A = res["picks"]["全部"]
    print("每檔抱 1 年：%d 筆、勝率 %.0f%%、平均 %+.1f%%、實拿殖利率 %.1f%%、贏 0050 %.0f%%" % (A["n"], A["win"] * 100, A["avg"] * 100, A["cash"] * 100, A["beat"] * 100))
    for name, s in [("組合", res["port"])] + list(res["bench"].items()):
        print("%s：年化 %+.1f%%、最大跌幅 %.0f%%" % (name, s["cagr"] * 100, s["dd"] * 100))
    if len(sys.argv) > 3:
        json.dump(res, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

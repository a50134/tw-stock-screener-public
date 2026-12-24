"""比對 r3signal.py 每晚名單和回測條件（rev3_val.py 的 Y＋比自己 2 年本益比便宜）是不是同一批（2026-12-24 上線前測試）"""
import os, sys  # noqa: E401
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rev3_val as RV  # noqa: E402
import r3signal as RS  # noqa: E402
M = RV.Y & RV.VAL["比自己2年本益比便宜"] & RS.B.BASE_OK  # 回測 ev_list 也有均量 500 張這關
T = RS.T
days = [t for t in range(T - 700, T) if M[t].any()][-40:]
hits, pe, R, info = RS.masks(days)
same = diff = 0
for t in days:
    a, b = set(np.nonzero(M[t])[0].tolist()), set(hits[t])
    same += len(a & b); diff += len(a ^ b)
    if a ^ b:
        print(RS.D[t], "只在回測", [RS.CODES[j] for j in a - b], "只在每晚", [RS.CODES[j] for j in b - a])
print("40 個有訊號的日子：兩邊都有 %d 檔次、不一樣 %d 檔次" % (same, diff))
print("最後一個有訊號的日子", RS.D[days[-1]])

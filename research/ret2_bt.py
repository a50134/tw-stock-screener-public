"""research/ret2_bt.py - ret_bt.py 的補充：0050 買進持有年化、同日訊號檔數門檻、訊號日在月內位置（2026-12-15）。用法：python research/ret2_bt.py hist資料夾"""
import sys
sys.argv=[sys.argv[0],sys.argv[1]]
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import ret_bt as R
import idea_bt as I, full_bt as B, kline_bt as K, boll_combo_bt as BC
mc=B.MC; ok=~np.isnan(mc); 
first=np.nonzero(ok)[0][0]; last=np.nonzero(ok)[0][-1]
yrs=(last-first)/250
print("0050 買進持有 %s→%s：%.0f → %.0f，年化 %.1f%%（價格，未含股息）"%(B.D[first],B.D[last],mc[first],mc[last],((mc[last]/mc[first])**(1/yrs)-1)*100))
sig=BC.f_rev&BC.f_eps&(R.C>R.MA20)
ev=I.onsets(K.thin(sig&B.BASE_OK))
by={}
for t,j in ev: by.setdefault(t,[]).append(j)
for th in (2,4,6,8,12,20,30):
    big=[(t,j) for t,js in by.items() if len(js)>=th for j in js]
    nd=sum(1 for t,js in by.items() if len(js)>=th)
    R.rep("同日訊號 ≥%d 檔（%d 個日子）"%(th,nd),big)
big=[(t,j) for t,js in by.items() if len(js)>=8 for j in js]
import collections
yy=collections.defaultdict(list)
for t,j in big:
    r,d=R.sim(t,j)
    if not np.isnan(r): yy[B.D[t][:4]].append(r)
print("同日≥8 各年平均：", {y:(len(v),round(np.mean(v)*100,1)) for y,v in sorted(yy.items())})
dd=collections.defaultdict(list)
for t,j in ev:
    r,d=R.sim(t,j)
    if not np.isnan(r): dd[int(B.D[t][8:10])//8].append(r)
print("訊號日在月內的位置（0=1~7日,1=8~15,2=16~23,3=24~31）：",{k:(len(v),round(np.mean(v)*100,2)) for k,v in sorted(dd.items())})

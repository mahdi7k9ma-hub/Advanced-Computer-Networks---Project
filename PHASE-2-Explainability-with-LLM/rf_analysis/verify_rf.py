"""python verify_rf.py network_flow_phase1_night01.zip
Requires Python 3, numpy, pandas and pyarrow. Reads only, without loading pickled models.
Counts first occurrences for an initially empty unlimited cache with no expiry.
"""
import io,sys,zipfile,hashlib
import numpy as np
import pandas as pd
from pathlib import Path
src=Path(sys.argv[1])
with src.open('rb') as file:
 print('Archive SHA256',hashlib.file_digest(file,'sha256').hexdigest())
z=zipfile.ZipFile(src)
def read(n):
 frame=pd.read_parquet(io.BytesIO(z.read(n))).set_index('row_id')
 assert frame.index.is_unique
 return frame
f=read('data/heldout_flows.parquet')
rank=pd.read_csv(io.BytesIO(z.read('reports/RF_importance.csv'))).sort_values('balanced_mean_abs',ascending=False,kind='stable')
cols=list(rank.feature)
assert len(cols)==len(set(cols))==81
print('Top 10',cols[:10])
known=[int(c.split('_')[1]) for c in cols if c.startswith('Protocol_') and c!='Protocol_other']
for k in known:f['Protocol_'+str(k)]=f.Protocol.eq(k).astype('int8')
f['Protocol_other']=(~f.Protocol.isin(known)).astype('int8')
# All nonfinite values of a feature get the same median and are flagged as imputed.
f=f.replace([np.inf,-np.inf],np.nan)
ps={}
for k,tag in [(81,'full'),(10,'top10')]:
 p=read('reports/RF_'+tag+'_predictions.parquet').loc[f.index]
 assert (p.truth==f.Label).all() and (p.prediction==(p.score>=p.threshold)).all() and p.threshold.nunique()==1
 ps[k]=p
 y=p.truth.eq(1);a=p.prediction.eq(1)
 tp,fp,fn,tn=[int(s.sum()) for s in (a&y,a&~y,~a&y,~a&~y)]
 print('RF',k,'threshold',p.threshold.iloc[0],'TP FP FN TN',tp,fp,fn,tn,'P R F1',tp/(tp+fp),tp/(tp+fn),2*tp/(2*tp+fp+fn))
A,B=[ps[k].prediction.eq(1) for k in (81,10)]
masks={'Test':A|~A,'RF10 alerts':B,'RF81 alerts':A,'Intersection':A&B,'Union':A|B}
# Exact grouping of recorded feature values before display rounding. Validation:
# The saved score and threshold, when appended, do not split any input group.
for k in (81,10):
 v=f[cols[:k]]
 ids=v.groupby(cols[:k],sort=False,dropna=False).ngroup()
 assert ids.notna().all() and ids.nunique()==len(v.drop_duplicates())
 p=ps[k]
 assert pd.DataFrame(dict(group=ids,score=p.score,threshold=p.threshold)).drop_duplicates().shape[0]==ids.nunique()
 for name,mask in masks.items():
  g=f.loc[mask,'Label'].groupby(ids[mask]).agg(['size','sum'])
  n=int(mask.sum());u=len(g)
  mixed=g[(g['sum']>0)&(g['size']>g['sum'])]
  print(k,name,'N, unique, repeats, repeat %, mixed groups, mixed rows, minority errors:',n,u,n-u,round(100*(n-u)/n,5),len(mixed),mixed['size'].sum(),np.minimum(mixed['size']-mixed['sum'],mixed['sum']).sum())
  if name=='RF10 alerts' and k==10:print(mixed.assign(benign=mixed['size']-mixed['sum']).sort_values('size',ascending=False).to_string(index=False))
  if name!='Test':
   # Verify that formatting the values as in the Phase 2 prompt cannot merge these groups.
   vv=v[mask].drop_duplicates()
   shown=vv.apply(lambda c:c.map(lambda x:format(x,'.9g')))
   print('distinct at prompt precision',len(shown.drop_duplicates()),'imputed cells',vv.isna().sum().sum())
print('Projection only, without refitting intermediate detectors')
for k in (81,60,40,30,20,15,10,5):
 print(k,'unique on test / alert union',len(f[cols[:k]].drop_duplicates()),len(f.loc[A|B,cols[:k]].drop_duplicates()))

"""Offline cross-checks for the published tables. Python 3.10+, standard library."""
from pathlib import Path
from collections import Counter
import csv, math, statistics, json
root = Path(__file__).resolve().parent
def read(path):
    with (root/path).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
p='phase1/reports/'
metrics=read(p+'test_metrics.csv')
summary={r['variant']:r for r in read('phase2/LSPR24_GPT6_Direct_Summary.csv')}
assert len(metrics)==8 and len(summary)==9
ids=[]; allrows=[]; votes={}
g='GPT_6_Codex__'
def check(rows,s):
    for k in ('Explanation_Correctness','Groundedness','Feature_Consistency','Verdict_Agreement'):
        avg=statistics.mean(float(r[g+k]) for r in rows)
        assert math.isclose(avg,float(s['agreement' if k=='Verdict_Agreement' else k]),abs_tol=1e-10)
    assert sum(int(r[g+'Verdict_Agreement']) for r in rows)==int(s['exact_matches'])
for m in metrics:
    tag=m['variant']; model=tag.split('_')[0]
    tp,tn,fp,fn=[int(m[k]) for k in ('TP','TN','FP','FN')]
    assert tp+fn==25575 and tn+fp==335179
    for k,v in dict(F1=2*tp/(2*tp+fp+fn),Precision=tp/(tp+fp),Recall=tp/(tp+fn),FPR=fp/(tn+fp),Accuracy=(tp+tn)/360754).items():
        assert math.isclose(float(m[k]),v)
    top=[r[model] for r in read(p+'top10_by_model.csv')]
    assert top==[r['feature'] for r in sorted(read(p+model+'_importance.csv'),key=lambda r:-float(r['balanced_mean_abs']))[:10]]
    assert Counter(r['label'] for r in read(p+model+'_signed_SHAP.csv'))=={'0':500,'1':500}
    rows=read('phase2/datasets/'+tag+'.csv')
    ids.append({r['Sample_ID'] for r in rows})
    assert len(rows)==len(ids[-1])==500
    assert set(Counter((r['True_Label'],r['Prediction']) for r in rows).values())=={125}
    fields={k[7:] for k in rows[0] if k.startswith('Value__')}
    assert len(fields)==int(m['inputs']) and fields=={k[6:] for k in rows[0] if k.startswith('SHAP__')}
    if len(fields)==10: assert fields==set(top)
    for r in rows:
        assert r['LLM_Explanation'] and r['LLM_Reasoning'] and r[g+'Evidence_Reason']
        assert int(r[g+'Verdict_Agreement'])==(r['LLM_Verdict']==r[g+'Verdict'])
        assert not r['Expert_Opinion']
    check(rows,summary[tag])
    votes[tag]=Counter(r['LLM_Verdict'] for r in rows)
    allrows.extend(rows)
assert len(set.union(*ids))==1154 and len(set.intersection(*ids))==249
check(allrows,summary['All'])
votes['All']=Counter(r['LLM_Verdict'] for r in allrows)
for nb in (root/'notebooks').glob('*.ipynb'):
    assert json.loads(nb.read_text())['nbformat']==4
if __name__=='__main__':
    print('Verified 8 variants, 4,000 reviews, 1,154 flows, 249 shared flows.')
    print(votes['All'])

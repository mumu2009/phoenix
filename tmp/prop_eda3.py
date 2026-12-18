import pandas as pd, numpy as np, sys, io, glob, os, re
sys.stdout=io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
RAW=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\raw\modelscope_datafactory\datafactory'
# raw duplicate check: same book_id twice in one day?
dups=[]
for d in sorted(glob.glob(os.path.join(RAW,'run_*'))):
    g=glob.glob(os.path.join(d,'fanqie_rank_*.csv'))
    if not g: continue
    df=pd.read_csv(g[0],encoding='utf-8-sig')
    c=df['book_id'].value_counts()
    dups.append((os.path.basename(d), int((c>1).sum()), len(df)))
print('fanqie run, dup book_ids, rows:', dups[:6], '... total runs', len(dups))
print('max dups per run:', max(d[1] for d in dups))

p=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\panel.parquet'
df=pd.read_parquet(p)
for b in ['fanqie_rank','modelscope_datasets','douyin_hot']:
    g=df[df.board==b].sort_values(['item_id','date'])
    g['dt']=g.groupby('item_id')['date'].diff().dt.days
    g['lr']=np.log(g['primary'].where(g['primary']>0)).groupby(g['item_id']).diff()/g['dt']
    g=g.dropna(subset=['lr'])
    print(b,'pairs',len(g),'median lr/day %.4f'%g.lr.median(),'p10 %.4f'%g.lr.quantile(.1),'p90 %.4f'%g.lr.quantile(.9),
          'neg frac %.3f'%(g.lr<0).mean(), 'mean %.4f'%g.lr.mean(), 'sd %.4f'%g.lr.std())
# modelscope negative steps detail
m=df[df.board=='modelscope_datasets'].sort_values(['item_id','date'])
for iid in ['MotionDecode','RecreationBench','arxiv-complete']:
    s=m[m.item_id==iid][['date','primary','secondary']]
    print(iid); print(s.head(3).to_string()); print(s.tail(3).to_string())

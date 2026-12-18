import pandas as pd, numpy as np, sys, io, json
sys.stdout=io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
p=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\panel.parquet'
df=pd.read_parquet(p)
df=df[df.board.isin(['fanqie_rank','modelscope_datasets','douyin_hot'])].copy()
df=df.sort_values(['board','item_id','date'])
g=df.groupby(['board','item_id'])
df['nd']=g['date'].shift(-1); df['nv']=g['primary'].shift(-1)
df['dt']=(df['nd']-df['date']).dt.days
pair=df.dropna(subset=['nv'])
pair=pair[(pair.primary>0)&(pair.nv>0)&(pair.dt<=3)].copy()
pair['r']=np.log(pair.nv/pair.primary)/pair.dt
bad=pair[pair.r.abs()>1.0]
print('pairs before exclusion',len(pair),'excluded |r|>1:',len(bad))
print(bad[['board','item_id','date','primary','nv','dt','r']].to_string())
pair=pair[pair.r.abs()<=1.0]
out={}
# EP1 fanqie
f=pair[pair.board=='fanqie_rank']
out['EP1']={'train':int((f.date<=pd.Timestamp('2026-11-19')).sum()),'test':int((f.date>=pd.Timestamp('2026-11-20')).sum()),
            'items_train':int(f[f.date<=pd.Timestamp('2026-11-19')].item_id.nunique()),'items_test':int(f[f.date>=pd.Timestamp('2026-11-20')].item_id.nunique())}
# EP2 pooled cut 11-16
out['EP2']={'train':int((pair.date<=pd.Timestamp('2026-11-15')).sum()),'test':int((pair.date>=pd.Timestamp('2026-11-16')).sum())}
print(json.dumps(out,indent=1))
print('by board totals', pair.board.value_counts().to_dict())
print('r stats by board'); print(pair.groupby('board')['r'].describe().to_string())
# cold start: items first seen in test window (fanqie)
fs=df.groupby(['board','item_id'])['date'].min()
pair['first']=pair.set_index(['board','item_id']).index.map(fs)
pair['cold']=pair['first']>=pd.Timestamp('2026-11-20')
print('fanqie test cold-start pairs', int(((pair.board=='fanqie_rank')&(pair.date>=pd.Timestamp('2026-11-20'))&pair.cold).sum()))
# douyin persistence
d=df[df.board=='douyin_hot'].copy()
d['re']=g['date'].shift(-1).reindex(d.index)
d['reapp']=((d['re']-d['date']).dt.days==1).astype(int)
print('douyin reappear rate',round(d['reapp'].mean(),4),'n',len(d))
print('douyin train/test by 11-08/11-09', int((d.date<=pd.Timestamp('2026-11-08')).sum()), int((d.date>=pd.Timestamp('2026-11-09')).sum()), 'pos test',int(d[d.date>=pd.Timestamp('2026-11-09')].reapp.sum()))

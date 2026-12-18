import pandas as pd, numpy as np, json
p=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\panel.parquet'
df=pd.read_parquet(p)
print(df.dtypes)
print(df.groupby('board').agg(rows=('item_id','size'), items=('item_id','nunique'), days=('date','nunique')))
for b in ['fanqie_rank','modelscope_datasets']:
    g=df[df.board==b].sort_values(['item_id','date'])
    d=g.groupby('item_id')['primary'].diff()
    print(b,'neg deltas:',int((d<0).sum()),'zero:',int((d==0).sum()),'pos:',int((d>0).sum()),'nan:',int(d.isna().sum()))
g=df.sort_values(['board','item_id','date'])
gap=g.groupby(['board','item_id'])['date'].diff().dt.days
print(pd.crosstab(g['board'], gap.fillna(-1)))
d0=df[df.board=='douyin_hot']
print('douyin hot_value desc', d0['primary'].describe().to_dict())
print(d0[['date','text','rank','primary']].head(3).to_string())
# next-day pairs count under various split dates for cumulative boards
cum=df[df.board.isin(['fanqie_rank','modelscope_datasets'])].copy()
cum=cum.sort_values(['board','item_id','date'])
cum['nd']=cum.groupby(['board','item_id'])['date'].shift(-1)
cum['nv']=cum.groupby(['board','item_id'])['primary'].shift(-1)
cum['dt']=(cum['nd']-cum['date']).dt.days
pairs=cum.dropna(subset=['nv'])
print('pairs total',len(pairs), 'by dt', pairs['dt'].value_counts().to_dict())
for cut in ['2026-11-01','2026-11-05','2026-11-08','2026-11-10']:
    print(cut,'train',int((pairs.date<pd.Timestamp(cut)).sum()),'test',int((pairs.date>=pd.Timestamp(cut)).sum()))
print('date range pairs', pairs.date.min(), pairs.date.max())

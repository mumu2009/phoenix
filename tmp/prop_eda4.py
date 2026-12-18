import pandas as pd, numpy as np, sys, io
sys.stdout=io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
p=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\panel.parquet'
df=pd.read_parquet(p)
df=df[df.board.isin(['fanqie_rank','modelscope_datasets','douyin_hot'])].copy()
df=df.sort_values(['board','item_id','date'])
g=df.groupby(['board','item_id'])
df['nd']=g['date'].shift(-1); df['nv']=g['primary'].shift(-1)
df['dt']=(df['nd']-df['date']).dt.days
pair=df.dropna(subset=['nv'])
pair=pair[(pair.primary>0)&(pair.nv>0)&(pair.dt<=3)]
print('pairs dt<=3:',len(pair))
by= pair.groupby([pair.date.dt.date,'board']).size().unstack(fill_value=0)
by['tot']=by.sum(axis=1)
print(by.to_string())
tot=by['tot'].sum()
cum=by['tot'][::-1].cumsum()[::-1]
for d,c in cum.items():
    if 0.30*tot < c < 0.42*tot: print('candidate cut',d,'test pairs',c,'of',tot)
# first-seen dates per item
first=df.groupby(['board','item_id'])['date'].min().rename('first_seen').reset_index()
print(first.groupby([first.first_seen.dt.date,'board']).size().unstack(fill_value=0).tail(20).to_string())
print('items total',len(first))

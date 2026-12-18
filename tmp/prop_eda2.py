import pandas as pd, numpy as np, sys, io
sys.stdout=io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
p=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\panel.parquet'
df=pd.read_parquet(p)
f=df[df.board=='fanqie_rank'].sort_values(['item_id','date']).copy()
f['d']=f.groupby('item_id')['primary'].diff()
bad=f[f['d']<0]
print('neg examples items:',bad['item_id'].nunique())
for iid in bad['item_id'].head(3):
    s=f[f.item_id==iid][['date','text','meta','primary','secondary']]
    print(s.to_string())
print('--- douyin text sample ---')
print(df[df.board=='douyin_hot'][['text']].head(5).to_string())
print('--- zhihu ---'); print(df[df.board=='zhihu_hot'][['text']].head(2).to_string())
print('--- modelscope top ---')
ms=df[df.board=='modelscope_datasets'].sort_values(['item_id','date'])
print(ms.groupby('item_id').agg(n=('date','size'),v0=('primary','first'),v1=('primary','last')).sort_values('n',ascending=False).head(8).to_string())
print('--- fanqie categories ---')
print(f['meta'].value_counts().head(12).to_dict())
print('--- douyin tags ---')
print(df[df.board=='douyin_hot']['meta'].value_counts().head(10).to_dict())

import numpy as np, json, sys, io
sys.stdout=io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
P=r'E:\079\v6.0Alixander\phoenix\doc\v10.1\memetic_data\propagation\features_ep2.npz'
d=dict(np.load(P,allow_pickle=True))
names=json.loads(str(d['names']))
tr=d['train'].astype(bool); y=d['y'].astype(float)
X=d['P'].astype(float); fn=names['P']
mu,sd=X[tr].mean(0),X[tr].std(0); sd[sd==0]=1
Z=(X-mu)/sd
Ztr,ytr=Z[tr],y[tr]
yc=ytr-ytr.mean()
coef,*_=np.linalg.lstsq(Ztr,yc,rcond=None)
for n,c in sorted(zip(fn,coef),key=lambda t:-abs(t[1]))[:12]: print('%+8.3f  %s'%(c,n))
pred=Z@coef+ytr.mean()
print('pred range test',pred[~tr].min(),pred[~tr].max())
print('y range test',y[~tr].min(),y[~tr].max())
err=(y-pred)
i=np.argsort(-np.abs(err[~tr]))[:5]
te=np.flatnonzero(~tr)
for j in te[i]:
    print('ERR %.2f y=%.4f pred=%.3f board=%d lnv=%.2f rank=%.1f text=%s'%(err[j],y[j],pred[j],d['board'][j],X[j,3],X[j,4],str(d['text'][j])[:30]))
print('train pred range',pred[tr].min(),pred[tr].max())
print('test unique dates',len(np.unique(d['date_idx'][~tr])))

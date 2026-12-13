"""Render the GBM tables for the doc: per-cell GBM base/full, ridge base, and group shares."""
import json
import numpy as np
import pandas as pd

g = pd.DataFrame(json.load(open(r'results\gbm_cells.json', encoding='utf-8')))
a = pd.DataFrame(json.load(open(r'results\audit_cells.json', encoding='utf-8')))
a = a[(a.target == 'raw') & a.identified.astype(bool)][['board', 'split', 'horizon', 'r2_FP']]
m = g.merge(a, on=['board', 'split', 'horizon'], how='left')
lines = ['| board | split | h | n test | ridge F+P | GBM F+P | GBM + all covariates | '
         'GBM \u2212 ridge | extra covariates |',
         '|---|---|---:|---:|---:|---:|---:|---:|---:|']
for _, r in m.iterrows():
    lines.append('| %s | %s | %d | %s | %.4f | %.4f | %.4f | %+.4f | %+.4f |'
                 % (r.board, r.split, int(r.horizon), f'{int(r.n_test):,}',
                    r.r2_FP, r.gbm_r2_base, r.gbm_r2_full,
                    r.gbm_r2_base - r.r2_FP, r.gbm_extra_covariates))
open(r'results\gbm_table.md', 'w', encoding='utf-8').write('\n'.join(lines))

agg = {}
for _, r in g.iterrows():
    for k, v in r.importance.items():
        agg.setdefault(k, []).append(v['share'])
lines2 = ['| feature group | mean importance share | max over cells |',
          '|---|---:|---:|']
for k, v in sorted(agg.items(), key=lambda x: -np.mean(x[1])):
    lines2.append('| `%s` | %.3f | %.3f |' % (k, np.mean(v), np.max(v)))
open(r'results\gbm_importance.md', 'w', encoding='utf-8').write('\n'.join(lines2))

print('cells:', len(g))
print('mean gbm_extra:', round(float(g.gbm_extra_covariates.mean()), 5))
print('max gbm_extra:', round(float(g.gbm_extra_covariates.max()), 5),
      'at', g.loc[g.gbm_extra_covariates.idxmax(), ['board', 'split', 'horizon']].to_dict())
print('min gbm_extra:', round(float(g.gbm_extra_covariates.min()), 5),
      'at', g.loc[g.gbm_extra_covariates.idxmin(), ['board', 'split', 'horizon']].to_dict())
print('mean gbm-ridge:', round(float((g.gbm_r2_base - m.r2_FP).mean()), 4))
print('by horizon gbm-ridge:', (g.gbm_r2_base.values - m.r2_FP.values).round(4).tolist())
print(open(r'results\gbm_table.md', encoding='utf-8').read())
print(open(r'results\gbm_importance.md', encoding='utf-8').read())

import pandas as pd

r = pd.read_csv(r'results\audit_rows.csv')
resid = ['length_chars', 'length_tokens', 'digit_density', 'punct_density', 'cjk_ratio',
         'entity_count', 'emoji', 'hashtag', 'mention', 'weekend', 'rank_decile',
         'prior_runs']
c = r[(r.clears.astype(bool)) & (r.kind == 'vsFP') & (r.group.isin(resid))].copy()
c = c.sort_values(['target', 'board', 'group', 'dp'], ascending=[False, True, True, False])
print('rows', len(c), 'raw', int((c.target == 'raw').sum()), 'idio',
      int((c.target == 'idio').sum()))
lines = ['| target | board | split | h | covariate | \u0394R\u00b2 | 95 % CI | k |',
         '|---|---|---|---:|---|---:|---|---:|']
for _, x in c.iterrows():
    lines.append('| %s | %s | %s | %d | `%s` | %+.4f | [%+.4f, %+.4f] | %d |'
                 % (x.target, x.board, x.split, int(x.horizon), x.group, x.dp, x.lo, x.hi,
                    int(x.k)))
open(r'results\clears_table.md', 'w', encoding='utf-8').write('\n'.join(lines))
print('\n'.join(lines))

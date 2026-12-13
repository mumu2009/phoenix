import ast
p = r'scripts\a4_formula.py'
s = open(p, encoding='utf-8').read()
s = s.replace(
    'def curves(df, seed_col="seed_id", gen_col="gen", ret4_col="ret4"):',
    'def curves(df, seed_col="seed_id", gen_col="gen", ret_col="retention", scale=1.0):')
s = s.replace(
    '''                v[gg[gen_col].astype(int).values - 1] = \\
                    gg[ret4_col].astype(float).values / 4.0''',
    '''                v[gg[gen_col].astype(int).values - 1] = \\
                    gg[ret_col].astype(float).values / scale''')
s = s.replace('cvB = curves(cr, seed_col="payload", ret4_col="ret4")',
              'cvB = curves(cr, seed_col="payload", ret_col="kept", scale=4.0)')
s = s.replace('cr["ret4"] = cr.kept.astype(float)\n', '')
open(p, 'w', encoding='utf-8').write(s)
ast.parse(s)
print('ok')

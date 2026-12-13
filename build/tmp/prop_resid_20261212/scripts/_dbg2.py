import pandas as pd
p = r"E:\079\v6.0Alixander\phoenix\build\tmp\corpus_diversity_20261212\results\cells.csv"
d = pd.read_csv(p)
print(d.columns.tolist())
print(d.head(3).to_string())
print(d.dtypes.to_dict())
print(len(d))

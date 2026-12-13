import pandas as pd, numpy as np, json, sys, os
sys.path.insert(0, r'scripts')
import a4_formula as F

cr = pd.read_json(r"E:\079\v6.0Alixander\phoenix\build\tmp\corpus_diversity_20261212\results\rows_scored.jsonl", lines=True)
print(cr.phase.value_counts().to_dict())
print(cr.variant.value_counts().to_dict())
print(pd.crosstab(cr.model, cr.temperature))
print("gens per cell (min):", cr.groupby(["model","corpus","temperature"]).gen.max().min())
g = cr[(cr.phase=="main") & (cr.variant=="base")]
print("cell count", g.groupby(["model","corpus","temperature"]).ngroups)
print("gen counts per cell:")
print(g.groupby(["model","corpus","temperature"]).gen.nunique().value_counts().to_dict())
pubc = pd.read_csv(r"E:\079\v6.0Alixander\phoenix\build\tmp\corpus_diversity_20261212\results\cells.csv")
print(pubc.dtypes[["model","corpus","temperature"]].to_dict())
print(pubc.groupby("model").temperature.unique().to_dict())

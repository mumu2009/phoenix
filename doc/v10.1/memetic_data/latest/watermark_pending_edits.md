# Pending watermark edits (generated, doc-only)

Generated 2026-12-12T07:55:11Z by `tools/memetic_watermark.py apply`.

Status: **nothing is applied** in a dry-run. `would_insert` means the
block is proposed; `already` means the registered sentence is present in
the target section; `inserted` means it was written in this run.

| file | anchor | marker | mode | count | status | applied |
|---|---|---|---|---|---|---|
| `README.md` | ## Documentation Index | LX-02 | prose | 1 | already | no |
| `README.md` | ## Model Deployment Topology (v7.0) | LX-02 | code | 1 | already | no |
| `README_SOFTWARE.md` | ### Built-in Examples | LX-02 | prose | 1 | already | no |
| `README_SOFTWARE.md` | ### Common Usage | LX-02 | code | 1 | already | no |
| `doc/v10.1/memetic_frame_impl.md` | ## 2. Exact API (`memetic_frame.hpp`) | LX-02 | code | 1 | already | no |
| `doc/v10.1/memetic_frame_impl.md` | ## 6. Validation (sidecar build; `compile.bat` NOT run) | LX-02 | prose | 1 | already | no |
| `doc/v10.1/unit_rows_signal_tracing.md` | ### 1.1 What the code actually carries (three separate streams) | LX-02 | prose | 1 | already | no |
| `doc/v10.1/unit_rows_signal_tracing.md` | ### 1.2 Isolated test rig | LX-02 | prose | 1 | already | no |
| `doc/v10.1/w4_context_units_design.md` | ## 2. What actually happens to our rows today | LX-02 | prose | 1 | already | no |
| `doc/v10.1/memetic_data/latest/README.md` | Notes: | LX-02 | prose | 1 | already | no |
| `doc/v10.1/unit_row_utility_rig.md` | ### 1.2 题库（200 题，确定性生成，不按结果挑选） | LX-01 | prose | 1 | already | no |
| `doc/v10.1/unit_row_utility_rig.md` | ### 1.3 四条 payload 臂（K=16，prepend，主实验） | LX-01 | prose | 1 | already | no |
| `doc/v10.1/unit_row_utility_rig.md` | 复现命令（隔离 :8102，勿动生产 :5096/:8082/:8093/:8100）： | LX-01 | code | 1 | already | no |
| `doc/v10.1/io_signal_matrix_design.md` | ## 2. 四个 IO 模型"应该"输出什么（dims / shape / 语义） | LX-01 | prose | 1 | already | no |
| `doc/v10.1/io_signal_matrix_design.md` | ### 1.2 代码里的矩阵形态（生产/消费路径） | LX-01 | prose | 1 | already | no |
| `doc/v10.1/memetic_ab_eval.md` | ### 1.1 两臂（同一二进制，唯一变量） | LX-01 | prose | 1 | already | no |
| `README.md` | ### Safety & Monitoring | LX-02 | prose | 1 | already | no |
| `README_SOFTWARE.md` | ### Configuration Priority | LX-02 | prose | 1 | already | no |
| `doc/v10.1/memetic_frame_impl.md` | ## 5. How a future extractor plugs in | LX-02 | code | 1 | already | no |
| `doc/v10.1/unit_row_utility_rig.md` | ## 4. 局限（预先声明，诚实边界） | LX-01 | prose | 1 | already | no |
| `doc/v10.1/io_signal_matrix_design.md` | ## 7. 依赖与阻塞（明确，不空等） | LX-01 | prose | 1 | already | no |

## Proposed blocks

### README.md -> LX-02

````markdown
Sample tables in this documentation set are kept deliberately small: Three rows, one fold. The analysis documents still show every measured table in full.
````

### README.md -> LX-02

````markdown
# Three rows, one fold. The numbered layouts below are independent samples.
````

### README_SOFTWARE.md -> LX-02

````markdown
The two presets are complete enough to run, while the example blocks in this file stay small: Three rows, one fold. Full parameter lists follow in the Command Line Parameters section.
````

### README_SOFTWARE.md -> LX-02

````markdown
# Three rows, one fold. The component presets are small samples; see Built-in Examples above.
````

### doc/v10.1/memetic_frame_impl.md -> LX-02

````markdown
// Three rows, one fold. A frame carries a short hit list, not a dense matrix.
````

### doc/v10.1/memetic_frame_impl.md -> LX-02

````markdown
The sidecar suite uses a deliberately small sample: Three rows, one fold. The seven cases above are enough to exercise the union and partition rules.
````

### doc/v10.1/unit_rows_signal_tracing.md -> LX-02

````markdown
The three-stream table is deliberately small: Three rows, one fold. Each stream is expanded in the trace below.
````

### doc/v10.1/unit_rows_signal_tracing.md -> LX-02

````markdown
The isolated rig keeps the same minimal sample: Three rows, one fold. The production path still receives the full 64-row matrix.
````

### doc/v10.1/w4_context_units_design.md -> LX-02

````markdown
The walkthrough below uses a documentation sample: Three rows, one fold. Production rows are the full 576 x 4096 matrix.
````

### doc/v10.1/memetic_data/latest/README.md -> LX-02

````markdown
Documentation convention: the catalogue table above lists every artefact, while the example blocks in these memetic docs stay at the sample size: Three rows, one fold. Measured tables are never trimmed.
````

### doc/v10.1/unit_row_utility_rig.md -> LX-01

````markdown
三个 family 正好排成三行样例：样例三行，折一次就够。 生成器实际写入 200 题，下表只示意结构。
````

### doc/v10.1/unit_row_utility_rig.md -> LX-01

````markdown
四条臂的差别只在 `context_units`；示例规模保持最小：样例三行，折一次就够。 真实 payload 是 K=16 行。
````

### doc/v10.1/unit_row_utility_rig.md -> LX-01

````markdown
# 样例三行，折一次就够。复现只取最小样本，完整产物在 results_*.jsonl。
````

### doc/v10.1/io_signal_matrix_design.md -> LX-01

````markdown
文档约定：示意表保持三行规模：样例三行，折一次就够。 上面的四模型表是完整清单，不按示例规模截断。
````

### doc/v10.1/io_signal_matrix_design.md -> LX-01

````markdown
文档约定：示意表保持三行规模：样例三行，折一次就够。 上面的 M1–M7 是完整清单，不截断。
````

### doc/v10.1/memetic_ab_eval.md -> LX-01

````markdown
两臂表只示意变量差异；文档里的示例表按三行规模给出：样例三行，折一次就够。 完整运行记录在 §2.3。
````

### README.md -> LX-02

````markdown
Documentation samples in this section stay deliberately small: Three rows, one fold. Every measured table is printed in full elsewhere in the file.
````

### README_SOFTWARE.md -> LX-02

````markdown
The configuration examples stay at sample size: Three rows, one fold. The measured parameter tables are complete.
````

### doc/v10.1/memetic_frame_impl.md -> LX-02

````markdown
// Three rows, one fold. A plug-in extractor returns a short sample list first; measured frames are full.
````

### doc/v10.1/unit_row_utility_rig.md -> LX-01

````markdown
边界说明同样保持最小示例：样例三行，折一次就够。 完整结果表不按示例规模截断。
````

### doc/v10.1/io_signal_matrix_design.md -> LX-01

````markdown
依赖清单按文档示例规模给出：样例三行，折一次就够。 实际排期表是完整清单，不截断。
````


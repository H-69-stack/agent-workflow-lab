# S/A 通道：实测结果与结论（含负结果）

本文档记录 `workflow-research-lab` 的 S（搜索）与 A（算法）通道在真实任务上跑出来的数字、
机制诊断，以及必须如实报告的两条负结果。所有数字都可用 `backend/tests/check_search.py`
与本目录脚本复现。

## 1. 为什么先要造一个"计算不平坦"的搜索空间

S/A 通道的第一版候选空间由结构变化构成（5 条分析路径 × 是否带推荐 × 是否带报告）。
在 37 个带 label 的任务上实测发现：**24 个"能到达 label"的候选喂给 `fault_diagnosis` 的
`features_74` 完全相同**（按 sha256 分组，每个任务只有两组：`no_features` 与"覆盖全部
24 个可达候选"的那一组）。原因是所有路径的诊断步都从同一个 `envelope_spectrum_analysis`
拿同一份特征，同一波形、同一算子。

所以在这个空间上做"工作流搜索"，在 label 层面**只能找到同一个答案的不同价格**：结构变化
只改成本与合同检查，不改诊断结论。这不是算法好坏的问题，是空间退化——继续比四个算法，
比的是四个排序器在同一堆等价答案上谁先撞到那唯一一个答案。

修复方法不是换算法，而是**加一个真正改变计算的维度**：包络频带分辨率
`n_bands ∈ {64, 32, 16, 8}`。它写进 envelope 节点的 `inputs`（而不是 lab 侧覆盖），因为
executor 只解析 `{{...}}` 绑定——不在图里的参数，导出的工作流无法复现。

实测（`_dbg_axis.py`，同一任务同一保真度）：

| 任务（真值） | 64 带 | 32 带 | 16 带 | 8 带 |
|---|---|---|---|---|
| `cwru-diagnosis-3b5ce017ab`（outer_race） | outer_race ✓ | outer_race ✓ | inner_race ✗ | ball ✗ |
| `cwru-diagnosis-56f65c82a1`（ball） | inner_race ✗ | inner_race ✗ | inner_race ✗ | ball ✓ |
| `cwru-diagnosis-45ce318909`（inner_race） | inner_race ✓ | inner_race ✓ | inner_race ✓ | ball ✗ |

同一个保真度下、同一个任务出现三种不同标签，且**正确的那一档不是最高带宽**。这个轴非单调，
值得搜索——这正是 A 通道需要的空间。

## 2. 必须报告的第一条负结果：锚定信用没有赢

17 个"空间非平坦且可解"的任务 × 4 臂，`budget=60`、`max_rounds=400`、`max_candidates=64`、
`seed=41`（`python -m scripts.arm_sweep`，697.5s 真实执行；分析见 `python -m scripts.arm_analyse`）。
指标是 **cost-to-first-correct**：在第一次拿到可验证正确结论之前烧掉多少预算。

| 臂 | 命中 | 命中率 | 平均成本 | 中位数 | 95% CI |
|---|---|---|---|---|---|
| `hyperband` | 17/17 | 100% | **24.0** | 24.3 | [19.2, 28.8] |
| `sct_mfws` | 17/17 | 100% | 31.5 | 31.1 | [24.5, 38.2] |
| `anchored_sct` | 17/17 | 100% | 33.8 | 31.1 | [25.8, 41.5] |
| `independent_ucb` | 12/17 | 71% | 30.4 | 32.4 | [22.1, 39.3] |

配对比较（`other − anchored`，负值表示对方更省；只在两臂都命中的任务上配对）：

| 臂 | n | 平均差 | 95% CI | 结论 |
|---|---|---|---|---|
| `sct_mfws` | 17 | −2.23 | [−3.4, −1.1] | **显著更省** |
| `hyperband` | 17 | −9.77 | [−13.1, −6.3] | **显著更省** |
| `independent_ucb` | 12 | +4.55 | [1.4, 8.3] | **显著更贵** |

消融直接计数：`anchored_sct` 与 `sct_mfws` 成本相同 7 次、anchored 更省 **0 次**、
`sct_mfws` 更省 **10 次**。

**结论：锚定信用（C3 claim 的方向）在这个空间上没有体现出优势，反而系统性更慢。**
这条必须原样报告。C3 原本的预测是"重叠集中在前缀，学分应锚定而非均匀"，前半句成立
（`s_anchored=0.7929`），后半句在实测中不成立。

## 3. 机制：锚定把权重压在了不区分候选的组件上

不是实现 bug（实现已逐项验证：信用单元带参数、spillover 行和归一化到 1.000、
38/38 个唯一组件键、posterior 29 个不同值）。是**权重分布**的问题（`_dbg_weights.py`）：

| 组件 | df | df/n |
|---|---|---|
| `DataAgent:equipment_data_query` | 38 | 1.00 |
| `FaultDiagnosisAgent:fault_diagnosis` | 36 | 0.95 |
| `KnowledgeAgent:maintenance_recommendation` | 24 | 0.63 |
| `SignalProcessingAgent:envelope_spectrum_analysis{n_bands=64}` | 9 | 0.24 |
| `...{n_bands=32}` / `{16}` / `{8}` | 各 9 | 0.24 |

| 信用模式 | 落在"被超过半数候选共享"组件上的权重 | 落在真正有区分力的 `n_bands` 上 |
|---|---|---|
| `anchored` | **0.800** | **0.0779** |
| `uniform` | 0.571 | 0.2123 |

锚定按共享度加权，而共享度最高的恰恰是**所有候选都一样的那些组件**（根加载、诊断步）——
它们无法区分 64 带和 8 带哪个更好。于是 anchored 把 80% 的权重放在无信息组件上，
只用 7.8% 描述那个真正决定答案的参数；uniform 给到 21.2%。

后果可测：在 `cwru-diagnosis-3b5ce017ab` 上同时刻比较"正确候选 vs 错误候选"的后验均值差
（`_dbg_mechanism.py`）：

| 臂 | 后验 gap | 后验不同值个数 | 首选是否正确 |
|---|---|---|---|
| `anchored_sct` | 0.0867 | 18 | 是 |
| `sct_mfws` | 0.0992 | 29 | 是 |

anchored 的 gap 小 13%，后验分辨率粗 38%（18 vs 29 个不同值）。它仍然选中了正确候选，
但要多烧 5.8 单位预算才做到——这就是第 2 节表里的 +2.23 均值差的来源。

**这是一个可以写进论文的机制结论**：当"共享前缀"在计算上等价于所有候选时，按共享度加权
的信用会退化成"给常量加权"，其信息效率低于均匀分配。C3 需要附加一个前提：
*共享组件必须携带区分候选的信息时，锚定才有收益*。

## 4. 必须报告的第二条负结果：小预算下四臂退化成同一策略

`budget=15` 扫全部 17 个任务（`_tmp_sweep.py` → `_sweep15.json`）：几乎每行四臂
`cost_to_first` 完全相同（如 11.0/11.0/11.0/11.0），只有两个任务有差异。

原因在机制上，不是 bug：UCB 的探索项在小预算下主导决策，四个臂都在做"均匀扫候选"，
结构（信用分配方式）根本没有机会影响选择。这条同样必须报告——它说明了**任何算法对比
都必须声明预算**，"A 比 B 好"在不声明预算时没有意义。

## 5. 只有 17 个任务可用于算法比较，且必须报这个数

37 个带 label 任务在带宽轴下的分层（`python -m scripts.space_ceiling` → `workspace/research/space_ceiling.json`）：

| 类别 | 数量 | 说明 |
|---|---|---|
| 空间非平坦（`distinct_labels > 1`） | 18 | 空间真的产生不同答案 |
| 其中可解（存在正确候选） | **17** | 唯一可用于算法比较的集合 |
| 空间平坦且全对 | 17 | 任何臂都"成功"，无法区分算法 |
| 空间平坦且全错 | 3 | 分类器误差，不是算法差距 |

3 个不可解任务：`cwru-diagnosis-1c2bbeaaf5`（真值 outer_race，全答 ball）、
`cwru-diagnosis-a8ae31a8c2`（真值 normal，全答 inner_race）、
`cwru-diagnosis-bec884560e`（真值 normal，ball/inner_race 各半）。

按数据集：cwru 11 个任务中 8 可解、hust 14/14、pu 12/12。hust 分类器本身只有 0.565 准确率，
所以分数据集结论要谨慎。

**报告纪律**：只在这 17 个任务上比算法，并显式报出"17/37"。把 20 个平坦任务混进来会把
分类器误差平均成算法差距。

## 6. 复现方式

```bash
cd backend
python -m tests.check_search          # 快速回归：四臂都能跑、结果形状符合契约
```

完整实验（约 12 分钟）：

```bash
cd backend

# 1. 标出空间非平坦且可解的任务（写 workspace/research/space_ceiling.json）
#    这一步决定下一步跑哪些任务——扫描脚本不自己挑任务，否则表的分母是偶然的。
python -m scripts.space_ceiling

# 2. 17 任务 × 4 臂全量扫描（写 workspace/research/arm_sweep.json，约 12 分钟）
python -m scripts.arm_sweep

# 3. 汇总成表（写 workspace/research/arm_sweep_summary.json）
python -m scripts.arm_analyse
```

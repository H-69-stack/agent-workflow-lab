# S（空间）与 A（算法）通道方案

> 本文是"留个补订"的方案文档，不是已实现说明。当前 `POST /api/experiments/search`
> 返回 501，接口形状已经固定，实现留待下一阶段。写这份文档的目的是：下一阶段动手的人
> 不需要重新做研究设计，只需要按这里的口径写代码。

---

## 1. 目标与判据（来自 v3 文档，A 段）

**A 段要回答**：在"锚定"的学分分配下，不同搜索算法哪个更省成本地找到好工作流。

对比四臂：

| 臂 | 全称 | 角色 |
|---|---|---|
| Anchored-SCT | 锚定版结构化信用传递 | 提案算法 |
| SCT-MFWS | 结构化信用传递 + 多保真工作流选择 | 消融 1：去掉锚定 |
| Hyperband | 多臂 Bandit 早停 | 基线 |
| Independent-UCB | 逐组件独立 UCB | 消融 2：去掉结构 |

**通过判据**：扫 `s ∈ [0, 1]`（重叠度，见下），配对 bootstrap 95% CI 不含 0。

**数据事实（已测，本系统已有）**：
- 候选空间每个任务 32 个候选（24 个能到达 `label`）。
- 保真阶梯 6 档，F5 是参考，F4 是免费午餐（flip=0、regress=0、cost 0.25×）。
- 主系统 205 个产物只有 4 个被消费，重叠集中在**前缀**（`time_series_data` 43 消费者、
  `raw_signal` 19、`frequency_features` 1、`signal_features` 1）——这是"锚定而非均匀"的动机。

---

## 2. C3 claim 的重述（为什么是"锚定"）

> "重叠集中在前缀，学分应锚定而非均匀。"

均匀分摊会让共享前缀的贡献被稀释。锚定是把结构学分**集中**到那些被多个候选共享的前缀
节点上，因为前缀是"谁用了都值钱"的部分；后缀（leaf）才是区分度所在，给它们独立 UCB。

成本比期望值 `≈ (1 − s) + s/k`，其中 `s` 是重叠度、`k` 是共享分支数。相图横轴 `s`
**非单调**：`s ≈ 0.5–0.7` 最省，`s` 太高时反弹（太多共享会让搜索失去区分度）。

---

## 3. 接口形状（已经是固定契约，勿改）

```
f(候选空间, 保真阶梯, 预算) -> (选中候选, 观测序列, 决策序列)
```

对应 HTTP：

```
POST /api/experiments/search
{
  "task_id": "...",            # 单任务搜索（第一阶段）
  "task_limit": 40,            # 多任务时扫多少
  "budget": 30.0,              # 总预算，单位 = fidelity.estimated_cost 之和
  "max_rounds": 20,
  "seed": 41,
  "algorithm": "anchored_sct"  # sct_mfws | hyperband | independent_ucb
}
```

返回 `SelectionResult`（`contracts.py` 已有数据类骨架）：

```
{
  "experiment_id": "...",
  "selected_candidate_id": "...",
  "stop_reason": "budget_exhausted | max_rounds_exhausted | search_space_exhausted | converged",
  "total_cost": ...,
  "rounds": [...],            # 每轮的观测 + 决策 + 后验
  "component_credits": [...], # 锚定后的学分分配
  "eliminated_candidates": [...]
}
```

> 现在 `app.py` 里 `search` 路由返回 501 时已经带上这段形状说明；实现时**不要改**形状，
> 因为前端 `ExperimentDetail` 和论文表都按它写。

---

## 4. 实现顺序（按依赖，不能跳步）

1. **成本归因口径（先定，否则账对不上）**
   - 执行成本 = `fidelity.estimated_cost`（low=1、high=4，沿用主系统口径）。
   - LLM 提议成本 = 一次 `POST /api/llm/mutations` 的 token 成本，**必须**记进所属臂的
     轮次预算。现在 `llm.py` 的 `Ledger` 已按进程记，但**未按臂归因**；主系统
     `run_comparison.py` 里的 `LLMLedger` 是参考实现。
2. **锚定学分**：`lab/credit.py`（尚不存在）——把 `component_ids()` 的前缀共享关系算成
   结构学分。输入是候选集 + 观测，输出 `component_credits`。`candidates.mutate()` 已提供
   三种结构邻居（删节点 / 插 `spectral_peak_pick` / 改接 FFT 直连诊断），是邻居生成器。
3. **四个算法**：`lab/selector.py`（SCT-MFWS 已在主系统，但本系统要重写一份只用
   `contracts.py` 契约的版本）+ `anchored_sct`（在 SCT-MFWS 上加锚定学分）。
4. **`run_search_experiment`**：替换 `experiments.py` 里现在的 `NotImplementedError`，
   复用 `ExperimentRunner` 的后台线程 + SSE + `prune_events`。
5. **前端**：`ExperimentDetail` 增加 search 通道的展示（后验排序、采集决策分解、
   学分热力图——这三个 tab 在 v0.1 设计里已经预留，只是 search 数据没接上）。

---

## 5. 必须继承的纪律（这是本系统成立的根基，实现时不得放松）

1. **确定性可复现**：同 seed 同候选池必得同 `candidate_id`（`candidates.enumerate_space`
   已经保证）。搜索的随机数只允许来自显式 `seed`。
2. **LLM 只提议、不写图**：`llm_mutation.propose()` 已经实现封闭菜单 + 五类拒绝。
   搜索循环里接受一个提议后，改图的是 `Action.apply`（确定性），模型生成的 DAG 永远
   不直接执行。
3. **保真通道读 label 通道**：搜索里对每个候选的"好坏"用 `label_outcome`，不是
   `raw_utility`（后者混入合同检查，会把"喂了差数据"当"工作流变差"）。
4. **成本账可归因**：每一分预算花在"哪一轮、哪个候选、哪个臂、执行还是 LLM"都要能回答，
   否则四臂对比表无法写。

---

## 6. 风险与已知难点

- **hust 分类器只有 0.565**，会让基于它的搜索结论带噪。方案：搜索主实验用 cwru + pu，
  hust 单独报告并带 caveat。
- **单任务 vs 多任务**：第一阶段先单任务（`task_id` 固定），多任务是第二阶段——
  跨任务迁移学分需要先有"组件在任务间是否可迁移"的判据，这本身是一个开放问题。
- **样本量**：n=37 才可信。搜索实验如果只跑 6 个任务，只能当冒烟，不能写论文。

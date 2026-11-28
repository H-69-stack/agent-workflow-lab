# 层级架构与数据分层

本文回答用户优化拍板第 10 条：**"希望该系统是有层级、有架构的，并且有着自己对应的各个数据的库。"**
也把优化之后安全、性能、白化三个改动在架构里的位置讲清楚。

---

## 1. 四层架构

```
┌───────────────────────────────────────────────────────────────────┐
│  L4  展示层 (presentation)                                         │
│       frontend/src/   Vue 3 + ECharts(按需) + 手写 SVG DAG          │
│       职责：只读数据、发命令；不含任何信号处理或判定逻辑              │
└───────────────────────────────┬───────────────────────────────────┘
                                │ HTTP / SSE (Bearer token 可选)
┌───────────────────────────────▼───────────────────────────────────┐
│  L3  应用层 (application)                                          │
│       backend/lab/app.py   FastAPI 路由 + 中间件                     │
│       backend/lab/security.py  鉴权 / 限流 / 审计                    │
│       backend/lab/experiments.py  M/F 通道编排（后台线程）            │
│       职责：把请求翻译成领域动作、编排长任务、守护边界                │
└───────────────┬───────────────────────────────┬───────────────────┘
                │ 领域服务                       │ 只读
┌───────────────▼───────────────┐  ┌────────────▼───────────────────┐
│  L2  领域层 (domain)           │  │  L1  适配层 (adapter，只读)      │
│  candidates.py   确定性枚举     │  │  registry.py  主系统注册表      │
│  executor.py     拓扑执行+trace │  │  taskset.py   任务集            │
│  evaluation.py   四值判定       │  │  classifiers.py 已训练分类器   │
│  fidelity.py     保真阶梯+闸门  │  └────────────────────────────────┘
│  export.py       回插翻译+校验  │
│  llm.py          模型客户端      │
│  llm_mutation.py 封闭动作提议    │
└───────────────┬────────────────┘
                │ 底层确定性能力（无 I/O、无 LLM）
┌───────────────▼───────────────────────────────────────────────────┐
│  L0  能力层 (kernel)                                                │
│       kernel.py   8 个 numpy/scipy 能力 + FidelityContext            │
│       contracts.py 纯数据契约（回插形状的唯一定义）                  │
└───────────────────────────────────────────────────────────────────┘
```

**依赖方向只允许从上往下。** 领域层不 import 应用层，能力层不 import 任何人；
适配层只被领域层消费，方向固定为 `domain → adapter`，绝不反向。这是"能轻易插回主系统"
的结构保证：主系统只出现在 L1 适配层，替换它（或换另一个主系统）不需要动 L2/L3/L4。

### 关键规则

1. **能力层无 I/O、无 LLM、确定性。** 被测量的是工作流结构与评测保真，能力层若引入
   LLM 噪声或磁盘时序，会把被测量污染掉。`kernel.py` 的 docstring 里写着这条理由。
2. **契约是唯一真相。** `contracts.py` 只放数据类，不含行为。回插形状（`WorkflowGraph`、
   节点字段）在这里定义，`export.py` 与 `app.py` 都从它读，避免两处各写一份。
3. **适配层只读、不 import 业务代码。** `registry.py`/`taskset.py`/`classifiers.py` 只解析
   主系统的声明式文件（YAML/JSON/joblib），绝不 `from magent_main import ...`。
   例外只有 `tests/check_import.py`，且那段在临时目录里操作。

---

## 2. 数据分层（"各自的数据的库"）

本系统**不共享主系统的数据库**。主系统有它自己的 28 表 `phm_tasks.db`；本系统有自己
独立的 `workspace/lab.db`（SQLite WAL 单文件）。两者唯一的交互是 L1 适配层**只读**地
消费主系统的声明式资产。

| 数据 | 归属 | 位置 | 读写 |
|---|---|---|---|
| 运行时状态（实验/候选/观测/事件/产物/审计） | **本系统独占** | `workspace/lab.db` | 本系统读写 |
| 任务集 | 主系统，本系统只读 | `WRL_TASKSET`（默认主系统内） | 只读 |
| 已训练分类器（量具） | 主系统，本系统只读 | `WRL_CLASSIFIERS` | 只读，**绝不重训** |
| 导出件（回插 JSON） | **本系统独占** | `workspace/exports/` | 本系统写、主系统读 |
| 图表缓存 | **本系统独占** | `workspace/cache/` | 本系统读写 |
| LLM key 与费率 | 本系统 | `.env`（不入库、不入 git） | 运行时读 |

### `lab.db` 六张表的分层语义

| 表 | 层 | 语义 | 关键约束 |
|---|---|---|---|
| `experiments` | 应用层 | 一次 M 或 F 实验的元数据与终态 summary | `kind ∈ {instrument,fidelity,search}` |
| `candidates` | 领域层 | 进入实验的候选工作流（payload 是图 JSON） | `PRIMARY KEY(experiment_id, candidate_id)` |
| `observations` | 领域层 | 单次「候选 × 保真档 × 任务」的执行评分 | `level_id` + `fidelity_rank` 双列 |
| `events` | 应用层 | 实验生命周期事件（SSE 回放的源） | `PRIMARY KEY(experiment_id, seq)`，终态后裁剪到 20000 行 |
| `artifacts` | 应用层 | 回插导出件（payload 是主系统 workflow JSON） | 导出时写 |
| `audit_log` | 安全层 | 写请求 + 鉴权/限流拒绝的审计 | 读请求不记 |

**"各自的数据的库"的实质**：研究数据（候选、观测、事件）与安全数据（审计）分开成表；
量具与任务集留在主系统、绝不复制进 lab.db——复制会造成两处真相，历史实验就不可比了。

---

## 3. 安全层（应用层的前置，对应"能给别人访问"）

`security.py` 提供三件套，全部在 L3 入口处生效：

1. **鉴权**：单 bearer token（`WRL_AUTH_TOKEN`）。不配置 = 开放模式（本机科研），配置 =
   token 模式（给别人访问）。`/api/health` 永远豁免，便于探活。
2. **限流**：per-IP 内存滑动窗口（60 秒窗口，`WRL_RATE_LIMIT_PER_MINUTE`）。单 worker
   进程内即全量，粗粒度挡滥用；不替代前置代理，README 已说明。
3. **审计**：所有 POST/PUT/DELETE 与所有鉴权/限流拒绝落 `audit_log` 表。读请求不记
   （避免审计表被浏览刷爆）。审计是 best-effort——写失败绝不让业务请求失败。

CORS 从 `*` 收敛为白名单（默认两个前端端口），`allow_credentials=True`。

---

## 4. 性能层（回应 cProfile 实测的热点）

| 改动 | 位置 | 为什么 |
|---|---|---|
| 信号 `lru_cache(128)` | `executor._load_signal` | F 通道 37×6 次执行反复读同一 `.npy`；波形只读、约 35MB，进程级 LRU 永不脏 |
| 向量化 `np.round` | `executor._small` | 原逐元素 `round()` 被 cProfile 测出 191808 次调用 |
| ECharts 按需引入 | `useECharts.ts` | `ExperimentDetail` chunk 从 1132 KB 降到 625 KB |
| events 表裁剪 | `store.prune_events` + `experiments._guarded` | 终态后只留最新 20000 行，回应主系统 18 GB 日志教训 |

---

## 5. 白化（展示层）

`styles.css` 的 `:root` 变量是唯一色板来源，`useECharts.ts` 导出 `theme`/`palette` 供图表
复用，`DagView.vue` 与各视图的 SVG/图表硬编码色已替换为浅色值。**新增图表颜色一律走
`palette`，不要再散落十六进制**，否则下次换主题又是 62 处 grep。

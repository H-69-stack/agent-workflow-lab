# 工作流研究实验室 (Workflow Research Lab)

一个**独立的**科研系统，用来研究"Agent 工作流应该长什么样、评测该做多保真"。
它从智能排故系统（`../magent-main`）抽离出来，只读地用它的注册表、任务集和已训练分类器，
产出的工作流可以直接导出成主系统 `POST /api/v1/workflows` 接受的 JSON。

四条通道 **M（尺子）/ F（保真）/ S（空间）/ A（算法）** 全部打通。S/A 的四臂对比跑过
17 个任务，拿到一张有区分度的表，也拿到两条必须原样报告的负结果——见 `docs/sa-results.md`。

> **第一次用这个系统，先读 [`docs/usage-guide.md`](docs/usage-guide.md)**：
> 19 张真实运行截图，逐页讲"点哪里、看到的数是什么意思、哪些坑不要踩"。
> 本文档讲**为什么这样做**，使用指南讲**具体怎么操作**。

---

## 1. 为什么会有这个系统

原系统的评测结论不可用，原因不是模型不够好，而是**量具没验过**：

- `diagnosis` 类任务 37/37 全部 `blocked`——诊断节点的模型硬门（`MODEL_REQUIRED`）把它挡在
  step_3，于是所有诊断任务的成功率都是 0，看起来像"工作流全坏"，其实是量具没有读数。
- 已有的 5 臂对比实验（`single / random / sct_mfws / aflow / aflow_llm`）每臂 n=1，
  全部 `task_score_mean=0.75`、`label_coverage=0.0`——没有一条结论经得起读。
- 想跑上千次候选评估就不能用主系统的执行器：`UnifiedWorkflowExecutor` 冷启动约 113 秒
  （能力发现要遍历仓库、加载注册表）。优化器付不起这个钱。

所以这里的顺序是 **先立尺子、再造空间、最后比算法**。M 段回答"量具还行不行"，F 段回答
"便宜的量具还能不能信"，这两段不过，后面比任何算法都没有意义。

---

## 2. 核心发现（本系统已经跑出来的）

37 个带 label 的 diagnosis 任务 × 6 档保真 = 222 次真实执行，17.5 秒：

| 档 | 算子 | 成本 | label 准确率 | Spearman rho | flip | regress | CR | F 闸门 |
|---|---|---|---|---|---|---|---|---|
| F0 | `decimate_naive` | 0.25× | **0.297** | 0.629 | 0.784 | 0.595 | 0.738 | 不过 |
| F1 | `decimate_antialias` | 0.30× | **0.459** | 0.430 | 0.649 | 0.459 | 0.677 | 不过 |
| F2 | `skip_demodulation` | 0.45× | **0.432** | 0.489 | 0.595 | 0.459 | 0.146 | 不过 |
| F3 | `coarsen_bands` | 0.70× | **0.541** | 0.510 | 0.432 | 0.351 | 0.115 | 不过 |
| F4 | `time_window` | 0.25× | **0.838** | 0.937 | **0.000** | **0.000** | 0.015 | **过** |
| F5 | `none`（参考） | 1.00× | **0.838** | 1.000 | 0.000 | 0.000 | 0.000 | 基线 |

三条能写进论文的事实：

1. **同等成本，选错削减轴要付 0.54 准确率。**
   F0 和 F4 都花 0.25×，一个掉到 0.297、一个保持 0.838。差别不在"削多少"，在**削哪根轴**。

2. **降采样跨越了 Hilbert 解调，这才是伤害的来源。**
   抗混叠救不了它（F1 只有 0.459）：把 1–4 kHz 的共振载波带折叠进包络带之后，
   解调跑的是一段载波已经消失的信号。这是"保真必须保序、且就近施加"的实测证据，
   也**否证了"保真阶梯单调"这个默认假设**——F2（成本 0.45×）比 F3（成本 0.70×）
   更便宜但更差，所以本系统把 `assumed_monotone` 显式设为 `False`。

3. **F4 是免费午餐。**
   只保留 1/4 时长、不改采样率：判定与全保真完全一致（flip=0、regress=0、准确率同为 0.838），
   成本 0.25×。注意它在 utility 上与 F5 有 2/37 任务的微小差异——那不是 bug，
   是合同检查（`spectrum_band_edge`）确实看到更短的记录，**正说明尺子是活的**；
   所以"免费午餐"的判据是 label 判定一致，不是 utility 逐位相等。

> 这些数字可以一条命令复现：`python demo/run_demo.py`（见第 6 节）。

### S/A 通道的头条数字（17 个任务 × 4 臂，预算 60）

先说清楚为什么只有 17 个任务：37 个带 label 的任务里，有 19 个的**整个候选空间给出同一个
标签**（所有路径喂给 `fault_diagnosis` 的特征完全相同），在那些任务上搜索只能比较价格、
不能比较质量；剩下的 18 个里 1 个无解。所以算法对比只在 **17/37** 上做，且必须写明分母。

| 臂 | 命中 | 平均 cost-to-first-correct | 95% CI |
|---|---|---|---|
| `hyperband` | 17/17 | **24.0** | [19.2, 28.8] |
| `sct_mfws`（去锚定消融） | 17/17 | 31.5 | [24.5, 38.2] |
| `anchored_sct`（本研究主张） | 17/17 | 33.8 | [25.8, 41.5] |
| `independent_ucb`（去结构消融） | 12/17 | 30.4 | [22.1, 39.3] |

配对差值（对方 − anchored，负=对方更省，只在双方都命中时配对）：`sct_mfws` **−2.23**
CI [−3.4,−1.1]、`hyperband` **−9.77** CI [−13.1,−6.3]、`independent_ucb` **+4.55** CI [1.4,8.3]。

**两条负结果，不包装：**

1. **锚定信用没有赢。** 同一个空间上，均匀分摊的 `sct_mfws` 比锚定的 `anchored_sct` 平均快
   2.23 个单位；10 个任务上 `sct_mfws` 更省、7 个持平、**anchored 更省 0 个**。机制实测：
   锚定按共享度加权，而共享度最高的是所有候选都一样的组件（根加载、诊断步），它把 80% 的
   权重放在这些无区分力的前缀上、只给真正决定答案的包络带宽 7.8%（uniform 是 21.2%）。
   C3 的成立需要一个附加前提：**共享组件本身必须携带区分候选的信息**。
2. **预算太小，四臂退化。** 预算 15 时四臂的 cost-to-first 几乎逐任务相同——UCB 探索项
   主导，结构还没机会影响决策。所以任何 A 通道对比都必须声明预算；本系统的默认 60/400
   是实测出来的（30/20 时轮数上限在所有任务上先于预算绑定，四臂花掉一模一样的钱）。

> 完整机制诊断、信用权重分布、复现命令：`docs/sa-results.md`。

---

## 3. 架构

```
workflow-research-lab/
├── backend/lab/
│   ├── config.py        路径与环境变量；主系统位置可覆盖（WRL_MAIN_SYSTEM）
│   ├── contracts.py     回插契约与数据类（纯数据、无行为）
│   ├── kernel.py        8 个真实能力（numpy/scipy 实现，无 LLM、确定性）
│   ├── fidelity.py      6 个保真算子 + 阶梯 + rho/Kendall/flip/CR + F 闸门
│   ├── classifiers.py   只读加载主系统已训练的分类器（量具，绝不重训）
│   ├── evaluation.py    镜像主系统的四值判定 pass/fail/blocked/undetermined
│   ├── registry.py      只读适配主系统注册表（44 技能双轨 + 169 工具 + 10 Agent）
│   ├── taskset.py       只读加载 74 个任务（其中 37 个可评分）
│   ├── candidates.py    确定性枚举候选空间（同输入必得同 candidate_id）
│   ├── executor.py      拓扑序执行 + 逐节点 trace
│   ├── store.py         SQLite 持久化（实验/候选/观测/事件/产物/审计）
│   ├── credit.py        信用单元（含字面参数）+ 文档频率 + 溢出行归一化
│   ├── selector.py      S/A：四臂策略、标定、后验、学习曲线、配对比较
│   ├── experiments.py   M / F / S-A 三个通道的编排
│   ├── export.py        导出成主系统工作流 JSON + 契约校验
│   ├── llm.py           同济端点客户端（重试、账本、永不回显 key）
│   ├── llm_mutation.py  封闭动作菜单 + 模型提议校验（模型不写图）
│   ├── security.py      鉴权 / 限流 / 审计（三件套，默认开放）
│   ├── app.py           FastAPI，32 条路由，含 SSE
│   └── serve.py         启动入口
├── frontend/src/        Vue 3 + ECharts 研究界面（5 个视图，白色主题）
│   ├── styles.css       全部 CSS token（--surface-*、--text-*、--series-* …）与组件类
│   ├── tokens.ts        canvas 侧唯一允许出现色值字面量的地方（含 :root 的 fallback 副本）
│   ├── format.ts        数字/时间/事件文案唯一入口（百分比、U+2212、—/n/a/未命中）
│   ├── workspaceLayout.ts  可开关布局编辑模式（拖动换位/缩放/折叠，按 route 持久化）
│   └── components/      DagView（手写 SVG）、EventTimeline（分页 200 条）、
│                        WorkspacePanel（可重排卡片）、LayoutTools（布局工具栏）
├── backend/tests/       7 个检查脚本（python -m tests.run_all）
├── backend/scripts/     3 个复现脚本（空间上限 → 四臂扫描 → 汇总）
├── demo/run_demo.py     一条命令跑通 M+F 并打印结论
└── docs/
    ├── usage-guide.md   使用指南：逐页操作 + 19 张真实截图（docs/guide/*.jpg）
    ├── design-system.md 视觉唯一事实来源：色彩/字号/间距/表格/徽章/图表参数
    ├── ux-spec.md       交互规范：导航、表单、空态、错误、验收清单
    ├── architecture.md  层级架构与数据分层
    ├── sa-roadmap.md    S/A 原计划与被否决的两条
    ├── sa-results.md    S/A 实测结果（含两条负结果与机制诊断）
    └── guide/           使用指南引用的 19 张截图（jpg，由真实页面截取）
```

> 改颜色要改两处：`frontend/src/styles.css` 的 `:root`（权威）与 `frontend/src/tokens.ts`
> 的 fallback（canvas 读不到 `var()`）。两者不一致不会报错，只会在别人的机器上静默换色，
> 所以 `tokens.ts` 的文件头写了这条，且验收脚本会逐条比对。

### 为什么能力层要重实现而不是 import 主系统

主系统执行器冷启动 113 秒，而优化器要上千次评估；mock 掉能力又会让数字失去意义。
所以这里按主系统 `skills/<name>/schema.json` 的 I/O 契约**重实现**信号处理能力
（真实的 numpy/scipy，不是 stub）。**无 LLM 是故意的**：本研究测的是工作流结构与评测保真，
能力层必须确定性、免费、可复现，否则 LLM 噪声会污染被测量。

### 为什么保真削减施加在"能力消费数据处"

`equipment_data_query` 是唯一触碰波形、也是唯一施加 `FidelityContext` 的节点。
F4 能成为免费午餐、F0 会毁掉谱线，这个差别只有在"数据在什么时刻被削减"这一层才存在。
文档里那句话就是这里的核心设计：**where you reduce matters more than how much.**

---

## 4. 六个可视化

| 视图 | 回答什么问题 |
|---|---|
| **保真阶梯** | 每档的 rho（柱）+ 逐任务翻转率（折线），带 F 闸门参考线与逐档明细表 |
| **翻转矩阵** | 6×6 两两档位的 label 翻转率热力图。对角线必然 0；F4↔F5 全 0 是免费午餐的直接读法 |
| **成本—准确率** | 散点，同成本两点之间的距离就是"选错削减轴"的代价 |
| **逐任务 utility 分布** | 箱线。看分布而不是只看均值——均值会被合同检查抬高，会得出"降保真几乎无损"的错结论 |
| **逐任务审计** | 任务 × 档位的判定矩阵，每一格是 `pass/fail/blocked`，可逐条追 |
| **事件时间线** | 实验产生的事件类型分布，全部落库、刷新可重放 |
| **DAG 交互图** | 候选工作流的节点图，节点按"能否回插"上色（绿=主系统有对等技能，黄=没有） |
| **回插导出** | 导出件 JSON + issues 分级（error/warning/info）+ 能力映射 + 被丢弃的绑定 + 导入命令 |
| **模型提议** | 封闭动作菜单 + 模型选中的动作/理由/预期效果 + 种子图与子图并排 + token 与延迟 |
| **四臂成本对比** | 首次可验证正确之前的成本（横向柱）。命中率不足 100% 的臂标红——它没有可比的成本，不是"更便宜" |
| **配对森林图** | 每臂相对 `anchored_sct` 的配对差值 + 95% CI；区间跨 0 或配对不足都如实标注 |
| **学习曲线** | 横轴是累计花费：蓝线=策略相信的最高后验，绿线=实际已找到正确。两者之间的水平距离就是"它信错了多久" |
| **后验排序** | 单个 (任务, 臂) 的前 14 个候选后验均值，被选中的那个标绿 |
| **组件信用** | 逐组件的信用与文档频率（灰=共享前缀，紫=有区分力的组件）。这条图就是负结果 1 的证据 |

---

## 4.5 模型提议（DeepSeek-V4.1-Flash @ 同济）

模型只做一件事：**从由图算出的封闭清单里挑一个动作**。改图的是确定性 Python 函数。

这条纪律不是洁癖。如果模型能自由生成 DAG，那"提议有效率"这个指标就没法解释——被拒的
提议里既有模型想错、也有我们没告诉它约束。把菜单做成由当前图算出的枚举，拒绝就只剩
"模型没按清单选"一种含义。

### 菜单为什么必须由代码生成

第一版菜单把 `drop_node n1` 列为合法。n1 是波形加载节点，`n2/n3/n4` 的 inputs 都写着
`{{n1.signal}}`——删掉 n1 之后图结构完全合法（没有悬空 `depends_on`），执行时每个下游
节点静默收到 `None`。

根因是 `depends_on` 与 `{{...}}` 是两件事：前者是排序，后者是数据读取。重挂边只修前者。

现在菜单只列"没有任何节点读它"的节点（`droppable_ids`），`_drop_node_factory` 里还有第二把
锁再查一次 `dangling_references`。37 任务全空间 2479 个动作，没有一个产出坏图
（`tests/check_llm.py` 的 `menu_guard`）。

### 端点的三条约定

- `GET /api/llm/actions` 不出 token。提议被拒时第一个问题总是"菜单空还是模型错"，回答它不该花钱。
- `POST /api/llm/mutations` **不落库、不执行**子图。静默花执行预算会让论文里的成本账无法归因。
- 未配置 key 时 `POST /api/llm/ping` 返回 **503 而不是 500**：客户端没问题，依赖有问题。
  页面上显示成"填 key"的提示，不是栈。

### 使用

```bash
cp .env.example .env        # 然后填 WRL_LLM_API_KEY
cd backend && python -m tests.check_llm     # 菜单守卫 + 一次真实往返 + 5 个坏载荷
```

```bash
curl -s localhost:8100/api/llm/status | python -m json.tool   # 不含 key，只有 sk-12f…ad8c
curl -s -X POST localhost:8100/api/llm/ping | python -m json.tool
curl -s "localhost:8100/api/llm/actions?task_id=<task>" | python -m json.tool    # 免费
curl -s -X POST localhost:8100/api/llm/mutations \
  -H 'Content-Type: application/json' -d '{"task_id":"<task>"}' | python -m json.tool
```

### 关于这个模型的三个实测事实（改代码前请读）

1. **它是推理模型，`thinking={"type":"disabled"}` 被静默忽略**。带上该参数照样报
   `reasoning_tokens`（实测 81–266），所以代码从不宣称已关闭思考。
2. **推理 token 从 `max_tokens` 里扣**。`max_tokens=30` 的结果不是"短答案"，而是
   `finish_reason="length"` 加**空 content**。因此 `MIN_COMPLETION_BUDGET = 512` 兜底，
   空 content 被记为 `rejection="empty_content"`——这是观测，不是异常。
3. **模型 id 大小写敏感**：`DeepSeek-V4.1-Flash`。写成小写会 400。同济端点共 13 个模型，
   `GET /v1/models` 可列。

---

## 5. 回插机制（最重要交付）

用户要求"算法模型能很轻易地插回原系统"。做法不是让两套代码共享状态，而是**让导出件在主系统里
真的能创建并发布**。

### 5.1 三个问题分开报

- **Translate**：把 lab 的图翻译成主系统 payload。节点引用必须从 `{{n1.signal}}` 改写成
  `{{n1.validated_signal.signal}}`——主系统按节点声明的 `output_key` 取输出再走剩余路径，
  不插入 `output_key` 的话导入后解析成 None、节点静默收到空。
- **Resolve**：每个能力名过一遍主系统注册表。**必须在这里查**，因为主系统的 `create()` 不查
  注册表、只有 `publish()` 才查（`_validate_runtime_dependencies`），错了要等用户点发布才炸。
- **Report**：无法消除的语义漂移按 `error` / `warning` / `info` 报出来，不静默。

### 5.2 两个导出 profile

两套系统把同一物理过程拆得不一样，所以给两个选择而不是假装只有一种正确：

- **`native`**：按主系统自己的能力粒度重组。lab 的 `envelope_spectrum_analysis` +
  `fault_diagnosis` 两节点**融合**成一个 `svm_fault_diagnosis`（因为主系统把包络特征 + SVM 分类
  放在同一个能力里）。可执行性最好，但会丢掉两步之间的保真注入点——这一点写在
  `evidence.fusions` 里，不隐瞒。
- **`structural`**：尽量保持被测图的边与节点语义，主系统没有对等技能的能力会被剔除并记入
  `unmapped`。诚实的不完整。

### 5.3 实测结论

- 导出件在**主系统真实 `create()` + `publish()` 全通过**（7 节点候选，同时触发融合与剔除）。
  验证时把主系统的 `_WORKFLOW_DIR` 重定向到临时目录，不往真实 `config/workflows/` 写 draft。
- 负向对照 9 个用例（未知技能 / 未知 Agent / 非法 ID / 重复节点 / 缺字段 / 非法 risk / 非法
  失败策略 / 成环 / 悬空依赖）**9/9 全部被本系统的 validator 捕获**，且主系统同样拒绝——
  说明校验器不是永远说 OK。
- 导出件的 `status` **永远是 `draft`**：实验产物不该能自己发布，发布必须人工确认。

### 5.4 导入到主系统

```bash
curl -X POST http://127.0.0.1:5000/api/v1/workflows \
  -H "Content-Type: application/json" \
  -d @workspace/exports/<artifact>.json

curl -X POST http://127.0.0.1:5000/api/v1/workflows/<workflow_id>/publish
```

第一条只创建（主系统强制 draft），第二条才校验 Agent/Skill/Tool 是否真实存在。
导出报告里的 `warning` 不阻断发布，是"被告知的漂移"。

---

## 6. 怎么跑起来

```bash
# 依赖（本机 Python 3.11 已装好 fastapi / uvicorn / numpy / scipy / joblib / pyyaml）
pip install -r requirements.txt

# 一条命令看结论（不需要起服务）
cd backend && python -m lab.serve          # 另开一个窗口前，也可以只跑 demo
python demo/run_demo.py                    # 全量 37 任务；--limit 8 用于快速冒烟

# 全部检查（5 个脚本，各自独立进程）
cd backend
python -m tests.run_all

# 后端
cd backend
python -m lab.serve --port 8100            # http://127.0.0.1:8100/docs

# 前端
cd frontend
npm install
npm run dev                                # http://localhost:5273
```

起来之后按 [`docs/usage-guide.md`](docs/usage-guide.md) 走：先看「数据与就绪」页确认
五道门全绿，再回「实验台」发一次实验。

> Windows 上控制台默认 GBK，demo 的中文标题会乱码：先 `$env:PYTHONIOENCODING="utf-8"`。
>
> 前端用 hash 路由（`/#/experiments`），因为构建产物是静态文件、没有 rewrite 规则，
> 这样刷新 `/experiments/<id>` 不会 404。
>
> vite 只监听 `localhost`，`127.0.0.1:5273` 可能连不上——用 `localhost:5273`。

### 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `WRL_WORKSPACE` | `<repo>/workspace` | 运行时状态（SQLite、导出件、缓存） |
| `WRL_MAIN_SYSTEM` | `<repo>/../magent-main` | 主系统位置，只读 |
| `WRL_TASKSET` | `<main>/research/exp/taskset_v1_prepared.json` | 任务集 |
| `WRL_CLASSIFIERS` | `<main>/workspace/research/benchmark/eval_classifiers` | 量具 |
| `WRL_LLM_API_KEY` | 空 | 同济 key；也可以写进 `.env`（见 §12） |
| `WRL_LLM_MODEL` | `DeepSeek-V4.1-Flash` | 模型 id，**大小写敏感** |
| `WRL_LLM_BASE_URL` | `https://agi.tongji.edu.cn/v1` | 端点 |
| `WRL_AUTH_TOKEN` | 空（开放模式） | 填了即为 token 模式，给别人访问时必填 |
| `WRL_CORS_ORIGINS` | 两个前端端口 | 逗号分隔的 CORS 白名单 |
| `WRL_RATE_LIMIT_PER_MINUTE` | `600` | per-IP 滑动窗口限流，0/负钳到 1 |

进程环境变量优先于 `.env` 文件。变量名刻意与主系统的 `LLM_*` 不同：两个系统常在同一 shell 里
启动，同名会被互相覆盖。

---

## 7. 数据与量具

- **任务集**：74 条，其中 **37 条可评分**（`diagnosis` 类，带 `label` 检查）；
  另外 37 条是 `spectrum` 类，故意没有 label 检查——把它们混进分母会虚增覆盖率，
  代码里 `TaskSet.labelled()` 只取带 label 检查的那些。
- **分布**：cwru 22 / hust 28 / pu 24。
- **量具**：主系统已训练的三个 held-out 分类器（按录音切分，评测录音从不进入训练）

  | 数据集 | 类别 | held-out 准确率 | macro-F1 |
  |---|---|---|---|
  | cwru | ball / inner_race / outer_race | 0.871 | 0.851 |
  | pu | healthy / inner_race / outer_race / real_damage | 0.816 | 0.815 |
  | hust | ball / combination / healthy / inner_race / outer_race | **0.565** | **0.465** |

  **hust 明显弱**，所以任何按数据集拆开的结论都必须带这条 caveat；本系统不会掩盖它。

- **候选空间**：每个任务 32 个候选（24 个能到达 `label`，8 个不能）。枚举是**确定性**的：
  同一任务必得同一 `candidate_id`，这是可复现性的前提。

---

## 8. 四值判定与"为什么 utility 不能单独看"

判定词汇表是 `pass` / `fail` / `blocked` / `undetermined`：

- `blocked` 是"上游失败、产物从未产生"，不能算答错——把"工作流坏了"和"工作流答错了"
  混为一谈，会让所有指标失去意义。
- 降保真时 `fs_recorded`、`spectrum_band_edge` **本来就该 fail**（采样率真的变了、频带真的截断了）。
  把它们混进 `raw_utility` 会把"我们故意喂了差数据"报成"这个工作流变差了"。
  所以**保真通道必须读 label 通道**（`evaluation.label_outcome()`），这是 F 段的立身之本。

---

## 9. 已验证 / 未实现

**已验证**

仓库自带 7 个检查脚本，一条命令全跑（`cd backend && python -m tests.run_all`）：

| 脚本 | 回答的问题 |
|---|---|
| `tests/check_ladder.py` | 装配后的管线能否复现独立探针的六档数字 |
| `tests/check_search.py` | 搜索空间是否非退化、四臂是否真的做出不同决策、成本账是否诚实 |
| `tests/check_export.py` | 真实候选能否翻译成合法的导出件（并让损失可见） |
| `tests/check_import.py` | **主系统自己**是否接受它 —— `create()` 与 `publish()` |
| `tests/check_negative.py` | 校验器是否真的说得出"不行"（9 个被改坏的载荷） |
| `tests/check_api.py` | HTTP 接口是否按浏览器的方式工作（含三种拒绝路径 + S/A 通道往返） |
| `tests/check_llm.py` | 封闭动作菜单是否永不出坏图、离单提议是否被拒、未配置是否 503 |

`--no-llm` 可跳过唯一花钱的那项，无 key 时其余六项照跑。`check_search` 只跑 2 个任务、
4 个臂，它是接线检查而不是实验：可发表的 17 任务表来自 `backend/scripts/`，数字记在
`docs/sa-results.md`。

论文数字的复现路径（3 个脚本，按顺序跑，都从 `backend/` 起）：

| 脚本 | 作用 | 产出 |
|---|---|---|
| `scripts/space_ceiling.py` | 定出哪些任务"空间非平坦且至少有一个正确候选"，**扫描脚本不自己挑任务** | `workspace/research/space_ceiling.json` |
| `scripts/arm_sweep.py` | 17 任务 × 4 臂，预算 60 / 轮数 400（约 12 分钟） | `workspace/research/arm_sweep.json` |
| `scripts/arm_analyse.py` | 汇总 + 配对 bootstrap CI + 消融计数 | `workspace/research/arm_sweep_summary.json` |

第一步独立存在是有意的：如果扫描自己挑任务，可发表表格的分母就是偶然结果，谁也看不出
哪些任务被排除在外。

结论：

- 222 次真实执行产出与独立探针脚本几乎一致的数字（两套独立代码、同结论）。
- `npm run build` 通过（`vue-tsc -b && vite build`）。最大的 chunk 是
  `ExperimentDetail` 650 kB（echarts 全量），其余视图 12–15 kB、入口 103 kB。
- 前端按 `docs/design-system.md` 全面重做后，5 个视图 × 全部标签页共 12 张截图
  （1600×1100 @2x）验证，**console error 为 0**；色值收口验收：除 `tokens.ts` 与
  `styles.css` 的 `:root` 外，`frontend/src` 里裸十六进制为 **0**。
- 真实 fidelity 实验 + SSE 逐帧流验证。
- 导出件在主系统真实 `create()` + `publish()` 通过；9/9 负向用例被拦截。
- 参考档缺失时实验直接 `RuntimeError`、API 返回 400——没有基线的阶梯不该静默跑完。

**未实现（有明确理由，不是遗漏）**

- **LLM 提议尚未进入搜索循环**：四臂都是确定性策略，`POST /api/llm/mutations` 仍只回答
  "模型在这里会做什么"，接受结果不落库、不执行。要接进搜索必须先补**按臂归因的 LLM 成本
  口径**（`llm.Ledger` 现在只按进程记），否则四臂的成本表会把模型花销混进执行预算。
- **`s` 相图尚未扫**：`overlap_degree()` 现在给出一个空间级常数（实测 anchored 0.793 /
  uniform 0.629，38 候选空间、任务无关），还没有"人为调 s 再比算法"的扫描。v3 文档里的
  `s≈0.5–0.7` 最优、高 s 端反弹仍然只是待验假设，不是本系统的结论。
- **多保真联合分析**：搜索现在会在不同档位上买观测，但尚未产出"候选 × 保真"的联合表。
- **分类器重训**：量具就是量具，重训会让历史实验不可比。

---

## 10. 已知限制

- **样本量影响 rho**：n=12 与 n=37 的 rho 方向一致但绝对值差别明显（例如 F0 的 rho 从 0.239
  变到 0.629）。写论文请用全量 37，不要用冒烟实验的数字。
- **hust 分类器只有 0.565 准确率**，它会同时压低参考档与降保真档的绝对准确率。结论应主要
  基于 cwru + pu，或明确分数据集报告。
- **`bearing_characteristic_frequencies` 与 `spectral_peak_pick` 在主系统没有 skill 对偶**
  （前者是 `core/phm_methods/diagnosis.py` 里的 method，后者根本不存在）。
  导出时它们被剔除并记入 `unmapped`——这是诚实的做法，不是 bug。
- **日志**：事件全部进 SQLite 行（不是 append-only 大文件），且实验终态后自动裁剪到
  最新 20000 行（`store.prune_events`），已回应主系统 18 GB JSONL 的教训。
- **只在该 17 个任务上报告算法结论**：另外 19 个任务的空间是平坦的（全空间同一标签），
  1 个非平坦但无解。把 37 个一起平均会把分类器误差算成算法差距。
- `ExperimentDetail` 构建产物已从 1.1 MB 降到约 639 KB（ECharts 按需引入），仍超 500 KB
  阈值、有 chunk 警告，无功能影响。
- **限流是进程内的**：`WRL_RATE_LIMIT_PER_MINUTE` 只在单 worker 内生效，多 worker 部署
  需要前置代理（如 nginx）限流；README 已明示它不替代前置代理。

---

## 11. 与主系统的耦合面（只读）

| 面 | 路径 | 用途 |
|---|---|---|
| 技能注册表 | `skills/*/skill_manifest.yaml`（22 legacy）+ `skills/*/manifest.yaml`（22 v2） | 导出时校验技能名 |
| 工具注册表 | `config/tools/*.yaml`（137）+ `tools/imported_phm/*/manifest.yaml`（32） | 导出时校验工具名 |
| Agent profile | `config/agents/*.yaml`（10） | 导出时校验 Agent 名 |
| 工作流模板 | `config/workflows/*.yaml`（4） | 参考 `_api_to_payload` 的字段形状 |
| 任务集 | `research/exp/taskset_v1_prepared.json` | 74 个任务 |
| 量具 | `workspace/research/benchmark/eval_classifiers/*.joblib` | 三个 held-out 分类器 |

**不 import 主系统任何业务代码**（验证脚本除外，且那段只在临时目录里操作）。
主系统路径不存在时，本系统仍能启动，只是导出校验与量具会报不可用。

---

## 12. 架构与安全（本次优化的增量）

- **层级架构**：四层（能力层 → 适配层/领域层 → 应用层 → 展示层），依赖只允许从上往下，
  主系统只出现在只读适配层。完整说明见 `docs/architecture.md`。
- **各自的数据的库**：本系统有独立的 `workspace/lab.db`（六表），不共享主系统的
  `phm_tasks.db`；量具与任务集只读、不复制。数据分层表见 `docs/architecture.md` §2。
- **安全三件套**：鉴权（bearer token，`/api/health` 豁免）、限流（per-IP 滑动窗口）、
  审计（写请求 + 拒绝落 `audit_log`）。默认开放模式，`WRL_AUTH_TOKEN` 填了即收紧。
  审计查询 `GET /api/audit`。详见 `backend/lab/security.py`。
- **白色主题**：前端主色调已从深色改为白色卡片式（GitHub 低对比中性色 + 语义色）。
  色板有两处权威、必须一起改：`styles.css` 的 `:root`（CSS 用）与 `tokens.ts`
  （canvas/ECharts 读不到 `var()`，所以留一份带 fallback 的镜像）。`useECharts.ts`
  只负责注册 ECharts 主题，不再自己写色值。
- **可拖动缩放布局**：每个页面右上角有「自定义布局」开关。普通浏览下卡片是普通文档流
  （表格可选中、图表可 hover、文字可选中）；进入编辑模式后，卡片标题可拖动换位、右下角
  手柄改高度、可折叠，「整行/半宽」只在卡片位于多列网格时才出现（单列堆叠里本来就满宽，
  一个按下去没变化的控件比没有更糟），全部按 `route.path` 存 localStorage
  （`wrl.workspace.v1.<path>`），「恢复默认」一键回到模板序。键盘也可操作（←→ 换位、
  ↑↓ 改高、Enter 折叠）。实现见 `frontend/src/workspaceLayout.ts` 与
  `frontend/src/components/WorkspacePanel.vue`。
- **全键盘可操作**：通道/算法臂是漫游 tabindex 的单选组（整组一个 Tab 停靠点，方向键选、
  焦点跟选中走）；保真档位是真正的 checkbox；详情页分节标签有 `id`/`aria-controls` 且
  `←→`、`Home/End` 直接换节并同步 `?view=`；候选列表行可用方向键走、`Enter`/`Space` 确认；
  候选 DAG 聚焦后 `←→` 横向平移。逐条操作表见 `docs/usage-guide.md` §9.1。
- **换位为什么用 CSS `order` 而不是移动节点**：第一版用 `insertBefore` 交换 DOM，单页看
  起来对，但它把 Vue 渲染的节点挪出 Vue 管理的位置，离开页面时 Vue 删不掉被搬走的卡片，
  旧页面的面板会残留到下一个路由上。现在只给已有子节点写 `order`（容器按需提升为一列
  flex，非面板兄弟节点按相邻面板做锚点），画面重排而节点树不动，卸载保持精确。

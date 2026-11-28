# 设计与验证记录

这里记录三类东西：设计决策的**理由**（尤其是那些看起来可以更简单的地方）、
验证脚本的**做法**、以及踩过的坑。目的不是留档，而是让后来的人不用重新踩一遍。

---

## 1. 为什么先做 M+F，而不是直接做搜索算法

v3 方向的判断是"方向不用换，顺序必须换"。原计划是先做算法，但有两个硬事实挡在前面：

- 主系统 `diagnosis` 类任务 37/37 全部 `blocked`——诊断节点的 `MODEL_REQUIRED` 硬门把它挡在
  step_3。所有诊断任务的成功率都是 0，看起来像"工作流全坏"，其实是量具没有读数。
- 已有 5 臂对比每臂 n=1、`label_coverage=0.0`：没有一条结论经得起读。

在这种量具上比算法，比出来的是噪声的排名。所以先立尺子。

---

## 2. 保真阶梯的六档为什么这么设计

三个约束塑造了这张表：

**① cost 与 rank 故意独立。** 如果按成本排序填秩，就永远发现不了"更便宜反而更差"。
`assumed_monotone: False` 是显式的：实测 F2（0.45×）比 F3（0.70×）更便宜但准确率更低。

**② 每档只改一件事。** F0 改采样率、F4 改时长、F2 改解调、F3 改特征带宽。
如果一档同时改两件事，就无法把准确率变化归因到具体哪根轴。

**③ 削减施加在能力消费数据处，不是流水线入口。**
`equipment_data_query` 是唯一施加 `FidelityContext` 的节点，这是 F4 与 F0 差别的来源。

| 档 | 算子 | 改什么 | 成本 |
|---|---|---|---|
| F0 | `decimate_naive` | `x[::4]`，无抗混叠 | 0.25× |
| F1 | `decimate_antialias` | 先低通再抽取 | 0.30× |
| F2 | `skip_demodulation` | 跳过 Hilbert 包络，直接在原始谱上分类 | 0.45× |
| F3 | `coarsen_bands` | 64 带 → 8 带 | 0.70× |
| F4 | `time_window` | 保留 1/4 时长、原采样率 | 0.25× |
| F5 | `none` | 全保真（参考） | 1.00× |

---

## 3. 为什么 F 通道必须读 label 通道，不能读 utility

降保真时，`fs_recorded` 和 `spectrum_band_edge` 这两个合同检查**本来就该 fail**：
采样率真的变了、频带真的被截断了。如果把它们的失败算进 utility，就等于把
"我们故意喂了差数据"报成"这个工作流变差了"。

实测证据：F2 的 `raw_utility` 是 0.777，但它的 `label` 准确率只有 0.432。
utility 高出 0.34——全是合同检查的贡献。

所以 `evaluation.py` 里有两个独立函数：

- `label_outcome(result)`：只取 `label` 这一项判定
- `label_report(evaluations)`：无可评分项时返回 `accuracy=None` 而不是 `0.0`
  （全部 blocked 的档没有准确率，印 0.0 会和"答了全错"混淆）

---

## 4. 四值判定

`pass` / `fail` / `blocked` / `undetermined`。这不是分类学的洁癖：

- `fail` = 产物存在但量值不符
- `blocked` = 上游失败、产物从未产生

把 `blocked` 算作答错，会让"工作流坏了"和"工作流答错了"混为一谈——那样所有指标都失去意义。
这个判定词汇表是从主系统 `research/eval/checks.py` 逐字镜像过来的，理由也一并继承。

---

## 5. 验证脚本

全部在 `backend/tests/`，一条命令跑完（`cd backend && python -m tests.run_all`）。
每个都是独立进程：`check_import` / `check_negative` 会 `chdir` 进主系统并初始化它的运行时，
不能污染其它脚本的模块状态。

| 脚本 | 回答的问题 | 退出码含义 |
|---|---|---|
| `check_ladder.py` | 装配后的管线能否复现探针的六档数字 | 写出表格即成功 |
| `check_export.py` | 真实候选能否翻译成合法导出件，且损失可见 | 同上 |
| `check_import.py` | **主系统自己**是否接受它（`create()` + `publish()`） | 任一 profile 失败即 1 |
| `check_negative.py` | 校验器是否真的说得出"不行"（9 个坏载荷） | 有未被发现的用例即 1 |
| `check_api.py` | HTTP 接口是否按浏览器的方式工作 | 任一断言失败即抛 |
| `check_llm.py` | 封闭菜单永不出坏图、离单提议被拒、未配置返回 503 | 有断言失败即 1；无 key 只跳过 live 段 |

### `demo/run_demo.py`
一条命令跑 M+F 并打印结论。不经过 HTTP，直接调库——目的是验证科学，不是验证传输层。

### 独立探针（开发期用，未入库）
- `_probe_fidelity.py`：三变体（full / naive_dec / order_pres）
- `_probe_ladder.py`：六档阶梯 + spearman / kendall / flip / regress

两套独立代码（探针 vs assembled pipeline）给出几乎相同的数字，这是 pipeline 可信的依据。

### 回插验证（`tests/check_import.py` + `tests/check_negative.py`）
- 把主系统 `_WORKFLOW_DIR` 重定向到临时目录，真实调 `create()` + `publish()`。
  **必须先 `initialize_runtime()` 再 `get_runtime_components()`**——只调后者的话三个 registry
  全是 `None`，所有探测报 `AttributeError`，会得到"全部未注册"的假阴性。
- 9 个负向用例，每个只坏一处，比较"我们的 errors" vs "主系统是否拒绝"。
  已全部被我们自己的 validator 捕获（`cases with no detection at all: 0 / 9`）。

---

## 6. 踩过的坑

### `initialize_runtime()` 必须显式调用
只调 `get_runtime_components()` 会得到三个 `None` registry。症状是所有 `exists()` 探测都抛
`AttributeError: 'NoneType' object has no attribute 'exists'`，看起来像导出全坏。

### `graph.by_id()` 是方法
先写成 `graph.by_id(node_id)` 报 `takes 1 positional argument but 2 were given`，
再写成 `by_id = graph.by_id` 报 `'method' object is not subscriptable`。
正解是 `by_id = graph.by_id()` 然后用 `by_id[node_id]`。

### 每个节点必须同时有 agent 和 skill
`taskkernel/workflows.py` 在 `_validate_runtime_dependencies` 之前就检查
`if not task_name: raise`、`raise ValidationError("节点 X 必须指定 Agent 和 Skill")`。
所以**只存在于 tool 面的能力根本无法成为节点**（例如 `bearing_characteristic_frequencies`）。
留在图上会在任何 registry 检查之前被拒，必须剔除并作为显式 issue 报出。

### 节点引用必须插入 output_key
lab 里节点输出是扁平 dict，所以写成 `{{n3.features_74}}`；
主系统按节点声明的 `output_key` 取输出再走剩余 path，所以必须改写成
`{{n3.envelope_result.features_74}}`。不插入的话导入后解析成 None，节点静默收到空。

### 悬空引用要在导出时删掉
节点被剔除后，其他节点对它的 input binding 仍在（例如 `dominant_frequency = {{n2...}}`）。
留在图上主系统会解析成 None，节点运行时缺参数，错误出现在离导出很远的地方。
`_strip_dangling_references()` 在导出时删掉并记入 `dropped_bindings`，让损失在报告里可见。

### PowerShell 的 `-replace` 会毁掉中文源码
`(Get-Content -Raw) -replace ... | Set-Content -Encoding utf8` 会把整个 .vue 文件的中文
变成乱码。中文源码一律用 `write` 工具整文件重写。

### vite dev server 会锁住 .vue 文件
运行中的 dev server 让 `edit` 报 `ReplaceFileW EIO (Win32 32)`。改文件前先停掉 dev server。

### `fidelity.verdict()` 返回 `usable_as_proxy`，不是 `passes`
前端类型与模板判断都按真实字段写，否则闸门列会永远显示"不过"。

### Windows 控制台 GBK
`python demo/run_demo.py` 的中文标题会乱码，先 `$env:PYTHONIOENCODING="utf-8"`。

### 动作菜单只列"没人读"的节点
第一版把 `drop_node n1` 列为合法。n1 加载波形，`n2/n3/n4` 的 inputs 写着 `{{n1.signal}}`。
删掉之后 `depends_on` 仍然自洽（没有指向不存在的 id），所以结构校验通过；执行时每个下游
节点收到 `None`。

根因：`depends_on` 是**排序**，`{{...}}` 是**数据读取**，重挂边只修前者。
现在 `droppable_ids()` = 没有任何节点引用其 id 的节点，`_drop_node_factory` 里再查一次
`dangling_references()` 作第二把锁。37 任务全空间 2479 个动作无一产出坏图。

推论：**菜单必须由当前图算出，不能是固定动词表**。固定表会把约束违约的责任推给模型。

### 无 node_id 的同名动作必须拒绝
`drop_node` 会出现在多个节点上（n4、n7）。如果模型只回 `{"action":"drop_node"}` 不带
`node_id`，静默取第一个会让"模型想改哪个节点"无法从记录回答，也会让提议表把一个模型
从未请求的编辑算成它的。现在的行为是 `rejection="ambiguous_action:node_id_required"`。

### 推理模型的空 content 是观测，不是异常
`max_tokens` 太小时，推理 token 先把预算吃光，返回 `finish_reason="length"` 且 content 为空。
这必须记为 `rejection="empty_content"` 而不是抛错——提议有效率的分母里包含它，否则
"预算不足"会被悄悄从统计里抹掉，让提议质量看起来更好。

### 未配置 key 要 503 而不是 500
客户端没问题，依赖有问题。页面据此显示"填 key"的提示，而不是一张栈。

---

## 7. 尚未解决的已知缺陷

- **事件表没有自动清理**：主系统曾出现单个 JSONL 涨到 18 GB。这里事件进 SQLite 行，
  不会出现那种爆炸，但长期跑实验仍需清理策略。
- **`registry.describe()` 的 `registered` 语义**：现在 v2 技能也标 `registered=True`。
  对"导出后能否 publish"而言这是对的（`activate_skills` 会为每个 skill 注册 kebab / snake /
  `phm.skill.<kebab>` 三套别名），但如果将来主系统的激活逻辑变了，这里要跟着变。
- **样本量对 rho 的影响**：n=12 与 n=37 的 rho 绝对值差别明显（F0 从 0.239 到 0.629）。
  正式结论必须用全量 37。
- **模型提议尚未接入搜索循环**：`POST /api/llm/mutations` 只回答"模型在这里会做什么"，
  不落库、不执行。接入前必须先定成本归因口径（一次提议的 token 成本算进哪一轮预算）。

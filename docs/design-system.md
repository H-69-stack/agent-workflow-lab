# 工作流研究实验室 · 视觉设计系统 v1.0

> **本文件是本项目视觉的唯一事实来源（single source of truth）。改样式前先读这里。**
>
> 任何颜色、字号、间距、圆角、阴影、图表参数都必须来自本文件的 token；不得在组件里新造十六进制值或"看起来差不多"的像素值。若本文件缺某个值，先在此处补充 token，再改代码。
>
> 适用范围：`frontend/src` 全部 Vue 组件、`frontend/src/styles.css`、`frontend/src/useECharts.ts`。
> 约束：**不引入 UI 框架、CSS-in-JS、Tailwind、Web 字体**；纯手写 CSS + 系统字体栈。

定位：**仪表台式审计界面**。中性石墨灰做骨架，层次靠 3 级表面明度 + 8 档字号，颜色只承担「语义」与「分类」两件事。

---

## A. 设计原则（5 条）

1. **数据优先，装饰零预算。** 层级只由表面明度（page / card / sunken）、字号档位、1px 边框三者表达；绝不用阴影堆叠、渐变、圆角差异来"显高级"。

2. **颜色分两套，互不借用。** 语义色只标"好/坏/阻塞/参考"，分类色只标"是哪个系列"；蓝色（accent）是**交互专用色**——它出现在非交互元素上即为 bug。

3. **密度是功能，节奏是纪律。** 正文 14px / 表格行高 33px / 卡片内距 16px 为**下限**，不得为"呼吸感"放宽；密集区靠 4px 栅格对齐、列对齐规则、分区分隔线来读懂。

4. **状态必须双重编码。** 颜色永不作为唯一载体：每个徽章、节点、行状态同时携带形状 / 字形 / 边框样式，保证色弱与灰度打印可辨。

5. **数字是排版对象。** 数值列右对齐 + `tabular-nums` + 固定小数位；标识符用等宽、中文用无衬线，两者绝不在同一文本节点混排（中文回落到 Consolas 会破坏字宽对齐）。

---

## B. Design Token

### B1 色彩

#### B1.1 中性表面（3 级，取代现有 2 级）

| Token | 值 | 用途 |
|---|---|---|
| `--surface-page` | `#eceff3` | 页面底；比现有 `#f6f8fa` 深一档，让白卡真正浮起 |
| `--surface-card` | `#ffffff` | 卡片、面板、表单控件底 |
| `--surface-sunken` | `#f4f6f9` | 表头底、代码块、内嵌面板、导航 hover、disabled 底 |
| `--surface-hover` | `#f1f4f8` | 表格行 / 列表项 hover |
| `--surface-selected` | `#e7effc` | 选中行 / 选中项（accent 8% 实色化，**不用 rgba**） |

#### B1.2 边框

| Token | 值 | 用途 |
|---|---|---|
| `--border` | `#dde3ea` | 卡片、分区外框、分区分隔 |
| `--border-subtle` | `#eaeef3` | 表格行间分隔、内嵌面板框、inline code 框 |
| `--border-strong` | `#c3ccd6` | 表头下边、粘性表头、图表轴线 |
| `--border-control` | `#8a94a0` | 输入/下拉/复选/默认按钮边框，白底 **≈3.1:1**，满足 WCAG 1.4.11 非文本对比（现有 `#d0d7de` 仅 1.6:1，不合规） |

#### B1.3 文字（3 级，均在白底 ≥4.5:1）

| Token | 值 | 对比度 | 用途 |
|---|---|---|---|
| `--text-1` | `#16191d` | 17.6:1 | 正文、数值、标题、代码 |
| `--text-2` | `#4a545f` | 7.7:1 | 表头、导航、次要正文、图表 legend |
| `--text-3` | `#68727d` | 4.9:1（白卡）/ 4.2:1（页面底） | caption、note、轴标签、`foot`、placeholder；**只许出现在 card / sunken 上，页面底文字改用 `--text-2`** |
| `--text-on-accent` | `#ffffff` | 7.2:1（配 `--accent`） | 主按钮文字、选中态实心标记 |

#### B1.4 强调色（交互专用）

| Token | 值 | 用途 |
|---|---|---|
| `--accent` | `#1750bd` | 主按钮底、链接、焦点环、选中态文字 |
| `--accent-hover` | `#123f99` | 主按钮 hover |
| `--accent-active` | `#0e3478` | 主按钮 active |
| `--accent-soft` | `#e7effc` | 选中态填充、active 导航底 |
| `--accent-border` | `#b9caf0` | 选中态边框、focus 内框 |
| `--accent-ring` | `#d9e3f8` | focus 环（`box-shadow: 0 0 0 3px`） |

#### B1.5 语义色（各 3 档：fg 文字 / bg 底 / border 边）

| 语义 | fg | bg | border | 用于 |
|---|---|---|---|---|
| success 通过·可导出 | `#0f6b3c` | `#e7f5ec` | `#a6d8b9` | pass / completed / ok / 可回插 |
| warning 阻塞·漂移·未命中 | `#8a5200` | `#fdf3e2` | `#f0cf96` | blocked / warning / queued / 无对等技能 |
| danger 失败·不可发布 | `#b3261e` | `#fdecea` | `#f2b8b5` | fail / failed / bad / error |
| info 运行中·信息 | `#0e6a7d` | `#e6f4f7` | `#a8d6e0` | running / 提示 / 未知 |
| reference 参考档·融合·structural | `#6b3fc4` | `#f2edfd` | `#cdbcf5` | 参考档、fusion、structural profile |

> info 特意用青而不用蓝，与 accent 分工：**蓝 = 能点，青 = 只是信息**。

#### B1.6 分类色（6 色有序，仅用于"系列身份"：档位、臂、分组）

| Token | 值 | 典型用途 |
|---|---|---|
| `--series-1` | `#2f6fd0` | 首个系列 / Anchored-SCT |
| `--series-2` | `#0f8a8a` | 第二系列 / SCT-MFWS |
| `--series-3` | `#7a5fd0` | 第三系列 / Hyperband |
| `--series-4` | `#c26a2e` | 第四系列 / Independent-UCB |
| `--series-5` | `#b04f7e` | 第五系列 |
| `--series-6` | `#5f7d3a` | 第六系列 |
| `--series-muted` | `#9aa4b0` | 第 7 类及以后、共享前缀、兜底 |

> **分工规则**：`series` 只回答"是谁"，`semantic` 只回答"好不好"。同一元素只能二选一；若一张图既要分类又要标好坏（如按命中率着色的成本条），**必须改用 semantic 并在条上保留数值标签**，不允许混调。

#### B1.7 热力图色阶（flip rate，明度单调递减，0 = 中性安全，1 = 深红警示）

| 值域 | 色值 | 相对亮度 L | 单元格文字 | 文字对比度 |
|---|---|---|---|---|
| 0 – 0.10 | `#eff2f5` | 0.884 | `--text-1` | 15.7:1 |
| 0.10 – 0.30 | `#fbdfd0` | 0.778 | `--text-1` | 13.9:1 |
| 0.30 – 0.55 | `#f2a37e` | 0.466 | `--text-1` | 8.7:1 |
| 0.55 – 0.80 | `#c24a22` | 0.165 | `#ffffff` | **4.89:1** |
| 0.80 – 1.00 | `#8f2317` | 0.071 | `#ffffff` | 8.7:1 |
| null（缺失） | `#f4f6f9` | 0.920 | `--text-3` + `–` | 4.5:1 |

- **明度严格单调递减**（0.884 → 0.778 → 0.466 → 0.165 → 0.071），「越深＝越坏」成立。禁止 绿 → 棕 → 红 这类跨明度反转的色阶（现有实现中值显示为绿色，语义自相矛盾）。
- **文字反色阈值：v ≥ 0.55 用白字**，其余用 `--text-1`。
- 第 4 档原为 `#d4562f`，**已废弃**：白字 4.06:1、`--text-1` 4.35:1，**两个方向都不达 4.5**，等于这一档"放不了任何颜色的字"。改为 `#c24a22` 后白字 4.89:1（留 8% 余量，不是贴线过）。
- 第 1↔2 档亮度差仅 **1.13:1**，属"低质量屏/户外/色弱视角下几乎同色"。这不构成违规，但由此产生一条硬规则：**热力图单元格的数值标注为强制项，禁止用纯色块表达热力图**（数值即第二编码）。同理热力图外层必须有 `1px --border-strong` 外框 + 轴标签，单元格间隙用 `2px --surface-card`——浅色单元格与白卡的边界不靠底色区分。
- ⚠️ 不要试图靠"压暗第 1 档"拉开第 1↔2 档差距：`#e7ebf0`(L 0.827) 会让差距从 1.13 **降到 1.06**（方向反了）。要拉开只能让第 1 档更浅，而纯白 `#ffffff`(1.27:1) 会与 2px 白色间隙融为一片、丢失单元格边界——因此维持 `#eff2f5`。
- `#c24a22` 与分类色 `--series-4 #c26a2e` 色相接近（16° vs 27°），但两者从不同图出现（热力图独立成卡），可接受；若将来同屏，热力图改为 `#b8431d`。

### B2 字体

#### B2.1 字体族

```css
--font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI Variable Text', 'Segoe UI',
             'PingFang SC', 'Microsoft YaHei UI', 'Microsoft YaHei',
             'Noto Sans CJK SC', system-ui, sans-serif;
--font-mono: ui-monospace, 'SF Mono', 'Cascadia Mono', 'Cascadia Code', Consolas,
             'Liberation Mono', Menlo, monospace;
```

回退链说明：

- Windows → Segoe UI + 微软雅黑；macOS → SF Pro + 苹方；Linux → Noto Sans CJK。
- **不声明、不加载任何 Web 字体。** 现有 `'JetBrains Mono'` 未引入，等于死声明，必须从字体栈删除。
- `--font-mono` 的每一行在 Windows/macOS 均**无中文字形**：一旦遇到中文就回落雅黑，字宽从 0.6em 跳到 1em，表格立刻错位。
- **硬规则：`--font-mono` 只用于纯 ASCII 内容**（标识符、数字、路径、ID、代码、技术 badge 文案）。中文说明、中文 badge 文案一律用 `--font-sans`。

#### B2.2 字号阶梯（8 档）

| Token | size / line-height | 字重 | 用途 |
|---|---|---|---|
| `--fs-2xs` | `11px` / `1.45` | 400–500 | 图表轴标签、图内 label、badge、等宽 ID 尾注、`foot`、`unit` |
| `--fs-xs` | `12px` / `1.5` | 400–600 | 表头、`caption`、`note`、表单 label、KPI label、inline code |
| `--fs-sm` | `13px` / `1.55` | 400–600 | **表格单元格**、按钮、输入框、导航项、tab、`h3` |
| `--fs-base` | `14px` / `1.65` | 400 | 正文段落、`hint`、长 `note`、`body` |
| `--fs-lg` | `16px` / `1.5` | 600 | 卡片标题 `h2`、KPI 次级值 |
| `--fs-xl` | `20px` / `1.35` | 600 | KPI 主数值、页面内大节标题 |
| `--fs-2xl` | `26px` / `1.2` | 600 | 页面标题 `h1` |
| `--fs-3xl` | `34px` / `1.1` | 600 | **受限档**：单个"结论数字"（闸门 rho、覆盖率），每页 ≤1 处 |

> 相邻档要么差 ≥2px，要么角色完全不同（13 表格 / 14 正文是角色差异，不是层级差异）。

#### B2.3 字重（4 档）

| 值 | 用途 |
|---|---|
| `400` | 正文、表格数据、说明 |
| `500` | 仅拉丁与数字（小标签、tab、KPI label） |
| `600` | 标题、强调、选中态文字、按钮 |
| `700` | 仅 SVG 图标路径 |

> 中文文本只用 400 与 600。现有 `550`、`650` 为非标准值，Windows 上会被合成或跳变到 Bold，**禁止使用**。

#### B2.4 字距

| 场景 | 规则 |
|---|---|
| 中文正文与标题 | `letter-spacing: 0`（中文不需要负字距，>0.02em 会散架） |
| ≥20px 纯拉丁标题 | `-0.015em` |
| 11px 全大写拉丁小标签 | `0.04em`（唯一的 tracking 场景） |
| 数字列 | `0` + `font-variant-numeric: var(--font-numeric)` |
| 等宽标识符 | `0`（等宽自带栅格，再加字距会错位） |
| 中文文本 | **禁止 `text-transform: uppercase`**（见 E.1） |

#### B2.5 数字对齐

| Token | 值 | 用途 |
|---|---|---|
| `--font-numeric` | `tabular-nums` | 所有数字列与数值块：`font-variant-numeric: var(--font-numeric); font-feature-settings: "tnum" 1;` |
| `--mono-tnum` | `tabular-nums` | 等宽列（ID 与数字混排）叠加使用，保证 `0.837` 与 `1.00` 小数点对齐 |

> 数字列优先「无衬线 + `--font-numeric`」（中英混排对齐最好）；只有整列为 ASCII 的 ID / 代码列才用 `--font-mono` + `--mono-tnum`。

### B3 间距与尺寸

#### B3.1 间距（4px 基准）

| Token | 值 | 用途 |
|---|---|---|
| `--sp-0_5` | `2px` | 行内元素间隙、单位与数字之间 |
| `--sp-1` | `4px` | 图标与文字、label 与控件 |
| `--sp-2` | `8px` | 表格单元内距纵向、徽章内距、行内 gap |
| `--sp-3` | `12px` | 内嵌面板内距、表单控件组间距 |
| `--sp-4` | `16px` | 卡片间距、卡片内距（纵向） |
| `--sp-5` | `20px` | 分区间距 |
| `--sp-6` | `24px` | 主区内距（纵向） |
| `--sp-8` | `32px` | KPI 块间距、主区内距（横向） |
| `--sp-10` | `40px` | 页面级分区上间距 |
| `--sp-12` | `48px` | 大分区之间 |
| `--sp-16` | `64px` | 页面底部留白 |

- 卡片内距：`16px 18px`；卡片间距：`16px`；分区上间距：`40px`；表单控件组间距：`12px`。
- **命名规则**：`--sp-N` 的 `N = 值 ÷ 4`（`--sp-4 = 16px`），因此序列是 `1 / 2 / 3 / 4 / 5 / 6 / 8 / 10 / 12 / 16`，**不是 1..6 连号**——留空号是为了后续插入 4px 步进值时不必改名。
  - 体验规范的命名对照：`--space-1 4` → `--sp-1`；`--space-2 8` → `--sp-2`；`--space-3 12` → `--sp-3`；`--space-4 16` → `--sp-4`；`--space-5 24` → **`--sp-6`**；`--space-6 32` → **`--sp-8`**。⚠️ 后两项不可直译（`sp-5` 是 20px）。

#### B3.2 圆角（3 档 + pill）

| Token | 值 | 用途 |
|---|---|---|
| `--r-sm` | `4px` | 徽章、inline code、icon 按钮、复选 |
| `--r-md` | `6px` | 按钮、输入框、下拉、DAG 节点、内嵌面板、代码块、segmented 轨道 |
| `--r-lg` | `10px` | 卡片、面板、popover |
| `--r-pill` | `999px` | **仅**计数徽标与状态点，不用于状态 badge |

- **与体验规范命名对照**：`--radius-sm(6px)` → 本文件 `--r-md`；`--radius-md(8px)` → **不使用**，卡片一律 `--r-lg(10px)`。
  理由：容器越大圆角越大是硬规则；8px 与 6px 只差 2px，在 33px 行高的密集表里读不出层级，反而让"卡片 vs 控件"靠圆角区分的手段失效。三种圆角已够用，第四种只会被误用。

#### B3.3 阴影（3 档，每档语义固定）

| Token | 值 | 用途 |
|---|---|---|
| `--shadow-1` | `0 1px 2px rgba(16,22,28,.05)` | 卡片（几乎不可见，只补边界） |
| `--shadow-2` | `0 4px 10px -2px rgba(16,22,28,.10), 0 1px 3px rgba(16,22,28,.06)` | 下拉、popover、select 面板 |
| `--shadow-3` | `0 12px 32px -8px rgba(16,22,28,.22), 0 2px 8px rgba(16,22,28,.08)` | tooltip、modal |
| `--shadow-sticky` | `inset 0 -1px 0 var(--border-strong), 0 2px 4px -2px rgba(16,22,28,.10)` | 粘性表头专用 |
| `--shadow-inset` | `inset 0 1px 2px rgba(0,0,0,.18)` | 按钮 active 按下感 |

#### B3.4 控件高度

| Token | 值 | 用途 |
|---|---|---|
| `--h-sm` | `26px` | 表格内小按钮、icon 按钮 |
| `--h-md` | `30px` | 默认按钮、输入框、下拉、tab |
| `--h-lg` | `36px` | 主操作、搜索框 |
| `--icon-sm` | `14px` | 按钮内图标、表格行内图标 |
| `--icon-md` | `16px` | 侧栏导航、卡片标题旁、DAG 图例 |
| `--icon-stroke` | `1.5` | 全部 inline SVG 统一描边；`fill: none`、`stroke: currentColor`、`stroke-linecap: round` |

#### B3.5 布局与层叠

| Token | 值 | 用途 |
|---|---|---|
| `--sidebar-w` | `208px` | 侧栏默认宽（视口 < 1600px） |
| `--sidebar-w-lg` | `224px` | 侧栏宽（视口 ≥ 1600px，为分组标签与计数徽标留位） |
| `--sidebar-rail` | `56px` | 折叠轨道（预留，本期不实现） |
| `--sidebar-drawer` | `260px` | 视口 < 1080px 时的抽屉宽度（覆盖层，`--z-drawer`） |
| `--appbar-h` | `52px` | 若引入固定顶栏时的高度；未引入则此 token 不参与布局 |
| `--main-pad` | `24px 32px 64px` | 主区内距；有固定顶栏时顶部改 `calc(var(--appbar-h) + 16px)` |
| `--page-max` | `1680px` | **所有路由的主内容列**宽度，`margin: 0 auto` |
| `--page-max-narrow` | `1080px` | 局部收窄容器：`<details>` 展开块、弹层/抽屉正文、说明卡片内部。**不得用于主内容列** |
| `--chart-min-col` | `520px` | 双列图表最小列宽（低于此折叠为单列） |
| 断点 | `1080 / 1320 / 1600` | 抽屉化 / 双列转单列 / 侧栏加宽 |

- **`--page-max` 取 1680 而非 1320，理由不是"防横向滚动"**——最宽的表是逐档明细 11 列（约 720px），翻转矩阵是档位 × 档位（6×6），按 1320 也不会溢出。真实理由是**主内容列一宽到底、所有路由同宽**：
  1. 这是图表驱动界面。翻转矩阵、成本散点、箱线图、四臂条形图在 1680 下刻度更疏、label 不挤；1320 会让绘图区被压缩。
  2. 文本不会跟着变长——`.note` 已锁 `78ch`、`.hint` 已锁 40 字，宽度增加只喂给图表。
  3. **按页给宽度（详情 1680 / 表单 1080）会让切路由时整个外壳横向"呼吸"**，在长期盯屏的审计场景里非常烦。故窄容器只允许出现在卡片内部的局部块，不允许替换主内容列。
- **`--page-max-narrow` 不得用于主内容列**（唯一硬限制）。它只解决"卡片里一段说明文字不要铺满 1680"的问题，不解决"页面要多宽"的问题——后者全站只有一个答案。
- **z-index 阶梯**（禁止在组件里写字面量）：`--z-sticky 10` / `--z-appbar 30` / `--z-drawer 40` / `--z-dropdown 50` / `--z-toast 60`。粘性表头用 `--z-sticky`，图例浮层与下拉用 `--z-dropdown`，tooltip 由 ECharts canvas 内置层级处理（不占 CSS z-index）。

#### B3.6 表格行高

| Token | 值 | 用途 |
|---|---|---|
| `--row-compact` | `28px` | 逐任务矩阵、候选列表、密集对照表（各列均为短值） |
| `--row-default` | `33px` | 审计表默认；**含审计载荷文本（原因/错误/备注）的表必须用这一档** |
| `--row-comfy` | `40px` | 只含说明文字、无数字列的对照表 |

> 选档判据见 §C4「行高选择判据」。**不要按"页面看起来挤不挤"选行高**，按"这一行里有没有需要读的整句话"选。
>
> **各档的 td 上下 padding 不同**，否则行高算不出来：`--row-compact` → `padding: 4px 10px`（可用高 20px）；`--row-default` → `7px 10px`（可用 22px）；`--row-comfy` → `11px 10px`。
>
> 注意因果顺序：**行高被撑破的真因是 padding 没跟着档位降**（compact 行沿用 7px padding 时，18px 徽章 = 18+14 = 32px）。先把 compact 的 padding 降到 4px，再决定徽章用 `md` 还是 `sm`——两者是"装得下"与"比例合适"的关系，不是"能不能放"的关系，详见 §C5。

### B4 动效

| Token | 值 | 用途 |
|---|---|---|
| `--dur-fast` | `90ms` | hover、边框、文字色、focus 环出现 |
| `--dur-base` | `160ms` | 下拉展开、tab 指示、行选中 |
| `--dur-slow` | `260ms` | 分区首次进入、图表首次绘制 |
| `--ease-out` | `cubic-bezier(.2,0,0,1)` | 进入、展开（与体验规范统一） |
| `--ease-inout` | `cubic-bezier(.4,0,.2,1)` | 位移、指示条 |

> 命名与体验规范对齐：`--dur-fast / --dur-base / --dur-slow`，弃用 `--dur-1/2/3`。
> 时长取 **90 / 160 / 260** 而非 120 / 200：密集表格的 hover 与 focus 必须"瞬时"，200ms 会让人怀疑界面卡顿；`--dur-slow` 专供首次绘制的图表入场。

**必须有动效**：focus 环出现（`--dur-fast`）、hover 底色（`--dur-fast`）、popover 淡入 + 上移 4px（`--dur-base`）、loading（按钮内 12px spinner / 表格顶部 2px 不确定进度条）、图表首次绘制（≤ `--dur-slow`）。

**必须无动效**：表格行 hover 位移/缩放、数据更新时的柱体重排动画（`animationDurationUpdate: 0`）、状态徽章呼吸（仅 `running` 允许 1.6s 透明度循环，其余禁止）、`transition: all`。

---

## C. 组件视觉规范

### C1 按钮（5 变体 + 3 种选中态）

统一：`height: var(--h-md); padding: 0 13px; border-radius: var(--r-md); font: 600 13px/1 var(--font-sans); border: 1px solid transparent;`

**焦点（两套机制，不可混用）**

| Token | 值 | 用在哪 |
|---|---|---|
| `--focus-ring` | `2px solid var(--accent)` | 按钮、链接、tab、可聚焦容器：`outline: var(--focus-ring); outline-offset: var(--focus-ring-offset);` |
| `--focus-ring-offset` | `2px` | 同上 |
| `--focus-halo` | `0 0 0 3px var(--accent-ring)` | 输入框 / 下拉 / 复选：`box-shadow: var(--focus-halo)`——不用 outline，避免 1px 位移把同排控件推歪 |

> 只给 `:focus-visible` 加环（鼠标点击不显示），键盘操作必须始终可见。

| 变体 | 底 | 边 | 字 | hover | active |
|---|---|---|---|---|---|
| `primary` | `--accent` | `--accent` | `--text-on-accent` | `--accent-hover` | `--accent-active` + `--shadow-inset` |
| `secondary`（默认） | `--surface-card` | `--border-control` | `--text-1` | 底 `--surface-sunken`，边 `--text-3` | 底 `--surface-hover` + `--shadow-inset` |
| `ghost` | `transparent` | `transparent` | `--text-2` | 底 `--surface-sunken`，字 `--text-1` | 同 hover + `--shadow-inset` |
| `danger` | `--surface-card` | `--danger-border` | `--danger-fg` | 底 `--danger-bg` | 底 `#f9dbd9` |
| `danger-solid`（仅不可撤销） | `--danger-fg` | 同 | `--text-on-accent` | `#8f1e17` | `#7a1913` |
| `icon` | `transparent` | `transparent` | `--text-2` | 底 `--surface-sunken` | 同 hover |

`icon` 按钮：`26×26`，内 SVG `14×14`，`stroke-width: 1.5`。

状态：

- `disabled`：底 `--surface-sunken`、字 `--text-3`、边 `--border`、`cursor: not-allowed`。**禁止用 `opacity` 做 disabled**（现有 `.45` 让文字跌到约 2:1）。
- `loading`：左侧 12px 旋转环（`currentColor`，`--dur-slow` linear 无限），文案改为进行时（`启动中…` / `生成中…`），`min-width` 锁定原宽度避免抖动。
- **每屏最多 1 个 `primary`**，且只用于真正的提交动作（开始实验 / 生成并校验 / 保存）。

#### 选中态（解决"蓝色积木"问题的核心规则）

`primary` 永远不表示"当前选中"。实心 `--accent` 只留给提交，因此**页面上的蓝色面积会显著减少**——这是设计意图，不是退化。三种场景各用一套：

| 场景 | 组件类 | 未选 | 选中 | 第二重编码（灰度可辨） |
|---|---|---|---|---|
| 单选组（通道 M/F/S/A、算法臂、profile，互斥且 ≤ 5 项） | `.segmented` 容器 + `.segmented__item` | 项：`transparent` 底、无边框、字 `--text-2`、字重 500 | 项：`--surface-card` 底、`--shadow-1`、`1px --border` 边、字 `--text-1`、字重 600 | 选中项**被白底"抬起"**（与 sunken 轨道形成明度差）+ 字重差 |
| 多选档位（保真阶梯 5 档，可带成本副标题） | `.toggle-tile` | 底 `--surface-card`、边 `--border-control` | 底 `--accent-soft`、边 `--accent-border` | **右上角 14×14 实心圆勾**（圆底 `--accent` + 白色 SVG 勾，`position:absolute; top:4px; right:4px`） |
| 必备项（参考档，不可取消） | `.toggle-tile.locked` | — | 恒为选中：底 `--ref-bg`、边 `--ref-border`、字 `--ref-fg` | 「参考」徽章 + 锁形图标；**不用 disabled 灰**，保持 4.5:1 可读 |

`.segmented` 容器规格：`display: inline-flex; gap: 2px; padding: 2px; background: var(--surface-sunken); border: 1px solid var(--border-subtle); border-radius: var(--r-md);`
`.segmented__item`：`height: calc(var(--h-md) - 6px); padding: 0 10px; border-radius: var(--r-sm); border: 1px solid transparent; transition: background var(--dur-fast);`

**选择控件的分工（不可一刀切）**

| 语义 | 控件 | 本系统的具体位置 |
|---|---|---|
| **互斥单选**（取一） | `.segmented` | 三通道 M / F / S/A；`compare_arms = false` 时的算法单选；导出 profile（native / structural） |
| **可叠加多选**（0..n） | `.toggle-tile` | 保真档位 5 档勾选；任何可叠加的开关/过滤条件 |

> 把"多选档位"做成 segmented 是控件误用：segmented 的形态（连续轨道、无勾选标记）在语义上只承诺"互斥取一"，用户会误以为再点一次会取消上一档。反之，把"三通道"做成一组可叠加 tile 会诱导用户同时选中 M 和 F。
> **判据一句话：能被同时选中的 → `.toggle-tile`；只能选一个的 → `.segmented`。**

> **3px 左竖条只用于侧栏导航的当前页**（`box-shadow: inset 3px 0 0 var(--accent)`），不用于 segmented —— 一个竖条在 30px 高的 pill 里会破坏圆角，且与导航的"当前页"语义混淆。
>
> 判定口诀：**"我在哪一页" 用左竖条 → "我在这一组里选了谁" 用抬起/勾选 → "点了会发生什么" 用 primary（实心）。**

### C2 输入框 / 下拉 / 复选

**输入框**

```css
height: var(--h-md); padding: 0 10px;
background: var(--surface-card);
border: 1px solid var(--border-control);
border-radius: var(--r-md);
font: 400 var(--fs-sm) var(--font-sans);
color: var(--text-1);
```

| 状态 | 规则 |
|---|---|
| placeholder | `--text-3`（白底 4.9:1） |
| focus | `border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-ring);`（用 box-shadow 而非 outline，避免 1px 位移；**与按钮的 `outline-offset: 2` 是两套规则，勿混用**） |
| error | `border-color: var(--danger-fg)`，环改 `#f9dbd9`，下方 12px `--danger-fg` 文案并带 `!` 图标（不只靠红色） |
| disabled | 底 `--surface-sunken`、字 `--text-3`、边 `--border` |

- 数字输入：`text-align: right; font-variant-numeric: tabular-nums;` 宽度 ≥ `84px`。
- 下拉：右侧 chevron `12×12`，`right: 8px`，颜色 `--text-3`；选项面板 `--shadow-2`。
- 复选：`16×16`、`border-radius: var(--r-sm)`、边 `--border-control`；选中 → 底 `--accent` + **SVG 白勾**（不用 `✓` 字体字符）；半选 → 白横线。点击热区高 ≥ `32px`。label 与控件间距 `8px`，label 字号 `13px`。
- 字段组：`label` 12px `--text-2` + `margin-bottom: 4px`；控件组之间 `12px`。

### C3 卡片三级

| 级别 | 类名 | 视觉 |
|---|---|---|
| **页面分区** | `.section` | 无边框无底色；上间距 `40px`；标题行 = `h1`(20/600) 或 `h2`(16/600) + `border-bottom: 1px solid var(--border-strong)` + `padding-bottom: 8px` + `margin-bottom: 16px`。**用分隔线代替"再加一张卡"** |
| **普通卡片** | `.card` | 底 `--surface-card`、边 `1px --border`、圆角 `--r-lg`、`--shadow-1`、内距 `16px 18px`；卡间 `16px` |
| **内嵌面板** | `.panel-inset` | 底 `--surface-sunken`、边 `1px --border-subtle`、圆角 `--r-md`、**无阴影**、内距 `12px 14px`。**禁止白卡套白卡**（现有 `card` 内再 `card` 无边界，必须换成 sunken） |

结论块 `.card-accent`：普通卡片属性 + `box-shadow: inset 3px 0 0 var(--accent)`；用于"这一页最重要的一条结论"，每页 ≤2 处。

卡头 `.card-head`：`display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 10px;`；`.card-head .caption` 用 `--fs-xs` / `--text-3`。

### C4 表格

- 表体：`font-size: var(--fs-sm); line-height: 1.45;`（12.5 → 13px，仍是密集档）。
- `th`：底 `--surface-sunken`（**实色不透明**）、字 `--text-2`、`font: 600 12px/1.4`、`padding: 8px 10px`、`border-bottom: 1px solid var(--border-strong)`、`white-space: nowrap`、`text-align: left`。
- `td`：`padding: 7px 10px`、`border-bottom: 1px solid var(--border-subtle)`、`vertical-align: top`。
- 行总高 ≈ `33px`；末尾行无下边框。
- **斑马纹：不使用。** 理由：13px 密集表中 `zebra / hover / selected` 三层底色会互相污染，读行容易串行；改用 1px 分隔线 + 表头底色 + 列对齐。例外：只读、行高 ≥ `40px`、超过 40 行的长表（如已导出的产物列表）可用 `--surface-sunken` 做间隔行。
- `tbody tr:hover` → `--surface-hover`；`tr.is-selected` → `--surface-selected` + `box-shadow: inset 2px 0 0 var(--accent)`。
- **粘性表头**：容器 `overflow: auto`（横向 + 纵向）；`thead th { position: sticky; top: 0; z-index: 1; background: var(--surface-sunken); box-shadow: var(--shadow-sticky); }`
- **数字列 `.num`**：`text-align: right; font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1;` **不用等宽字体**（tabular-nums 已保证对齐，等宽在中英混排下更差）。单位拆成 `<span class="unit">`：`11px --text-3`，`margin-left: 2px`。
- **标识符列 `.mono`**：`font-family: var(--font-mono); font-size: 11px; color: var(--text-2)`（ID、skill、候选号、reason 代码）。
- **列宽与溢出（三类文本，处置各不相同）**：

  | 类型 | 例子 | 处置 |
  |---|---|---|
  | **标识符 / 路径** | `envelope_spectrum_analysis`、`cand_0f3a9b…`、`/workspace/lab.db` | 单行 + 尾部省略 + `title` 全值；`max-width` 按列给（120–260px） |
  | **审计载荷 A**（短，≤ 60 字；独立成块或列数 ≤ 5） | 导出报告的 `issue.message`、`fidelity_note`、融合说明 | **全换行，不截断**；`max-width: 360px`、`line-height: 1.5`、`vertical-align: top` |
  | **审计载荷 B**（长句，且处在 ≥ 8 列的高密度表里） | 逐轮明细的「原因」 | **2 行 clamp + `title` 全量**：`display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow:hidden;` + `max-width: 320px`。**必须另有非 hover 通路**（该行的判定徽章已给出机器可读结论，或行可展开）——只靠 `title` 等于把全文藏在一个需要悬停 1 秒的地方 |

  > 判据三层：**用来定位的 → 截断标识符；用来理解的短句 → 全换行；用来理解的长句且列很多 → clamp + title + 另一条通路。**
  > 不许把长句塞进 33px 行高还要求"看得全"——那是排版不肯让步，不是文本太长。

- **ID 不截断，尤其禁止 `slice(-N)` 取尾部。** `candidate_id.slice(-10)` 会在前 N 位相同的两个候选之间制造**两个同名对象**——界面上无法区分，点错对象，而且这种错误在审计场景里不可回溯。规定：

  | 规则 | 值 |
  |---|---|
  | 渲染 | 完整 ID，`--font-mono` 11px，`white-space: nowrap` |
  | 列宽 | 按该表最长 ID 定 `min-width`；超出由**表格容器**横向滚动（`.scroll-x`），不由单元格裁切 |
  | 复制 | `user-select: all`（点一下即全选整串，避免拖选漏字符） |
  | 排序/对照 | 需要"短名"时用**独立列**显示末 6 位并标 `…`，且该列标题写明"末 6 位"，不复用 ID 主列 |
- 数字列 `width: 1%; white-space: nowrap`（贴右）；**禁止让长路径撑开 120px 的 label 列**。
- **长表：限制高度，不折叠内容。**

  | 参数 | 值 |
  |---|---|
  | 容器 | `max-height: 560px`（≈20 行 compact / 17 行 default）+ `overflow: auto` + 粘性表头 |
  | 行数常驻 | caption 里固定写 `{{ rows.length }} 行`，**不随滚动变化**（如 `74 行`） |
  | 折叠 | **默认不折叠**。禁止"显示前 N 行 + 展开"这类交互 |
  | 分页 | 仅当行数 > **200** 时引入，且**每页 200 行**（不是 50/100） |

  > 为什么禁止折叠：折叠 = **数据不在视野里**，读者必须主动点击才知道有没有失败任务；`max-height` + 滚动条 = 数据就在 DOM 里、滚动条本身提示"还有更多"。审计工具的可信度来自"我能看见全部"，不是"页面短"。
  > 为什么阈值 200、每页 200：当前最大表是 74 行（逐任务矩阵），未触发；唯一会触发的是「逐轮明细」单个 (任务, 臂) 上限 400 轮 → 恰好 2 页。400 行 × 33px ≈ 13200px，在 560px 视口里要滚 23 屏，这才是分页真正要解决的场景；200 行/page 让 400 行落在 2 页，比 50/页分 8 页更少打断。
- **禁止用 `slice(0, N)` 缩短页面**（这是"隐藏数据"，不是"换视口"）。现有三处必须改：

  | 位置 | 现状 | 处置 |
  |---|---|---|
  | `ExperimentDetail.vue:692` | `taskRows = Object.entries(outcomes).slice(0, 60)` | **删除 slice**。任务集 74 个 → 静默吞掉 14 行，且因为是 computed，看不出"还有别的" |
  | `ExperimentDetail.vue:1100` | `searchRounds.rounds.slice(0, 80)` | 删除，改 §C4 长表规则（>200 才分页） |
  | `ExperimentDetail.vue:1102` | `row.candidate_id.slice(-10)` | **改完整 ID**（见上表四条规则）。截尾会造出同名对象，属标识符破损 |
  | `ExperimentList.vue:393` | `row.error.slice(0, 110)` | 删除。错误信息属**审计载荷**：换行 + `title` 全值，不截字符 |

  > 判据同「两类文本」：**截断是为了定位（标识符），不是为了省空间**。要省空间就限制容器高度，让滚动条做它该做的事。
- **`.note` 禁止出现在 `td` / `th` 内**（按元素位置禁，比按语义描述禁更好执行）。实测 7 处，分属两类、处置相反：

  | 位置 | 列 | 类别 | 处置 |
  |---|---|---|---|
  | `ExperimentDetail:1104` | 逐轮「原因」 | 载荷 B | clamp 2 行 + `title` + 判定徽章 |
  | `ExportCenter:197` | `issue.message` | 载荷 A | 全换行，`td` 默认（13px / `--text-1`） |
  | `ExportCenter:248` | 不可导出原因 | 载荷 A | 同上 |
  | `ExportCenter:276` | `fidelity_note` | 载荷 A | 同上；语义色用 `.badge` 表达，不用文字染色 |
  | `StatusPage:280` | `rung.description` | 载荷 A | 同上，`max-width: 520px` |
  | `CandidateExplorer:272` | `action.label`（动作含义） | 载荷 A | 同上 |
  | `CandidateExplorer:197` | 组件链 `envelope → svm` | **标识符链** | **反向处置**：`.mono` + 单行 + 尾省略 + `title`。它不是解释，是定位；改成"换行不截断"会把紧凑的链撑成四行，正是候选表当初列宽失控的形态 |

  > 全仓 `class="note"` 共 **43 处**，其中 `td` 内 7 处。更值得注意的信号：这 7 处里 **5 处（71%）带 inline style** —— 4 处用 `style="color: ..."` 把颜色改回去（3×`--text-dim`、1×`--warn`），1 处补 `style="max-width: 260px"`。
  >
  > **71% 比"4 处颜色"更能说明问题**：补 `max-width` 与改颜色是同一个病因——**这个类没有给出该维度的默认值**，于是每个调用点都得自己补一个。一个类被覆写的比例超过 30%，它就不再是"样式选择"，而是"不确定该用什么时的占位"。
  >
  > 在 `td` 内确需"主值 + 次级说明"两行结构时（如实验名下方的时间戳），用新增的 **`.subline`**（`display:block; font-size:12px; color: var(--text-3); margin-top:2px`），它有明确用途、可被 grep 统计；不要退回 `.note`。（不叫 `.sub`：`.sub` 已用于侧栏品牌副标题，避免同名两义。）
- 空态 `.empty`：`--text-3`、13px、居中、`padding: 24px 0`；文案必须说明**为什么空**（"本次运行无对比臂"而非"暂无数据"）。
- **行高选择判据**：整行各列都是短值（≤ 12 字符、无换行）→ `--row-compact 28px`；**只要有一列是审计载荷文本**（如逐轮明细的「原因」）→ `--row-default 33px` 且允许该列两行；`--row-comfy 40px` 仅给"只含说明文字、无数字列"的对照表。

### C5 徽章 / 状态点（5 状态，强制双重编码）

#### 尺寸两档（同一行内必须同档，对齐规则见 §C5.1）

| 档 | 高度 | 行高 | 字号 | `::before` 形状 | 内距 | 用于 |
|---|---|---|---|---|---|---|
| **`md`（默认，`.badge`）** | `18px` | `16px` | `11px` | `7px` | `0 6px` | 常规表格（`--row-default 33px` 及以上） |
| **`sm`（`.badge--sm`）** | `16px` | `14px` | `11px` | `6px` | `0 5px` | **仅** `--row-compact 28px` 的行 |

其余：`border: 1px solid`、`border-radius: var(--r-sm)`、`white-space: nowrap`、`box-sizing: border-box`。

> **为什么需要 `sm`——先算清楚，别信"感觉太大"。** `--row-compact` 是 28px，compact 档 td 上下 padding 是 `4px`（合 8px），可用 20px。
>
> - `md`（18px）：18 + 8 = **26px ≤ 28px，装得下**。但上下各只剩 1px，徽章会视觉上贴住行分隔线，且占行高 **64%**——74 行的逐任务矩阵里，徽章会成为视觉主角，判定列反而比数据列更响。
> - `sm`（16px）：16 + 8 = 24px，上下各 2px，占比 **57%**。这才是 `sm` 的真实理由：**不是装不下，是比例与呼吸**。
> - ⚠️ 真正的"行高被撑破"发生在**沿用默认 padding** 时：18 + 7×2 = **32px**，行高直接破 28。所以 compact 档必须先把 td padding 降到 4px，再谈徽章档位——两件事一起做，否则会误以为是徽章太大。
>
> **形状不许因缩小而消失**（`sm` 唯一的硬约束）：6px 的**空心圆**若沿用 1.5px 描边，内径只剩 3px，肉眼会读成实心圆——`running` 就退化成和 `pass` 一样的圆点，"形状即第二编码"当场失效，而且是最难自查的一种失效（灰阶图上看不出差别）。规则：
>
> | 形状 | `md`（7px） | `sm`（6px） |
> |---|---|---|
> | 实心圆（pass） | `border-radius: 50%` | 同 |
> | 实心方块（fail） | `border-radius: 1px` | 同 |
> | 实心三角（blocked） | `clip-path` 等边 | 同 |
> | **空心圆（running）** | `1.5px` 描边 | **`1px` 描边**（内径 4px，仍可辨空心） |
> | 横条（undetermined） | `7×2px` | `6×2px` |


字体：中文文案 → `--font-sans`；技术标识（`pass/fail/blocked/queued/n/a`）→ `--font-mono`。用 `.badge` / `.badge.mono` 两个修饰类。

| 状态 | 类名 | 底 / 字 / 边 | 前置形状（`::before`, 7px） | 边框样式 |
|---|---|---|---|---|
| pass 通过·可导出 | `.badge.pass` | `--success-bg` / `--success-fg` / `--success-border` | **实心圆** `border-radius: 50%` | solid |
| fail 失败·不可发布 | `.badge.fail` | `--danger-bg` / `--danger-fg` / `--danger-border` | **实心方块** `border-radius: 1px` | solid |
| blocked 阻塞·漂移 | `.badge.blocked` | `--warning-bg` / `--warning-fg` / `--warning-border` | **实心三角** `clip-path: polygon(50% 0, 100% 100%, 0 100%)` | **dashed** |
| running 运行中 | `.badge.running` | `--info-bg` / `--info-fg` / `--info-border` | **空心圆** `border: 1.5px solid currentColor; background: transparent` | solid |
| undetermined / n/a | `.badge.undetermined` | `--surface-sunken` / `--text-3` / `--border` | **横条** `7×2px`, `border-radius: 1px` | **dashed** |
| reference 参考档 | `.badge.ref` | `--ref-bg` / `--ref-fg` / `--ref-border` | 实心圆 + 用 `--ref-fg` | solid |

- 形状用 CSS 生成（`::before` + `margin-right: 5px`；`sm` 档 `4px`），**不用字体字符**（`● ▲ ◇` 在不同系统字宽与基线不一致）。
- 圆角 `var(--r-sm)`（两档相同）；**不用 20px pill**（在密集表格里 pill 的横向膨胀最明显）。pill 只保留给"计数徽标"。
- **禁止做 `lg` 档**：有了更大的徽章，作者就会用它来"强调"，而强调是字号与布局的职责，不是徽章的职责。只有 `sm` 与默认 `md` 两档。
- `running` 允许的唯一动画：`::before` 的 `opacity` 1 → .45 → 1，`1.6s`，`--ease-inout`。

### C5.1 `.tag`（静态元信息）与并排基线

`.tag` 用于「38 个」「300px」「6×6」「v0.1」这类**只读元信息**，不承载状态语义。与 `.badge` 的分工：**`.badge` = 判定**（可变、有语义、带形状编码）；**`.tag` = 计数 / 单位 / 版本**（不可变、无判定语义、无形状）。不要把 `38 个` 做成 badge，也不要把 `pass` 做成 tag。

| 属性 | 值 |
|---|---|
| 高度 | `18px`（`md`）/ `16px`（`.tag--sm`，**与 `.badge--sm` 完全等高**——这是并排不歪的前提） |
| 内距 / 圆角 | `padding: 0 5px`；`border-radius: var(--r-sm)` |
| 底 / 字 / 边 | `--surface-sunken` / `--text-3` / `transparent`（无边框；**不给它语义色**，否则与 `.badge` 争"这是判定"的语义） |
| 字号 | 含中文 → `11px`；**纯 ASCII 数字/单位** → `10px`（见下条例外） |
| 行高 | `18px`，且 `box-sizing: border-box` |
| 数字 | `font-variant-numeric: tabular-nums; font-feature-settings: "tnum" 1`（强制） |
| 字距 | `0` |

**10px 是排版阶梯的唯一例外**：`--fs-2xs` 下限是 11px，10px 只允许出现在**纯 ASCII 的计数/单位 tag**（`38`、`300px`、`6×6`、`0.45×`）。凡 tag 内含中文（`38 个`、`3 档`）一律 11px——中文在 10px 下笔画粘连，ASCII 数字在 10px 仍清晰。

**为什么 `tabular-nums` 是硬要求**：`.tag` 大量出现在同一列的静态元信息上（`38 个` / `1204 个`、`300px` / `1680px`）。非等宽数字会让同列 tag 宽度不一，读者会把宽度差误读成量级差——这是"排版在说谎"里最难自查的一种。

**并排基线（`.tag` 与 `.badge` 差 1px 的定点解决）**

根源是两者按内容撑高：`.tag` 10px/1.4 = 14px，`.badge` 11px/1.2 + 2px 边框 = 18px。**不要在子元素上试凑 `vertical-align` 或 `position: relative; top: 1px`**，用两条规则：

| 场景 | 规则 |
|---|---|
| 在 flex 行内（`.row`、`.card-head`、`td > .tagline`） | 父容器 `display: flex; align-items: center; gap: 6px;`；两个子元素**都**设 `height: 18px` + `box-sizing: border-box` → 中心线天然重合，零偏移 |
| 必须在行内文本流里（如 `判定 通过 · 3 轮`） | 两个子元素**都** `vertical-align: middle`。两者盒高相同 → `middle` 对齐到同一参照（父行盒中线），彼此必然对齐 |

> 关键在"**两者都设**"。只给其中一个设 `vertical-align` 才会差 1px，而且会随父级 `font-size` 变化放大到 2–3px。
> 禁止用位移微调（`top: 1px`）：换字体、打印、缩放下会重新错位，且没人记得为什么会有这一行。

**同一行内两者必须同档**：都 `md`（18px）或都 `sm`（16px），**禁止混排**。`.badge--sm` 旁边出现 `.tag`（18px）时，等高前提被破坏，1px 问题会立刻回来。判定：一个 `.tagline` 里所有子元素的高度必须相同，可用 `grep -c 'height' ` 人工核，或由 `.tagline > *` 统一设 `height` 覆盖。

**`sm` 的使用边界**：只有 `--row-compact 28px` 的表可以用 `--sm`；`--row-default` 及以上一律 `md`。理由见 §C5 的算术（18px 会撑破 28px 行）。

### C6 标签页

- 容器 `.tabs`：`display: flex; gap: 4px; border-bottom: 1px solid var(--border); margin-bottom: 16px; flex-wrap: wrap;`
- tab：`height: var(--h-md); padding: 0 12px; font: 500 13px var(--font-sans); color: var(--text-2); border-bottom: 2px solid transparent; border-radius: 0; background: none;`（必须覆盖全局 button 的边框与圆角）
- hover：字 `--text-1`，下划线 `--border-strong`。
- **选中**：字 `--text-1`、`font-weight: 600`、`border-bottom: 2px solid var(--accent)`；`transition: color 90ms`，**指示条本身不做滑动动画**（多 tab 变宽会抖）。
- 计数徽标 `.tabs .count`：跟在文字后 `margin-left: 6px`，`height: 16px; padding: 0 5px; border-radius: var(--r-pill); font: 500 11px/16px var(--font-mono); background: var(--surface-sunken); color: var(--text-3);`；选中态改 `background: var(--accent-soft); color: var(--accent)`；`transform: translateY(-1px)`。

### C7 KPI / 指标块

结构（三行固定，保证多块并排时基线不歪）：

```css
.metric { display: grid; grid-template-rows: 16px 26px auto; row-gap: 2px; align-items: start; }
```

| 部位 | 规格 |
|---|---|
| `.metric .label` | `12px` / `500` / `--text-3`；**不做 uppercase、不做 letter-spacing**（`带 label` 被转成 `带 LABEL` 是现存 bug） |
| `.metric .value` | `20px` / `600` / `--text-1` / `--font-mono` + `tabular-nums` / `line-height: 1.3`；缺值 → `--text-3` + `—` |
| `.metric .value.small` | `16px` / `600`（用于文字型指标，如深度分布串） |
| `.metric .unit` | `12px` / `--text-3` / 紧贴数字右侧 2px / `white-space: nowrap` |
| `.metric .foot` | `11px` / `--text-3` / `margin-top: 4px` / `max-width: 34ch`，允许两行 |

- 块间距 `32px`（横向）；一组 KPI 超过 5 块时改用 `grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));`

**数值呈现规则（机械可执行）**

| 类型 | 规则 | 示例 |
|---|---|---|
| 比例 / 准确率 / 覆盖率 | 一位小数百分比 | `0.837838` → `83.8%` |
| rho / Kendall tau | 两位小数，负号用 U+2212 | `0.81` / `−0.32` |
| 成本倍率 | 最多两位小数 + `×` | `0.45×` / `1.00×` |
| flip / regression / CR | 三位小数 | `0.037` |
| 计数 | 千分位整数 | `1,204` |
| 后验均值 / std | 四位小数（仅表内，不进 KPI 区） | `0.5123` |
| 无数据 | `—`（U+2014） | `—`，色 `--text-3` |
| 不适用 | `n/a`（11px 等宽，`--text-3`，配 `title` 说明原因） | `n/a` |
| 度量存在但未达成 | 徽章 `未命中`（warning，三角编码） | `未命中` |
| 真值 0 | 必须显示 `0` | `0`，**不得显示为 `—`** |

### C8 代码块 / 内联 code / 路径

**内联 `code`**：`12px var(--font-mono)`、底 `--surface-sunken`、边 `1px --border-subtle`、圆角 `--r-sm`、`padding: 0 4px`、字色 `--text-1`；长 token 允许 `overflow-wrap: anywhere`。

**代码块 `pre.code-block`**：底 `--surface-sunken`、边 `1px --border-subtle`、圆角 `--r-md`、内距 `12px 14px`、`font: 12px/1.6 var(--font-mono)`、`color: --text-1`、`overflow: auto`、`max-height: 420px`。**不做语法高亮**（增加噪声、无信息量）。

**路径 `.path`（单行场景）**：容器 `display: flex; min-width: 0;`，子元素 `overflow: hidden; text-overflow: ellipsis; white-space: nowrap;`，配原生 `title` 给全路径。

**路径 `.path-block`（状态页整段路径）**：

```css
word-break: break-all; line-height: 1.5;
display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
```

点击可展开全文。

**硬规则**：任何路径都必须有截断策略，不允许"让它把表格撑开"或"横向溢出到卡片外"。中间截断（保留头尾）由 JS 完成，CSS 只负责尾部省略。

### C9 DAG 节点

- 节点：`192 × 84`，圆角 `var(--r-md)`，底 `--surface-card`，边 `1px` 语义色；列间距 `56px`，行间距 `20px`；左上起点 `24, 24`。
- 左侧状态条：`3px` 宽（不是 3.5），高度充满，左侧两角跟随 6px 圆角（单独 `<rect rx="3">` 且 `x=1.5`，视觉上与节点边融为一体）。
- 文本行（基线 `y = 22 / 40 / 58 / 74`），左边距 `14`：

| # | 内容 | 字体 | 最大长度 | 颜色 |
|---|---|---|---|---|
| 1 | `node_id · Agent` | `12px / 600 / --font-sans` | **≤18 个半角宽单位**，超出截断 + `…` | `--text-1` |
| 2 | `skill` | `11px / --font-mono` | **≤26 字符** | `--text-2` |
| 3 | `→ output_key` | `11px / --font-mono` | **≤24 字符** | `--text-3` |
| 4 | `tools.join(', ')` | `10px / --font-mono` | **≤30 字符**，超出显示首个工具 + `+n` | `--accent` |

- 每行 `<text>` 内嵌 `<title>完整值</title>`（原生悬浮提示），保证截断不丢信息。
- 连线：三次贝塞尔（控制点水平偏移 = gap/2），`stroke: #b9c3cf`、`width: 1.5`；箭头 `6×5`、同色、`refX` 使箭尖正好贴住目标节点左边界（**不侵入 3px 色条**）。
- 分组/层级提示：每组节点上方 `12px` 处标 `L0 / L1 / L2`（`11px --font-mono --text-3`）；列间**不加**底色条（避免与节点语义色条争色）。
- 节点状态与徽章第二重编码一致：可导出 = 圆形标记，无对等技能 = 三角标记，未知 = 横条；标记置于节点右上角（`8px`，距边 `10px`）。
- 节点交互：hover → 底 `--surface-hover`、边加粗到 `1.5px`；selected → 底 `--accent-soft`、边 `2px --accent`。

---

## D. 图表视觉规范

### D1 统一 theme（替换 `useECharts.ts` 现有 `theme` 常量）

```ts
textStyle: { fontFamily: SANS_STACK, color: '#68727d', fontSize: 11 }

grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true }  // 全局，禁止再手填 52/62/92/132/168/320

axisLine:  { show: true, lineStyle: { color: '#c3ccd6', width: 1 } }
axisTick:  { show: false }
splitLine: { lineStyle: { color: '#e6ecf2', width: 1, type: 'dashed' } }
axisLabel: { color: '#68727d', fontSize: 11, margin: 8 }
axisName:  { fontSize: 12, color: '#68727d', nameLocation: 'middle', nameGap: 28 /* x 轴 */ }

legend: {
  textStyle: { color: '#4a545f', fontSize: 12 },
  icon: 'roundRect', itemWidth: 10, itemHeight: 10, itemGap: 16,
  top: 0, left: 0,
}

tooltip: {
  backgroundColor: '#ffffff',
  borderColor: '#c3ccd6',
  borderWidth: 1,
  padding: [8, 10],
  extraCssText:
    'border-radius:6px;box-shadow:0 4px 10px -2px rgba(16,22,28,.10),0 1px 3px rgba(16,22,28,.06);max-width:320px;white-space:normal;',
  textStyle: { color: '#16191d', fontSize: 12, lineHeight: 1.6 },
  axisPointer: { lineStyle: { color: '#c3ccd6' }, shadowStyle: { color: 'rgba(22,25,29,.04)' } },
}
```

- `containLabel: true` + `left: 8 / right: 16` 是**唯一**的栅格方案：横向条形图的类目名由 ECharts 自动让位，多图并排时绘图区左右边界自然对齐（现有 6 处硬编码 `left` 是参差的主因）。
- **长类目名不靠大 `left` 换空间。** 现有 6 处硬编码是 `52 / 62 / 92 / 132 / 168 / 320`，其中 4 处同时写着 `containLabel: false`——它们全是给 Y 轴中文标签让位的。收敛后改为按**像素**截断：
  ```ts
  axisLabel: { width: 132, overflow: 'truncate', ellipsis: '…' }
  ```
  `overflow: 'truncate'` 由 ECharts 按像素裁切并补省略号，**不要自己写 `formatter` 数够字数**：
  - 中文全角 11px/字、ASCII 在 11px 无衬线里约 6.8px/字符，同一个字符数在中文图与标识符图上对应的宽度差一倍；
  - 混排（`F4 · 混合 1/4`）没有可用的字符数换算；
  - 硬编码字符数早晚算错（本文件上一版写的"18 字符 ≈ 132 ÷ 11"就是算错的，`132÷11=12`）。
- `width` 是**唯一**需要按图调的参数，取值 = 该图最长类目名的实测宽度（DevTools 量一次）或下列基准：

  | 图 | 类目样例 | `width` |
  |---|---|---|
  | 组件信用图（ASCII 组件名） | `envelope_spectrum_analysis` | `124`（截到 `envelope_spectrum…`） |
  | 四臂条形图（中文） | `无转移（去结构消融）` | `132`（12 个全角，不截断） |
  | 档位/臂对照（混排） | `F4 · fft_envelope` | `110` |

- 需要**换行**而非截断时用 `overflow: 'break'`（按词）/ `'breakAll'`（按字符），但同时必须加大 `grid.top` 与容器高度，否则第二行被裁——这类图不要与单行标签的图并排（高度对不齐）。
- 完整名称一律进 `tooltip`。
- **禁止回退到大 `left`**：`left: 320` 会让同一页里类目名短的其他图表绘图区起点不同，多图并排再次参差——等于把刚修好的问题换个形式复现。
- `right: 56px` 只用于"条形末端要放数值标签"（如"未命中"），**与左侧类目名无关**，两件事不要混为一谈，也不要一个图同时用两者来"保险"。`left` 管 Y 轴类目名、`right` 管条末数值标签，轴不同、不可互替。
- 图表容器高度统一三档：**240 / 300 / 340**；同一张卡片内并排的两图必须等高（现有 240/260/280/300/320 混用）。
- 轴标签 11px（现有 10/10.5），与正文 14px 只差 3px，且与表头同档——**图不再"比字小一号"**。
- **取 top-N 的图必须标注 N。** 现有两处 `[...rows].sort(...).slice(0, 14)` / `slice(0, 12)` 只画前 12–14 项，但标题没写，读者会当成全集。规则：标题或 caption 必须写成「组件信用 · 前 14 / 共 N」，且 N 用变量渲染、不写死——筛选条件一变，N 必须跟着变。同理，任何"只画部分数据"的图（前 N、抽样、按阈值过滤）都要在标题里交代口径，这与本项目「空间规模如实报出，不静默截断」的原则同源。

### D2 系列色使用规则

| 场景 | 用色 |
|---|---|
| 区分档位 / 臂 / 分组（分类身份） | `--series-1..6` 按序分配，顺序固定，不随筛选重排 |
| 标"通过 / 失败 / 阻塞"（语义判定） | `--success-fg` / `--danger-fg` / `--warning-fg` 作为填充或描边 |
| 参考档（角色） | `--ref-fg`（与 `--series-3` 紫不同源，参考档永远紫） |
| 无数据 / 其他 | `--series-muted` |

### D3 图表类型规则

| 类型 | 关键参数 |
|---|---|
| 柱状（纵向） | `barMaxWidth: 28`、`barCategoryGap: '35%'`、`borderRadius: [3,3,0,0]`（只圆上两角）；负值改 `[0,0,3,3]` |
| 柱状（横向/条形） | `barMaxWidth: 20`、`borderRadius: [0,3,3,0]`；`yAxis.inverse: true`（排名第一在顶部） |
| 折线 | 主线 `width: 2`、副线 `width: 1.5`；`symbol: 'circle'`、`symbolSize: 5`；点数 > 20 时 `showSymbol: false`；`smooth: false`（单调曲线可用 `smooth: 0.3`，**禁止 >0.5**，会越过数据范围） |
| 散点 | `symbolSize: 9`（单维）或 8–20 映射第三维；`borderColor: '#fff'`、`borderWidth: 1.5`；点标签 `position: 'top'`、11px `--text-2` |
| 热力图 | `itemStyle: { borderColor: '#ffffff', borderWidth: 2 }`；cell label 11px `--font-mono`（**强制显示，不可省略**），颜色按 B1.7 阈值；`visualMap: { type: 'piecewise', itemWidth: 12, itemHeight: 92, orient: 'horizontal', left: 'center', bottom: 4, textStyle: { fontSize: 11, color: '#68727d' }, pieces: [ {min:0, max:0.10, color:'#eff2f5'}, {min:0.10, max:0.30, color:'#fbdfd0'}, {min:0.30, max:0.55, color:'#f2a37e'}, {min:0.55, max:0.80, color:'#c24a22'}, {min:0.80, max:1, color:'#8f2317'} ] }`；缺失值 `itemStyle.color: '#f4f6f9'` |
| 箱线图 | 填充 `#e9effb`、`borderColor: var(--accent)`、`borderWidth: 1.2`、whisker `1px`；`boxWidth: [8, 26]`；样本 < 4 时不画箱体，只画点 |

### D4 辅助标记（闸门线 / 阈值线）

- 视觉优先级：**必须在场，但必须是全场最低对比度元素**。
- `lineStyle: { color: '#8a939e', width: 1, type: [4,3] }`、`silent: true`、`symbol: 'none'`、`z: 1`（位于系列之下）。
- 标签：`position: 'insideEndTop'`、`distance: 4`、`11px`、`color: '#4a545f'`、`backgroundColor: 'rgba(255,255,255,.92)'`、`padding: [2,4]`、不旋转。
  - 现有 `markLine` 标签贴右被裁掉，根因是 `right: 22` 且标签向外溢出 → 用 `insideEndTop` + 白底 padding 即可，**无需增大 grid**。
- **禁止**用 danger / warning 色画闸门线（闸门是规则，不是坏消息）；禁止 2px 以上线宽；禁止给闸门线加动画。

### D5 取色来源（消除第二套色表）

现有内联色值实测：`ExperimentDetail.vue` **41 处**、`DagView.vue` **12 处**、`useECharts.ts` **13 处**；`useECharts.ts` 的 `palette` / `theme` 又是同一套色的另一份拷贝。**三份色表 = 深色皮肤或色盲调色时要改三处，必漏一处。**

> **替换方式：逐条替换，不整段重写。** 这些 option 对象里有 `notMerge: true`（`chart.setOption(option, true)`）与 `series` 数组顺序耦合的逻辑——把 option 整段重写极易连带改掉 series 顺序或轴数量，症状是"切换档位后旧系列残留"或"轴重复"。一次只动一个 property，改完立刻切换一次通道/档位验证。

规定：

1. **CSS / SVG（DOM 内）**：一律走 CSS 变量。DAG 用 CSS 类而不是 `:fill` 属性：

   ```html
   <rect class="dag-node__body" :class="`is-${statusOf(node)}`" ... />
   ```
   ```css
   .dag-node__body { fill: var(--surface-card); stroke: var(--border-strong); }
   .dag-node__body.is-exportable      { stroke: var(--success-fg); }
   .dag-node__body.is-no-counterpart  { stroke: var(--warning-fg); }
   .dag-node__body.is-unknown         { stroke: var(--info-fg); }
   .dag-link { stroke: var(--border-strong); }
   .dag-node__title { fill: var(--text-1); }
   .dag-node__skill { fill: var(--text-2); }
   .dag-node__output { fill: var(--text-3); }
   ```
   SVG 元素支持 `var()`，主题切换（含未来深色）零改动。

2. **ECharts（canvas，读不到 `var()`）**：新增 `frontend/src/tokens.ts`，**唯一**允许出现色值字面量的地方（作为 `getComputedStyle` 失败时的 fallback）：

   ```ts
   /**
    * ⚠️ 本文件的 fallback 字面量必须与 styles.css 的 :root 逐一相等。
    *    改色要改两处：styles.css :root（权威）+ 这里（fallback）。
    *    两者不一致 = 静默漂移：浏览器支持 var() 时一切正常，
    *    一旦 getComputedStyle 取空（SSR、主题未挂载、构建期求值）就悄悄换色。
    */
   const read = (name: string, fallback: string) =>
     getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback

   export const C = {
     series: [1, 2, 3, 4, 5, 6].map((n) => read(`--series-${n}`, ['#2f6fd0','#0f8a8a','#7a5fd0','#c26a2e','#b04f7e','#5f7d3a'][n - 1])),
     success: read('--success-fg', '#0f6b3c'),
     warning: read('--warning-fg', '#8a5200'),
     danger:  read('--danger-fg',  '#b3261e'),
     info:    read('--info-fg',    '#0e6a7d'),
     ref:     read('--ref-fg',     '#6b3fc4'),
     text1:   read('--text-1', '#16191d'),
     text2:   read('--text-2', '#4a545f'),
     text3:   read('--text-3', '#68727d'),
     border:      read('--border-strong', '#c3ccd6'),
     split:       read('--border-subtle', '#eaeef3'),
     surfaceCard: read('--surface-card', '#ffffff'),
     surfaceSunken: read('--surface-sunken', '#f4f6f9'),
   }
   ```
   `useECharts.ts` 的 `theme` / `palette` 改为从 `C` 取值；`DagView.vue` 删除全部 `colourOf()` 字面量。切主题时 `chart.dispose()` + 重新 init（或 `setOption` 前重读 `C`）。

3. **验收（四条全部满足才算过，只做第 1 条不充分）**：

   | # | 检查 | 通过标准 |
   |---|---|---|
   | 1 | `grep -rn "#[0-9a-fA-F]\{6\}" frontend/src` | 只命中 `tokens.ts` 与 `styles.css` 的 `:root` 块 |
   | 2 | 单独 grep `useECharts.ts` 与 `DagView.vue` | **零十六进制残留**（这两个文件是本次收口的验收样本，必须为空） |
   | 3 | `tokens.ts` fallback vs `styles.css :root` | 逐一相等。交付时**贴出两边对照**（13 个色值），或写一个 3 行的 node 脚本比对 |
   | 4 | `tokens.ts` 文件头 | 必须含上面那段「改色要改两处」的注释 |

   > 第 3 条是最容易漏的：`read()` 有 fallback，所以颜色不一致**不会报错**，只会在 `getComputedStyle` 取空时静默换色。这类 bug 只会在别人机器上出现。

---

## E. 反例清单（本次改造明确禁止）

1. **禁止 `text-transform: uppercase`。** 它把 `anchored_sct` 变成 `ANCHORED_SCT`、把「带 label」变成「带 LABEL」——对中文是 bug，对标识符是语义破坏。小标签的气质用 `11px + 500 + --text-3` 表达。
2. **禁止把 `primary`（accent 实心）用于任何"选中/当前"状态。** 唯一例外：真正的提交按钮。
3. **禁止白卡套白卡。** 嵌套层必须换 `--surface-sunken`。
4. **禁止给所有卡片加阴影**，禁止用多层阴影表达层级（阴影只有 3 档，语义固定：贴地 / 浮层 / tooltip）。
5. **禁止渐变、玻璃拟态（`backdrop-filter`）、外发光、内发光、噪点纹理。**
6. **禁止对中文做 `letter-spacing > 0.02em`**，禁止对中文标题做负字距。
7. **禁止非标准字重 `550 / 650`**（Windows 合成结果不可控）。
8. **禁止用 `opacity` 作为 disabled 的唯一手段**（现有 `.45` 让文字对比度跌破 3:1）。
9. **禁止在密集表格叠加"斑马纹 + hover + selected"三层底色。**
10. **禁止 `transition: all`**；禁止行 hover 的位移/缩放；禁止数据更新时的柱体重排动画（`animationDurationUpdate: 0`）。
11. **禁止为了"呼吸感"把表格行高提到 44px、卡片内距提到 24px 以上、正文提到 15px 以上。** 密度是本产品的需求。
12. **禁止饼图、3D、仪表盘、玫瑰图**；禁止在浅色画布上大面积使用饱和度 >70% 的纯色。
13. **禁止颜色作为唯一状态编码**（必须配形状/字形/边框，见 C5）。
14. **禁止 `—`、`-`、`n/a`、`无`、`未命中` 混用**（按 C7 三态规则：无数据 / 不适用 / 未达成）。
15. **禁止用 Unicode 几何字符当图标**（`▤ ◈ ⇥ ◎` 字重与视觉大小不统一）。改用 `14×14` inline SVG，`stroke-width: 1.5`、`stroke-linecap: round`、`fill: none`、`stroke: currentColor`，统一 `20px` 视觉盒。
16. **禁止 `--font-mono` 承载中文**（Windows 回落到雅黑后字宽翻倍，对齐全崩）。
17. **禁止声明未引入的 Web 字体**（`'JetBrains Mono'` 必须从字体栈删除）。
18. **禁止在图表里手填 `grid.left` 像素**（统一 `containLabel: true`）。
19. **禁止侧栏用大片空白充当分组**——导航必须显式分组（`研究` / `数据` 两个 `11px --text-3` 组标签，`margin: 12px 0 4px 10px`）。
20. **禁止把长路径/长 ID 直接输出到表格单元格**（必须走 `.path` 或 `.mono` 规则）。
21. **禁止用 `slice(0, N)` / `slice(-N)` 让界面呈现的数据量 ≠ 实际数据量。** 三种形态同罪：① 数组截断（`rows.slice(0,60)`）把"显示前 60"伪装成"只有 60"；② 标识符截尾（`candidate_id.slice(-10)`）会造出两个同名对象，点错对象且不可回溯；③ top-N 图表不标 N（`slice(0,14)` 却写"组件信用"）。**要省空间就限制容器高度（§C4），要省 DOM 就分页，绝不改数据。** 凡呈现量与真实量不等的界面，必须在可见位置写明差额（`已列出 38 / 共 38`、`前 14 / 共 42`）。
22. **禁止 `-webkit-line-clamp` 之后只给 `title` 作为唯一全文通路。** 悬停 1 秒才出现、键盘与触屏不可达、不可复制、不可搜索。clamp 必须配一条非 hover 通路（行展开、或该行的判定徽章已给出机器可读结论）。
23. **禁止用 `.tag` 承载判定语义、用 `.badge` 承载计数。** 两者高度同为 18px 但分工固定：badge = 判定（带形状），tag = 元信息（无形状、无边框、无状态色）。混用后形状编码失效，色弱用户失去唯一的第二编码。
24. **禁止 `.note` 出现在 `td` / `th` 内**（现有 7 处必须改，见 §C4）。`.note` 只用于 `div` / `span` / `p` 的说明段落。全仓 43 处，`td` 内 7 处里 5 处（71%）带 inline style（4 处改色、1 处补 `max-width`）——它是"占位"而非样式选择。单元格内的次级说明用 `.subline`。
25. **禁止用 `.note` 的语义色变体替代 `.badge`。** 现有 `style="color: var(--warn)"` 的载荷单元格，把"语义色"降级成了文字的临时染色——语义色必须配形状/底色成组出现，否则色弱用户拿不到第二编码。
26. **禁止写出"需要调用点补属性"的类。** 一个新类必须自带完整的四个维度：**字号 / 颜色 / 行高 / 最大宽度（或 `white-space` 策略）**。缺任何一维，调用点就会外挂 inline style，而 inline style 是规范失效的入口。
    - 证据：`.note` 只给了字号+颜色+行高，没给宽度 → 7 处 `td` 用法里 5 处（71%）被迫补 style。
    - 判据：交付后统计某个类被 inline style 覆写的比例，**> 30% 即判定该类设计不完整**，不是"用得不对"。
    - 同一个病因的另一种形态：`color: var(--warn)` 这类"只染文字"也是因为没有一个"带形状的语义组件"可用（见 §E.25）。**缺组件的地方，人一定会用属性凑。**
27. **禁止自拼状态徽章**（`style="background:...; border-radius:...; color:..."` 手搓一个长得像 badge 的东西）。这是 §E.25 的逃逸路径：禁了染字，人就拼底色。
    - 唯一合法来源是 `.badge` 的 5 种状态 × 2 档尺寸。
    - 若真觉得 `.badge` 不合适，说明缺变体（如 `sm`），报给设计侧加变体，不要就地拼。
    - 可 grep 的近似判据：`style="background:` 出现在 `span`/`div` 上且同时带 `border-radius` 或 `padding`，多半就是自拼徽章。

---

## F. Token 命名对照（旧 `styles.css` → 新 token）

一次性替换用。**注意"一对多"的项：旧变量承担了两种角色，必须按用途分别替换，不能全局查找替换。**

### F.1 变量映射

| 旧变量 | 旧值 | 新 token | 说明 |
|---|---|---|---|
| `--bg` | `#f6f8fa` | ① `--surface-page` `#eceff3`<br>② `--surface-sunken` `#f4f6f9` | **一对多**：作为 `body` 背景 → `--surface-page`；作为白卡内的填充（`.snippet`、`.nav a:hover`、卡内嵌块）→ `--surface-sunken` |
| `--bg-soft` | `#ffffff` | `--surface-card` | 语义重复于 `--bg-card`，合并为一个 token |
| `--bg-card` | `#ffffff` | `--surface-card` | 同上 |
| `--border` | `#d0d7de` | ① `--border` `#dde3ea`<br>② `--border-control` `#8a94a0`<br>③ `--border-strong` `#c3ccd6` | **一对多**：卡片/分区外框 → `--border`；button/input/select 边框 → `--border-control`（3:1 合规）；`th` 下边框 → `--border-strong` |
| `--border-soft` | `#e8ecf0` | `--border-subtle` `#eaeef3` | 行分隔、内嵌面板框 |
| `--text` | `#1f2328` | `--text-1` `#16191d` | |
| `--text-dim` | `#57606a` | `--text-2` `#4a545f` | |
| `--text-faint` | `#8c959f` | `--text-3` `#68727d` | **现有对比度仅 3.0:1（不合格）**；映射后 4.9:1 才合规。特别注意 `.note` 现在用的就是 `--text-faint`，**不是** `--text-dim` |
| `--accent` | `#0969da` | `--accent` `#1750bd` | 值改深（白字对比 7.2:1） |
| `--accent-soft` | `rgba(9,105,218,.08)` | `--accent-soft` `#e7effc` | **rgba → 实色**，避免叠底变浑 |
| `--good` | `#1a7f37` | ① `--success-fg` `#0f6b3c`<br>② `--success-bg` `#e7f5ec`<br>③ `--success-border` `#a6d8b9` | 一对多：原 `rgba(26,127,55,.08)` → `--success-bg`；`rgba(26,127,55,.4)` → `--success-border` |
| `--warn` | `#9a6700` | ① `--warning-fg` `#8a5200`<br>② `--warning-bg` `#fdf3e2`<br>③ `--warning-border` `#f0cf96` | 同上，拆 3 档 |
| `--bad` | `#cf222e` | ① `--danger-fg` `#b3261e`<br>② `--danger-bg` `#fdecea`<br>③ `--danger-border` `#f2b8b5` | 同上，拆 3 档 |
| `--ref` | `#8250df` | ① `--ref-fg` `#6b3fc4`<br>② `--ref-bg` `#f2edfd`<br>③ `--ref-border` `#cdbcf5` | 同上，拆 3 档 |
| `--shadow` | `0 1px 2px rgba(31,35,40,.04)` | `--shadow-1` `0 1px 2px rgba(16,22,28,.05)` | 新增 `--shadow-2` / `--shadow-3` / `--shadow-sticky` |
| `--mono` | `'JetBrains Mono', …` | `--font-mono` | **必须删除 `'JetBrains Mono'`**（未引入） |
| `body { font-family }` | `-apple-system, 'Segoe UI', …` | `--font-sans` | 补 `PingFang SC` / `Noto Sans CJK SC` |
| `<body> font-size: 14px` | 14 | `--fs-base` | |
| `h1 20px / h2 16px / h3 14px` | — | `--fs-2xl 26` / `--fs-lg 16` / `--fs-sm 13` | **h1 从 20 → 26，h3 从 14 → 13**（与正文拉开） |
| `--sidebar 208px` | 208 | `--sidebar-w 208px` / `--sidebar-w-lg 224px` | 视口 ≥1600 用 224 |
| 卡片 `border-radius: 8px` | 8 | `--r-lg 10px` | 6/7/8 三种混用统一 |
| 控件 `border-radius: 6px` | 6 | `--r-md 6px` | 不变 |
| `.badge` `border-radius: 20px` | 20 | `--r-sm 4px` | pill 只留给计数徽标 |
| 局部硬编码 `7px`（`.error-box`） | 7 | `--r-md 6px` | 消除 7px |

### F.2 旧类名处置

| 旧类名 | 处置 | 说明 |
|---|---|---|
| `.card` | **保留** | 视觉改为 `--r-lg` + `--shadow-1` + 内距 `16px 18px`；新增 `.panel-inset` 承接嵌套 |
| `.card-head` | **保留** | `.caption` 改 `--fs-xs` |
| `.panel-grid` / `.two` / `.three` | **保留** | `grid-template-columns` 改 `repeat(n, minmax(0, 1fr))`（`minmax(0,…)` 防止长路径撑破列）；断点 `1180 → 1320` |
| `.badge` | **保留 + 拆分** | `.badge`（无衬线，中文文案）/ `.badge.mono`（等宽，技术标识）；状态类收敛为 `.pass / .fail / .blocked / .running / .undetermined / .ref` 六个正式类 |
| `.badge.completed` `.badge.ok` | **降为别名** | 等价 `.pass`，保留一版并加注释 `@deprecated`，下期删除 |
| `.badge.failed` `.badge.bad` | **降为别名** | 等价 `.fail` |
| `.badge.warning` `.badge.queued` | **降为别名** | 等价 `.blocked` |
| `.badge.info` | **删除** | 原 `.badge.info` 只是灰色字，语义与 `.undetermined` 重叠；信息型用 `.badge.undetermined` 或 `--info-*` 新类 `.badge.info`（若需保留则改用 info 三档色） |
| `.tabs` / `.tabs .count` | **保留** | tab 高度改 `--h-md`，选中下划线 2px `--accent` |
| `.metric` / `.label` / `.value` / `.value.small` / `.foot` | **保留** | 新增 `.metric .unit`；`.label` 删除 `text-transform: uppercase` 与 `letter-spacing`；`.value` 改 `--fs-xl 20px` + `tabular-nums` |
| `.note` | **保留** | `12px` / `--text-3` / `line-height: 1.65`；`.note em` 的 `font-weight: 550` → **600** |
| `.empty` | **保留** | 加"为什么空"文案要求 |
| `.error-box` | **保留为别名** | 新增通用族 `.alert` + `.alert--danger / --warning / --info / --success`；`.error-box` = `.alert--danger`，标注 `@deprecated` |
| `.snippet`（ExportCenter scoped） | **提升为全局** `.code-block` | 底色 `--bg` → `--surface-sunken`，字号 11.5 → 12px，圆角 6 |
| `.mono` | **保留** | 加限制：仅承载 ASCII |
| `.row` / `.spacer` | **保留** | |
| `.field`（`label.field`） | **保留** | label 12px `--text-2` |
| `.page-head` / `.hint` | **保留** | `.hint` 改 `--fs-base 14px` / `--text-2`（原 12px `--text-faint` 对比不足） |
| `.chart` / `.scroll-x` | **保留** | `.scroll-x` 容器需同时支持粘性表头（`overflow: auto`） |
| `.nav a` / `.nav .icon` | **保留 / 改造** | `.nav .icon` 由 Unicode 字符改为 `14×14` inline SVG + `20px` 视觉盒；`.nav a` 高度 `32px`；新增 `.nav-group-label`（`11px --text-3`） |
| `.sidebar-brand .title` / `.sub` | **保留** | title 13 → `14px/600`；sub `11px --font-mono --text-3` |
| `.sidebar-foot` | **保留** | `11px --font-mono --text-3`，顶部 `1px --border-subtle` |
| `.rung-fixed`（ExperimentList scoped） | **删除** | 由 `.toggle-tile.locked` 统一承担；解决"必须靠覆盖 `button:disabled` 才能读"的问题 |

### F.3 新增类名清单

| 类名 | 用途 | 关键属性 |
|---|---|---|
| `.section` | 页面级分区 | 上间距 40px + 标题行分隔线 |
| `.panel-inset` | 卡内嵌面板 | `--surface-sunken`，无阴影 |
| `.card-accent` | 结论卡 | `inset 3px 0 0 var(--accent)` |
| `.segmented` / `.segmented__item` | 组内单选（通道、臂、profile） | 容器 sunken 轨道 + 选中项白底抬起 |
| `.toggle-tile` / `.locked` | 多选档位 / 必备项 | tonal + 右上圆勾 / ref 配色 |
| `.num` / `.unit` | 数字列 / 单位 | 右对齐 + `tabular-nums` |
| `.tag` / `.tag--num` | 静态元信息（计数、单位、版本） | 18px 高、无边框、`--surface-sunken`；含中文 11px，纯 ASCII 数字 10px + `tabular-nums`。见 §C5.1 |
| `.badge--sm` / `.tag--sm` | compact 行专用小档 | 16px 高、形状 6px、空心圆描边 1px。**同一 `.tagline` 内必须同档**，见 §C5 |
| `.tagline` | 单元格内的 tag/badge 行容器 | `display:flex; align-items:center; gap:6px;`（解决并排基线，见 §C5.1） |
| `.subline` | 单元格内"主值 + 次级说明"的第二行 | `display:block; font-size:12px; color: var(--text-3); margin-top:2px`。**`.note` 在 td 内被禁后的合法替代**，见 §C4。注意与侧栏的 `.sub` 区分，两者不同名 |
| `.path` / `.path-block` | 路径截断 | 尾省略 / 2 行 clamp |
| `.code-block` | 代码块 | `--surface-sunken` + 12px mono |
| `.alert` + 4 变体 | 提示框族 | 语义三档色 |
| `.nav-group-label` | 侧栏分组标签 | `11px --text-3` |
| `.dag-node` / `.dag-link` | DAG 节点与连线 | 见 C9 |

### F.4 一次性清理清单（已定位到 `styles.css` 行号，改前请复核）

| 行号 | 现状 | 处置 |
|---|---|---|
| 18 | `--mono: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;` | 删除 `'JetBrains Mono'`（未引入 = 死声明），改名为 `--font-mono` 并补齐 `ui-monospace / SF Mono / Cascadia Mono` |
| 101 | `.sidebar-brand .title { font-weight: 650 }` | → `600` |
| 139 | `.nav a.active { font-weight: 550 }` | → `600` |
| 411 | `.metric .label { text-transform: uppercase; letter-spacing: .04em }` | **整条删除** uppercase，`letter-spacing` → `0` |
| 464 | `.note em { font-weight: 550 }` | → `600` |
| 502 | `.tabs button.active { font-weight: 550 }` | → `600` |
| 182–188 | `.card { border-radius: 8px; box-shadow: var(--shadow) }` | → `--r-lg` 10px + `--shadow-1` |
| 246–249 | `button:disabled { opacity: .45 }` | → 三属性替换（底/字/边），删除 opacity |
| 306–341 | `table / th / td / td.num` 全套尺寸 | → C4 规格（13px、`--row-default 33px`、`th` 底色 + 粘性、`.num` 用 sans+tnum） |
| 345–398 | `.badge` 全族（`border-radius: 20px`、`rgba()` 边底） | → 18px 高 / `--r-sm` / 语义三档实色 + `::before` 形状 |
| 444–453 | `.error-box` | → `.alert--danger` 别名，`border-radius` 7px → `--r-md` |

> 行号基于改造前的 `styles.css`（510 行）。前端若已改动过该文件，以「现状内容」而非行号匹配。

---

## G. 落地顺序（给前端工程师）

1. **Token 全量替换**（B1–B4 + F.1 映射）→ 页面立刻从"扁平"变"有层次"，不改任何结构。
2. **C1 选中态方案 + C5 徽章双编码** → 解决"蓝色积木"与"色弱不可辨"。
3. **C4 表格 + C7 KPI** → 密集区可读性。**同批必须删掉三处 `slice(0, N)`**（`ExperimentDetail:692 / 1100`、`ExperimentList:393`）——它们是"隐藏数据"，与长表规则冲突，留着会让新样式挂在被截断的数据上。
4. **D 图表 theme + B1.7 热力图色阶改写**（含 `grid` 与 `markLine` 位置）。
5. **C9 DAG + 侧栏图标**（改动面最小、视觉收益最大，适合收尾）。

验收自查（每步都应能全过）：

- 全仓库 `grep`：无 `#` 开头的裸十六进制（除本文件与 token 定义块）。
- 全仓库 `grep`：无 `text-transform`、无 `opacity: .45` 做 disabled、无 `transition: all`、无 `font-weight: 5[0-9]0` / `6[0-9]0` 非整百值。
- 所有控件边框色为 `--border-control`，在白底可测 ≥3:1。
- 任一状态徽章在灰度截图下仍可区分（靠形状，不靠颜色）。

---

## H. 深色皮肤（预留，不在本期范围）

token 命名已为深色预留，届时只需重定义以下四组，其余组件层零改动：

| 组 | 浅色 → 深色 |
|---|---|
| `--surface-*` | `#eceff3 / #ffffff / #f4f6f9` → `#14171b / #1b1f24 / #22272d` |
| `--border-*` | `#dde3ea / #eaeef3 / #c3ccd6 / #8a94a0` → `#2c323a / #262b32 / #3a424c / #6b7480` |
| `--text-*` | `#16191d / #4a545f / #68727d` → `#e8ebef / #a8b0ba / #7d8792` |
| `--accent-*` | 同步提亮：`--accent #4d86ea`、`--accent-soft #1c2b47`、`--accent-border #2f4a78` |

语义色 fg 需反向提亮（`#0f6b3c → #4fbf7f` 等），bg 改为 12% 透明叠在深色 surface 上。热力图色阶保持同一明度方向即可直接复用。

---

## I. 跨规范对齐决议（视觉 ↔ 体验）

本节记录与 `ux-ui-designer` 规范的四处冲突及最终裁定，**避免前端按两份文件写两套值**。已按裁定更新上文各节。

| # | 议题 | 体验规范主张 | 本文件裁定 | 依据 |
|---|---|---|---|---|
| 1 | 小字色对比度 | `--text-faint #8c959f` 提到 `#6e7781`(≈4.5:1)；或「≤12px 一律 `--text-dim` 7.2:1」 | 取「提到 4.5:1」路线，但**数值取 `--text-3 #68727d`（4.9:1）**，且**不按字号分层**：11–12px 的 caption / note / foot 允许用 `--text-3`。唯一限制：`--text-3` 不得用于 `--surface-page` 之上（那里只有 4.2:1） | WCAG AA 对正文（含小字）门槛是 4.5:1，"≤12px 必须 7:1" 是 AAA 要求；把全部说明文字压到 7.2:1 会与正文同色、层级消失。`--text-faint` 这个变量本身**删除**，其全部用处由 `--text-3` 承接 |
| 2 | `text-transform: uppercase` | P0 移除，改 `letter-spacing: .02em` | **完全同意，已在 E.1 列为硬禁止**。替代层级手段：字号档（11 vs 12 vs 14）+ 字重（500 vs 600）+ 色阶（`--text-3` vs `--text-2`）+ 全宽分隔线。字距规则：中文 label `0`，拉丁 label 可 `.02em`（仅此一处例外，超过 `.04em` 视为装饰） | `anchored_sct → ANCHORED_SCT`、`带 label → 带 LABEL` 直接破坏可复核性；这是 bug 不是风格 |
| 3 | Token 命名 | `--radius-sm/md`、`--space-1..6`、`--dur-fast/base`、`--ease-out`、`--focus-ring`、`--sidebar-w/-lg/-rail`、`--appbar-h`、`--page-max/-narrow`、`--z-*`、`--mono-tnum` | 采纳 **8 项**，改值/改名 **3 项**，拒绝 **1 项**（见下列映射表） | 单一命名，避免前端写两套 |
| 4 | DAG / 图表字面量 | 一律引用 `palette.*`，不写字面量 | 同意，并升级为「DOM 内走 CSS 变量，canvas 走 `tokens.ts` 的 `getComputedStyle` 读取」，见 **D5**。`palette.*` 保留为 `C` 的别名，不再手写十六进制 | 两份色表 = 改主题必漏一处 |

### I.1 命名映射（最终以本文件为准）

| 体验规范（假设名） | 本文件（权威名） | 值 | 备注 |
|---|---|---|---|
| `--radius-sm` 6px | `--r-md` | 6px | 同名不同值，注意 |
| `--radius-md` 8px | —（不使用） | — | 卡片用 `--r-lg` 10px；8px 无独立层级 |
| `--space-1..4` 4/8/12/16 | `--sp-1..4` | 同值 | 直接对应 |
| `--space-5` 24px | `--sp-6` | 24px | ⚠️ 不可直译 |
| `--space-6` 32px | `--sp-8` | 32px | ⚠️ 不可直译 |
| `--dur-fast` 120ms | `--dur-fast` | **90ms** | 名字保留，值改小：密集表 hover 需瞬时 |
| `--dur-base` 200ms | `--dur-base` | **160ms** | 同上 |
| （无） | `--dur-slow` | 260ms | 新增，图表入场 |
| `--ease-out` `.2,0,0,1` | `--ease-out` | `.2,0,0,1` | 采纳体验值 |
| `--focus-ring` | `--focus-ring` + `--focus-ring-offset` + `--focus-halo` | 2px solid accent / 2px / `0 0 0 3px ring` | 拆三个：outline 型（按钮）与 halo 型（输入框）机制不同，单一 token 表达不了 |
| `--sidebar-w` 208 | `--sidebar-w` | 208px | 采纳 |
| `--sidebar-w-lg` 224 | `--sidebar-w-lg` | 224px | 采纳（≥1600px 生效） |
| `--sidebar-rail` 56 | `--sidebar-rail` | 56px | 采纳（改名，原 `-collapsed` 弃用）；另补 `--sidebar-drawer 260px`（<1080px 覆盖层） |
| `--appbar-h` 52 | `--appbar-h` | 52px | 采纳；未引入顶栏则不参与布局 |
| `--page-max` 1320 | `--page-max` | **1680px** | 主内容列全站同宽；1320 会压窄绘图区，且"按页给宽"会让切路由时外壳横向呼吸 |
| `--page-max-narrow` 1080 | `--page-max-narrow` | 1080px | 采纳，但**仅限卡片内局部块 / `<details>` / 弹层正文，不得用作主内容列** |
| `--z-appbar/-drawer/-toast` | `--z-appbar 30 / -drawer 40 / -toast 60` | 同值 | 采纳，并补 `--z-sticky 10`、`--z-dropdown 50` |
| `--mono-tnum` | `--font-numeric` + `--mono-tnum` | `tabular-nums` | 拆两个语义：数字列用 sans+tnum，ID 混排列用 mono+tnum |

### I.2 两项体验取舍的确认

- **侧栏图标**：同意弃用 `▤ ◈ ⇥ ◎`，统一 inline SVG。尺寸分两档：`--icon-md 16px`（导航）/ `--icon-sm 14px`（按钮内），`stroke-width: 1.5`、`currentColor`。**不允许混用"图标 + 无图标"**：四个导航项全部有图标，或全部零图标 + 3px 左竖条；本期取前者。
- **实心蓝语义收窄**：**同意，且已在 C1 落地**。`.segmented`（白底抬起 + 字重）承接"组内单选"，`.toggle-tile`（tonal + 圆勾）承接"多选档位"，`primary` 只留提交。蓝色面积减少是预期效果；`--accent` 仍负责链接、焦点环、`--card-accent` 左竖条三处，不会缺少"品牌感"。

### I.3 team-lead 终裁（v1.0 锁版依据）

| # | 事项 | 终裁 | 落地位置 |
|---|---|---|---|
| 1 | `--page-max` | 取 **1680**。理由不是"防横向滚动"（最宽表仅 11 列约 720px，翻转矩阵为 6×6），而是：**主内容列全站同宽、图表获得更多刻度空间、文本已由 `78ch`/40 字锁宽、避免切路由时外壳横向呼吸** | §B3.5 |
| 2 | `--page-max-narrow` | token 保留，但**不得用于主内容列**，只给 `<details>` 展开块与弹层/卡片内正文 | §B3.5 |
| 3 | `.segmented` / `.toggle-tile` 分工 | **不可一刀切**：能被同时选中的 → `.toggle-tile`；只能选一个的 → `.segmented`。把多选档位做成 segmented 是控件误用 | §C1 |
| 4 | 3px 左竖条 | 只留给侧栏当前页，不用于 segmented | §C1 |
| 5 | 小字对比度 | 维持裁定：`--text-3 #68727d`(4.9:1) 承接全部 caption / note / foot；禁落页面底。`StatusPage` 的 11px 路径与 `JSON.stringify` 输出位于 `--surface-card` 上，4.9:1 合规，无需升档 | §B1.3 |
| 6 | `tokens.ts` 验收 | 四条全过才算过：① grep 只命中 `tokens.ts` + `:root` ② `useECharts.ts` 与 `DagView.vue` 零十六进制 ③ fallback 与 `:root` 逐一相等（交付时贴对照或跑 3 行脚本）④ 文件头含「改色改两处」注释 | §D5 |
| 7 | 其余 5 处 | 动效三档改名、圆角命名对照、`--icon-*`、`--sidebar-w` 双档、§D5 取色收口 —— 全部照准 | §B3 / §B4 / §D5 |

---

## J. 勘误记录（本文件自身出过的错，保留以便追溯）

写文档也会算错。以下 7 处是本文件曾经的错误表述，已在正文改正，但记录在此，防止有人翻到旧讨论、旧截图后重新推导一遍错误结论。

| # | 错误表述 | 正确结论 | 发现者 | 影响 |
|---|---|---|---|---|
| 1 | 热力图第 4 档 `#d4562f` 可用白字 | 白字 4.06:1、深字 4.35:1，**双向不达 4.5**；改 `#c24a22`（白字 4.89:1） | ux-ui-designer | 若未拦，热力图第 4 档文字全站不可读 |
| 2 | 「第 1↔2 档差距可用压暗 `#e7ebf0` 拉开」 | 方向反了：L 0.884→0.827 是靠近第 2 档，差距 1.13→**1.06**。只能靠更浅拉开，而纯白会被 2px 白缝吃掉边界 → **维持 `#eff2f5`** | ux（提出）→ 我方复算纠正 | 若按建议改，浅端分层更差 |
| 3 | 「18 字符 ≈ 132px ÷ 11px 字宽」 | `132÷11=12`。18 只是 ASCII 在 ~6.8px/字符下的近似；中文全角 11px/字。**正解是不写 formatter**，用 `overflow:'truncate'` 让 ECharts 按像素裁 | ux-ui-designer | 中文类目图会「截断没生效、文字顶到绘图区」 |
| 4 | 「`--page-max` 1680 是为防保真矩阵横向滚动（档位×4 臂）」 | 系统里没有这种表：翻转矩阵是档位×档位（6×6），最宽表 11 列约 720px。1680 的真实理由是图表刻度空间 + 全站同宽 + 防切路由时外壳横向呼吸 | team-lead | 论证错误但结论不变；错误依据已删，避免后人复述 |
| 5 | 「`DagView.vue` 有 6 处内联十六进制」 | 实测 `ExperimentDetail` 41 / `DagView` 12 / `useECharts` 13 | ux-ui-designer | 低估 6 倍，会让改造范围被误判为"顺手就能清完" |
| 6 | 「18px 徽章装不进 28px 的 compact 行（18+8=32）」 | 加法错：18+8=**26**，装得下。撑破 28px 的是**沿用 7px padding** 的情形（18+14=32）。`sm` 的真实理由是比例（占行高 57% vs 64%）与呼吸（上下 2px vs 1px），不是"装不下" | 自查（写 §C5 时复算发现） | 若按错的论证执行，前端会以为"必须用 sm"，而真正要改的是 compact 档的 padding |
| 7 | 「载荷列套 `.note` 是 1 处」 | 实测 7 处跨 4 页，其中 1 处是标识符链、处置相反 | ux-ui-designer | 按单一规则改会在第 7 处把紧凑的链撑成四行 |

> 一条给后来者的提醒：本文件里所有**对比度、亮度、字符宽度**数字都应可复算。若某个数字看起来像"作者估的"，先复算再用——第 1、3 条就是这么暴露的。

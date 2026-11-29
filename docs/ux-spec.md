# 工作流研究实验室 · 体验规范 v1.0（信息架构 / 布局 / 状态 / 交互 / 数据呈现）

> **本文件是交互与信息架构的唯一事实来源（single source of truth）。**
> 视觉 token 见 `docs/design-system.md`；两者冲突时**以 design-system.md 的数值为准，以本文件的交互规则为准**。
>
> 适用范围：`frontend/src` 全部 Vue 组件与 `styles.css`。约束：不引入新依赖、不改后端 API 契约、不删减已有数据（缺数据必须显式说明）。
> 文中类名为唯一命名，前端不得改语义；新建 CSS 一律引用 `design-system.md` 的 token，禁止硬编码十六进制。

---

## 0. 与视觉系统的对齐结论（已裁决，非待确认）

1. **文字对比度**（不按字号分层，按背景分层）：硬门槛是「**任何文字与其背景 ≥4.5:1；落在 `--surface-page` 上时 ≥5:1**」。
   - `--text-3 #68727d`（白卡 4.9:1）**允许用于 ≥11px** 的说明文字：caption / note / foot / 轴标签 / `.unit` / `.mono` 尾注 / KPI label——这些都在 `--surface-card` 或 `--surface-sunken` 上。
   - **唯一限制**：`--text-3` 不得出现在 `--surface-page #eceff3` 之上（那里只有 4.2:1）。页面底上的说明文字用 `--text-2 #4a545f`（7.7:1）：受此约束的是 `.sidebar-foot`、未包卡片的分区说明、页面级 `.hint`（后者已是 14px `--text-2`）。
   - `--text-faint` 已删除，任何残留引用改用 `--text-3`（或按上面第二条换 `--text-2`）。
   - **判断依据留档**：`.metric .label` 允许用 `--text-3`——KPI 行实际都包在 `.card` 内（4.9:1 达标）。若将来把 KPI 行直接铺到页面底（不包卡片），必须升 `--text-2`。这就是"必要时覆盖"的原始理由，保留供后来人复核。
2. **`text-transform: uppercase` 全面删除**（design-system.md E.1）。已确认为 bug：`anchored_sct` → `ANCHORED_SCT`、`带 label` → `带 LABEL`。小标签的气质由 `11px + 500 + --text-3` 承担，不做大小写转换、不加字距。
3. **数字列**：`--font-numeric`（`font-variant-numeric: tabular-nums` + `font-feature-settings:"tnum" 1`）+ **无衬线** + 右对齐，三者同时命中。**整列混有中文时绝不能用等宽**（等宽列里一旦出现"未命中"这类中文，字号与字宽就跳变——这才是"等宽列不对齐"的真实根因）。只有**整列纯 ASCII 的 ID / 代码列**才用 `--font-mono` + `--mono-tnum`。
4. **控件边框** `--border-control #8a94a0`（白底 ≈3.1:1），修复现有 1.6:1 的 WCAG 1.4.11 不合规。所有 input / select / 默认按钮 / checkbox 边框统一走该 token。
5. **`disabled` 不用 `opacity`**：底 `--surface-sunken`、字 `--text-3`、边 `--border`（现有 `.45` 让文字跌到约 2:1）。
6. **颜色分工**：`--accent` 只表示"可点击/已选中"，`--info-*`（青）只表示"运行中/提示"，`--series-1..6` 只表示"是谁"，语义五色只表示"好不好"。同一元素只能二选一。
7. **每屏最多 1 个 `primary`**，且只用于真正的提交动作。全站分配见 §D1.4。
8. **数据三态**：`—`（无数据）/ `n/a`（不适用，11px mono + title 说明）/ `未命中`（度量存在但未达成，warning 三角徽章）。`0` 必须显示 `0`。
9. **热力图**：`#eff2f5 → #fbdfd0 → #f2a37e → #c24a22 → #8f2317`，**明度单调递减，越深＝越坏**；`v ≥ 0.55` 用白字；null 单元格用 `--surface-sunken` 底 + `–`。第 4 档由 `#d4562f` 废弃替换为 `#c24a22`（原值白字仅 4.06:1）。**数值标注是强制项，禁止纯色块表达**；外层 `1px --border-strong` 外框（浅档边界靠文字与外框，不靠底色）。
10. **图表栅格**：全局 `grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true }`，禁止任何手填 `left`；闸门线标签 `insideEndTop` + 白底 `padding:[2,4]` 防裁切；图表容器高度只有 `240 / 300 / 340` 三档。
11. **布局数值**：侧栏双档 `--sidebar-w: 208px`（<1600）/ `--sidebar-w-lg: 224px`（≥1600），抽屉 <1080 时 260px；主区 `--main-pad: 24px 32px 64px`；容器 `--page-max: 1680px`（**所有路由同宽**）；断点 `1600 / 1320 / 1080`；行高 `--row-compact 28 / --row-default 33 / --row-comfy 40`。
12. **图标**：inline SVG，`stroke-width:1.5`，`stroke-linecap:round`，`fill:none`，`stroke:currentColor`。分两档：**导航 `--icon-md 16px`**（低频目标，需更大命中面积）、**按钮内 `--icon-sm 14px`**，统一 `20px` 视觉盒。本期**导航全有图标**，不混用「有无」两套。禁 Unicode 几何字符。
13. **focus 两套机制**：按钮/链接用 `outline: var(--focus-ring)` + `--focus-ring-offset: 2px`（可偏移、不占布局）；输入框用 `box-shadow: var(--focus-halo)`（`outline` 会把同排控件推 1px，并与 1px 边框叠成双线）。**混用会让 focus 环在深底上消失。**
14. **选中态三分工**（判定口诀）：**「我在哪一页」→ 左竖条**（仅侧栏当前页）；**「我在这一组里选了谁」→ 抬起 / 圆勾**（`.segmented` / `.toggle-tile`）；**「点了会发生什么」→ 实心 `primary`**。

---

## A. 信息架构

### A1. 侧栏导航重组
两个分组（`.nav-group-label`，`11px / 500 / --text-3`，`margin: 12px 0 4px 10px`，不做 uppercase）：

| 组 | 顺序 | 路由 | 图标语义 | 一句话职责 |
|---|---|---|---|---|
| 研究 | 实验台 | `/experiments` | 行/列表 | 启动运行、查看记录 |
| 研究 | 候选空间 | `/candidates` | 节点图 | 空间规模与结构、模型提议 |
| 研究 | 回插导出 | `/export` | 出框箭头 | 翻译成主系统 JSON 并报损失 |
| 数据 | 数据与就绪 | `/status` | 仪表/心跳 | 六项就绪检查、阶梯、能力表 |

分组理由：前三者是同一条研究工作流（跑 → 看 → 交付），彼此高频往返；`数据与就绪` 是环境诊断，失败时才进入，独立成组并允许从侧栏心跳直达。图标一律 `--icon-md 16px` SVG + `20px` 盒（16px 比按钮内 14px 大一号是有意的：导航是低频目标、按钮是高频目标），`.nav a` 高 `32px`，`aria-current="page"` 标当前项；**左竖条 `inset 3px 0 0 var(--accent)` 只用于这里**。

**导航图标 = 全有**（本期不做"有无混用"），单个图标用 `stroke:currentColor` 跟随 hover 与选中态变色。

**底部状态区**（`.sidebar-foot`，`11px / --font-mono / --text-3`，顶部 `1px --border-subtle`）改为三行：

```
● 就绪 · 74 任务 · 44 技能      ← ● 用语义圆点（success/warning），整行可点 → /status，title 列六项
M / F / S / A · 四通道          ← 纯图例行，aria-hidden="true"（含义在实验台解释）
v0.1 · 127.0.0.1:8100           ← 仅 ≥1320px 显示
```

「74 任务 · 44 技能」是数据，必须保留。API 不可达时第一行替换为 `● API 不可达 · 查看原因`（`--danger-fg`，点击 → `/status`），不与第二行混排。

### A2. 页面骨架统一模板

```html
<header class="page-head">                 <!-- 不 sticky；border-bottom:1px --border-strong -->
  <nav class="crumb" aria-label="位置">…</nav>        <!-- 仅详情页 -->
  <div class="page-head-main">             <!-- flex; align-items:flex-start; gap:24px -->
    <div><h1>…</h1><p class="hint">…</p></div>          <!-- h1 26px/600；.hint 14px --text-2，单行 ≤40 字 -->
    <div class="page-actions">…</div>      <!-- 右对齐；按钮 margin-top:2px 与 h1 首行视觉对齐 -->
  </div>
  <details class="page-note">为什么这样设计</details>   <!-- 原长 hint 原文迁入；summary 12px --text-2 -->
</header>
```

- **sticky 结论**：页面标题区**不** sticky（正文是长滚动审计，sticky 会吃掉竖向信息位）。只有详情页 `.detail-bar`（面包屑 + 实验名 + 状态徽章 + 刷新）`position:sticky; top:0; height:52px; background:var(--surface-page); z-index:20; border-bottom:1px --border-subtle`。
- **窄屏**：`<768px`（本规范的实现扩展，超出 design-system 断点）`.page-head-main` 转纵向，`.page-actions` 按钮 `flex:1`、高 `44px`；`details` 保持折叠。

**`.hint` 文案（替换现有长段落，原文进 `details`）**

| 路由 | `.hint`（≤40 字） |
|---|---|
| `/experiments` | 选一条通道启动真实实验；每次执行都落库，刷新不丢进度。 |
| `/experiments/:id` | 这次实验测了什么、结论是什么、哪一行可以复核。 |
| `/candidates` | 一个任务的候选空间有多大，其中哪些根本到不了 label。 |
| `/export` | 把候选翻译成主系统可接受的 JSON，并如实报出损失。 |
| `/status` | 实验能不能开始，取决于这里的六项就绪检查。 |

### A3. 详情页二级导航：**保留标签页，按通道动态生成**

结论：**不用分区滚动**。理由：① 4 个分区同屏会让详情页长达 6~8 屏，并同时初始化 6 个 ECharts 实例（首屏成本与 `ResizeObserver` 抖动都变差）；② 读者动线是"先结论、再选一个角度钻下去"；③ 标签页能把"当前在第几个角度"写进 URL，分区滚动做不到。

| 通道 | Tab 1 | Tab 2 | Tab 3 | Tab 4 |
|---|---|---|---|---|
| fidelity | `1 保真度` | `2 成本-准确率` | `3 逐任务` | `4 事件` |
| search | `1 四臂对比` | `2 逐轮明细` | `3 组件信用` | `4 事件` |
| instrument | `1 判定` | — | — | `2 事件` |

- 标签栏 `position:sticky; top:52px; z-index:19; background:var(--surface-page)`（紧接 `.detail-bar` 之下），切 tab 不跳屏。tab 视觉按 design-system.md C6（高 `--h-md`、选中 `border-bottom:2px --accent`、指示条不做滑动动画）。
- **状态记忆**：写入 URL query `#/experiments/<id>?view=ladder`（可分享、可后退、刷新不丢）。
- **不闪烁**：面板用 `v-show` 保留 DOM，`useECharts` 返回值增加 `resize()`，`watch(view, () => nextTick(() => panels.forEach(p => p.resize())))`。退化方案（本轮不改 `useECharts`）：切换瞬间给面板加等高骨架块，至少不出现布局跳动。
- **搜索通道补齐**：现 `searchReport` 的 6 张卡全堆一屏、无标签，与其他通道骨架不一致，按上表拆 4 个标签；KPI 区常驻在标签之上。

---

## B. 布局与响应式

### B1. 栅格与容器

```css
.page { max-width: var(--page-max); margin: 0 auto; padding: var(--main-pad); }   /* 1680，所有路由同宽 */
.card { padding: 16px 18px; border-radius: var(--r-lg); box-shadow: var(--shadow-1); border: 1px solid var(--border); }
.card + .card { margin-top: var(--sp-4); }
.section { margin-top: var(--sp-10); }           /* 标题行 border-bottom:1px --border-strong + padding-bottom:8px */
```

> **所有路由同宽，不给表单页单独收窄。** 切路由时外壳横向"呼吸"在长时审计场景里很干扰；文本可读长度已由 `.note{max-width:78ch}` 与 `.hint{≤40 字}` 锁住。`--page-max-narrow 1080` **只允许**用于局部：`<details>` 展开块、弹层/浮层正文、`code-block` 内的说明段落。

| 断点 | 侧栏 | 主区 | 每页变化 |
|---|---|---|---|
| ≥1600 | `--sidebar-w-lg` 224px | `--main-pad`；5 个 KPI 同排 | 详情 Tab1 图表双列；状态 3 卡 + 阶梯表全宽 |
| 1320–1599 | `--sidebar-w` 208px | 同上 | `.panel-grid.two` 双列（`minmax(0,1fr)`）；候选 380–420px + 弹性 |
| 1080–1319 | `--sidebar-w` 208px | 同上 | `.two / .three` 折单列（`--chart-min-col:520px` 阈值）；候选转纵向 |
| <768（扩展档） | 抽屉 260px | `padding: 16px 14px 64px` | 全单列；表格横向滚动；控件 44px；KPI 2 列 |

逐页要点：
- **实验台**：`新建实验` 与 `实验记录` 拆成两个 `.section`，新建表单默认**折叠为一行摘要条**「新建实验 · F 保真阶梯 · 12 任务 × 6 档 ›」，点击展开 → 记录表恒在首屏。
- **详情**：KPI `.metric-row` 间距 `--sp-8`；超过 5 块改 `repeat(auto-fit, minmax(180px,1fr))`。
- **候选**：`grid-template-columns: minmax(380px,420px) minmax(0,1fr); gap:16px`（现 `1fr/1fr` 是列宽失控根因）。
- **导出**：`契约校验` 卡在 `report` 生成后**上移到表单正下方**（它是本次操作的结论）。
- **状态**：六项就绪用 `repeat(auto-fit, minmax(300px,1fr))`（现 `repeat(3,1fr)` 导致每列仅 ~230px、路径溢出）。

### B2. 侧栏三态

| 态 | 触发 | 宽度 | 控件与规则 |
|---|---|---|---|
| 展开 | 默认（≥1080） | `--sidebar-w` 208px（<1600）/ `--sidebar-w-lg` 224px（≥1600） | `.sidebar-toggle` 32×32 在 brand 行右侧 |
| 图标轨 | 用户手动折叠 | `--sidebar-rail` 56px | token 已预留，**本期不实现**（半套折叠逻辑比没有更糟）；实现时每项 `title` + `aria-label`，选中态保留 `inset 3px 0 0 var(--accent)` |
| 抽屉 | <1080 | 260px，`position:fixed; inset:0 auto 0 0; transform:translateX(-100%)` | 顶部 `.appbar`（高 52px）左侧 44×44 菜单按钮，`aria-expanded` / `aria-controls="app-nav"`；遮罩 `rgba(22,25,29,.32)`；Esc 关闭；打开焦点进首个链接，关闭回还焦 |

- 持久化：`localStorage['wrl.sidebar']`，取值 `'expanded' | 'collapsed'`，仅对 ≥1080 生效，移动端不记忆。`App.vue` `onMounted` 读取，默认展开。
- **滚动模型（修"两条滚动条"）**：`.app-shell{height:100dvh}`；`.sidebar{height:100dvh; overflow:hidden}`，`.nav{overflow-y:auto}`；`.main{overflow-y:auto; overscroll-behavior:contain}`；`<768` 时 `.main{overflow:visible}` 交给 body（避免移动端双层滚动）。

### B3. 溢出策略

- **宽表**：`.scroll-x{overflow:auto; border:1px solid var(--border-subtle); border-radius:var(--r-md)}`；
  粘性表头 `thead th{position:sticky; top:0; z-index:1; background:var(--surface-sunken); box-shadow:var(--shadow-sticky)}`（`--surface-sunken` 为不透明实色，滚动不透明）；
  首列 `td:first-child, th:first-child{position:sticky; left:0; background:inherit; z-index:1}`，选中行改 `background-image:linear-gradient(var(--surface-selected),var(--surface-selected))` 叠加，避免覆盖底色后文字浮空；
  右缘渐隐 `.scroll-x.is-scrollable:not(.is-at-end)::after{content:''; position:sticky; right:0; width:28px; height:100%; background:linear-gradient(90deg,transparent,var(--surface-card)); pointer-events:none}`（JS 用 `scrollWidth>clientWidth` / `scrollLeft+clientWidth>=scrollWidth-1` 切 class）。
- **列宽分配**：逐档明细 11 列合计 700px（档 64 / 算子 148 / 成本 56 / n 44 / 准确率 68 / rho 60 / tau 64 / flip 56 / regress 68 / CR 52 / 闸门 72），`table{min-width:720px}` → **≥768 无横向滚动**；任务集表 `min-width:640px`、能力表 `min-width:620px`。文本列给 `min-width` + `max-width` 截断，数字列 `width:1%; white-space:nowrap`（贴右）。
- **长路径**（`lab_root` / `workspace` / `main_system.path`，例 `D:\智能排故Agent开发\workflow-research-lab`）：状态页整段路径用 `.path-block`（`word-break:break-all` + 2 行 clamp + 点击展开全文 + `title` 全量）；表格/行内单行场景用 `.path`（尾省略 + `title`）；需要同时看到头尾时用 JS 中间截断（head 28 / tail 18）。
  **路径一律 `12px` + `--text-2` 单色，不套 `--font-mono`**：中文与反斜杠在等宽栈里会回落到雅黑，字宽从 0.6em 跳到 1em，`\` 立刻对不齐；单色也避免"路径里蓝色片段"被误读成链接。**硬规则：任何路径必须有截断策略，绝不允许把卡片撑破或横向溢出。**
- **单元格文本分两类，处置相反**（判据：**这段文本是"用来定位的"还是"用来理解的"？定位 → 截断；理解 → 换行**）：

  | 类型 | 例子 | 处置 |
  |---|---|---|
  | **标识符 / 路径** | `envelope_spectrum_analysis`、`cand_0f3a…`、`main_system.path` | 单行 + 尾部省略 + `title` 全值 |
  | **审计载荷**（人写的解释） | 逐轮明细的「原因」、`issue.message`、`fidelity_note` | **允许换行，不截断**：`max-width:360px`、`line-height:1.5`、`vertical-align:top` |

  「原因」列被省略号吃掉一半，等于把唯一有信息量的字段废掉；反过来让 `envelope_spectrum_analysis` 换行会把行高撑成 3 倍。卡片内的说明文字同样不截断，`.note` 收在 `max-width:78ch`。
- **载荷列不得套说明文字样式**：`逐轮明细` 的「原因」现在是 `<td class="note">{{ row.reason }}</td>`（`ExperimentDetail.vue:1104`）——12px + `--text-3`，等于**全表最有信息量的一列字号最小、颜色最淡**。载荷列必须是 `td` 默认（13px / `--text-1`）+ 允许换行，不得降级成 `.note`。这是个极容易复发的顺手错误：写模板时给长文本套 `.note` 看起来"很对"。
- **行高按"这一行里有没有需要读的整句话"选**，不按"看起来挤不挤"：74 行矩阵各列都是短值 → `--row-compact 28px`；逐轮明细有「原因」长文本 → **必须** `--row-default 33px` 且允许该列两行；只读长表 → `--row-comfy 40px`。
- **DAG 横向提示**：`.dag-wrap{position:relative; overflow-x:auto; scroll-behavior:smooth}`，`tabindex="0" role="group" aria-label="候选工作流关系图，可横向滚动，焦点在图上时用左右方向键平移"`，`←/→` 平移 200px；上方常驻一行 `12px --text-2`「结构图 · 共 N 节点 / M 层 · 左右拖动查看」（N、M 是数据必须显示）。

### B4. 候选分栏与 DAG 降级

- ≥1320：`380–420px 列表 : 弹性结构`，两卡等高，列表 `max-height:560px; overflow:auto`（粘性表头）。
- 1080–1319：单列；列表 `max-height:320px`，选中后自动滚到结构卡并给一帧 `outline:2px solid var(--accent-border)` 提示。
- <768：**列表优先**——节点表为主视图；DAG 收进 `<details><summary>结构图（横向滚动）</summary>` 默认折叠（避免"第三列被裁切且无提示"）。`DagView` 小屏参数仅改常量：节点 `192→152`、`GAP_X 56→32`。
- 列宽：`候选` 132px `.mono`（11px）不换行；`节点` 40px；`组件链` 弹性 + 2 行 clamp + `title`。DAG 节点文案截断字符数按 design-system.md C9（18 / 26 / 24 / 30）。

---

## C. 状态与反馈规范

### C1. 首次加载（骨架屏）

`.sk`：`background: linear-gradient(90deg, var(--surface-sunken) 25%, #f1f4f8 37%, var(--surface-sunken) 63%); background-size:400% 100%; animation: sk 1.4s ease-in-out infinite; border-radius: var(--r-sm);`

| 区块 | 高度 | 数量 |
|---|---|---|
| 标题 | 26px × 40% 宽 | 1 |
| `.hint` | 14px × 60% | 1 |
| KPI 值 | 20px | 3–5 |
| 图表 | **240 / 300 / 340**（与真实容器同档，防跳） | 按 Tab 预算 |
| 表格 | 表头 28px + 6 行 × `--row-default` | 6 |
| 就绪卡 | 96px | 6 |

必现骨架：详情（现 `loading` 未使用、整页空白 → 最严重）、候选、状态、实验记录。
`@media (prefers-reduced-motion: reduce){ .sk{animation:none; background:var(--surface-sunken)} }`

### C2. 空状态（`.empty` 扩展：`.empty-title` 13px `--text-1` + `.empty-hint` 12px `--text-2` + `.empty-action`；`padding:24px 0`，居中）
**文案必须说明"为什么空"，不允许「暂无数据」。**

| 场景 | `.empty-title` | `.empty-hint` | 主行动 |
|---|---|---|---|
| 无实验 | 还没有跑过实验。 | M 通道最便宜，先用它确认量具还有读数。 | `用默认参数跑 M`（secondary） |
| 无候选 | 这个任务枚举不出候选。 | 换一个带 label 的 diagnosis 任务，或先看数据与就绪。 | `换任务`（聚焦选择器） |
| 无产物 | 还没有导出过。 | 先在候选空间选定一个候选，再回来生成导出件。 | `去候选空间` |
| 无事件 | 这次运行还没有写入事件。 | 运行中会实时追加；刷新页面可完整重放。 | `刷新` |
| 无逐轮数据 | 这个（任务, 臂）没有逐轮记录。 | 该臂在到达这个任务前就耗尽了预算——这是结果，不是缺数据。 | `换一组` |
| 无校验问题 | 契约校验零问题。 | error 0 / warning 0：这份导出件可直接发布。 | — |

### C3. 错误（`.alert` 族，四类分离）

`.alert.alert--danger`：左侧 `inset 3px 0 0 var(--danger-fg)`、标题 `13px/600`、正文 `12px --text-2`、右上关闭按钮 `26×26`（`.btn.icon`，`aria-label="关闭"`）、`role="alert"`。**`loadRounds` 的失败必须从全局 `failure` 拆出**为 `roundsError`，渲染成该卡片内的 `.alert.alert--warning`（无关闭按钮、`role="status"`），页面其余部分照常显示。

| 类型 | 判定 | 标题 | 正文 | 行动 |
|---|---|---|---|---|
| 网络不可达 | `fetch` 抛 TypeError | 连接不上后端 | `127.0.0.1:8100` 无响应。启动：`cd backend && python -m lab.serve` | `重试`（secondary）`复制启动命令`（ghost） |
| 4xx 拒绝 | `ApiError.status < 500` | 后端拒绝了这次请求（{status}） | **后端 `detail` 原文照录**（它是信息，不翻译、不截断） | `修改参数`（聚焦冲突字段）`重试` |
| 5xx | `status ≥ 500` | 后端出错（{status}） | 原文 `detail` + 「已写入的事件不会丢，可在详情页的事件标签里看到进度」 | `重试` `查看事件` |
| 局部失败 | 单卡 / 单接口 | 这一段没取到 | 「{api} 返回 {status}：{detail}」 | 无重试（或 `换一组`） |

不可重试情形显式说明：如保真档位缺参考档（后端拒绝）→ 正文追加「参考档是所有相关性的基线，必须包含」，行动只给 `修改参数`，不给 `重试`。

**状态徽章形状双编码**（design-system.md C5，禁止颜色单一编码）：

**语义色不得只染文字**：颜色必须与形状/底色成组出现。反例实测 4 处（`ExportCenter:197/248`、`StatusPage:280` 用 `style="color:var(--text-dim)"`；`ExportCenter:276` 用 `var(--warn)`）——把 `--warn` 降级成"红色的一句话"，色弱用户拿不到形状与底色那层编码。要么给 `.badge`（形状 + 底 + 边），要么用 `.tag`（中性），**不要用文字色单独承载语义**。

> **`.tag` 与 `.badge` 是双轨，不得混用**：判定口诀是 **描述数据的用 `.tag`，描述状态的用 `.badge`**。
> `.tag`：`38 个`、`300px`、`n=37`、`74 任务`、`fidelity`——回答"这是多少 / 属于哪一类"。
> `.badge`：`completed`、`blocked`、`未命中`、`n/a`、`参考`——回答"这个结果好不好 / 走到哪一步"。
> 混用的后果是形状编码失去意义：一旦计数也用三角/方块，用户就无法靠形状分辨"这是状态"。

| 状态 | 类名 | 形状 | 边框 |
|---|---|---|---|
| 通过 / 已完成 / 可导出 | `.badge.pass` | 实心圆 | solid |
| 失败 / 不可发布 | `.badge.fail` | 实心方块 | solid |
| 阻塞 / 漂移 / 排队 / 未命中 | `.badge.blocked` | 实心三角 | dashed |
| 运行中 | `.badge.running` | 空心圆 | solid |
| 未判定 / n/a | `.badge.undetermined` | 横条 | dashed |
| 参考档 | `.badge.ref` | 实心圆（紫） | solid |

**徽章两档（无 `lg`）**

| 档 | 高度 / 行高 | 形状 | 内距 | 用在哪 |
|---|---|---|---|---|
| `md`（默认） | 18 / 16px | 7px | `0 6px` | 卡片头、状态页、实验记录 |
| `sm`（`.badge--sm`） | 16 / 14px | 6px | `0 5px` | 行高 28px 的密集表（逐任务矩阵 74 行、候选列表） |

- **`sm` 的理由是比例，不是"装不下"**：`18 + 2×4` 的 `md` 在 28px 行里占 64%，判定列会盖过数据列成为视觉主角；`sm` 占 57%、上下各留 2px。真正会把 28px 行撑破的是"沿用 7px 内距"（18+14=32）——**compact 档先把 `td` 内距降到 `4px 10px`，再谈徽章档位**，否则会误诊成"徽章太大"。
- **空心圆在 `sm` 档把描边降到 1px**（内径 4px）：6px 的空心圆沿用 1.5px 描边后内径只剩 3px，肉眼读成实心圆，`running` 会与 `pass` 混淆。**形状会静默退化**——灰阶截图上看不出，因为形状还在、只是"空心"没了。三角 `clip-path` 不变，方块 `border-radius` 1px，横条 7×2 → 6×2。
- **禁止 `lg`**：有了更大的徽章，作者就会用它来强调；强调是字号与布局的职责，不是徽章的。
- **同一 `.tagline` 内必须同档**：`sm` 旁边放 18px 的 `.tag` 会立刻把 1px 的问题带回来。`.tagline > *` 统设等高即可。

### C4. 进行中（流式进度）

**进度条 + 计数器并用**：`total` 已知 → 确定进度条（`.progress-track` 高 4px、底 `--surface-sunken`、填充 `--accent`、`transition: width var(--dur-slow)`——宽度是慢变量，160ms 会显得跳）+ 右侧 `done/total`；`total=0` → 不确定条（top 2px 条纹流动；reduced-motion 下退化为 30% 静态填充）+ 「已执行 N 次，总数待定」。主行：`进行中 · 12 / 72 · 已用 01:23`，次行是**翻译后**的当前步骤（12px `--text-2`）。容器 `role="progressbar" aria-valuenow/min/max`。

**事件类型 → 中文映射（`eventLabel(type, payload)`；未知类型回退 `未知事件 · ${type}`，不吞原始串）**

| 事件 | 文案 |
|---|---|
| `experiment.started` | 已开始执行 |
| `instrument.plan` | 规划：{total} 个任务，统一跑 {level_id} 档 |
| `fidelity.plan` | 规划：{tasks} 任务 × {rungs} 档位 |
| `rung.started` | 开始跑档位 {level_id}（成本 {cost}×） |
| `rung.finished` / `rung.report` | 档位 {level_id} 完成：rho={rho} · flip={flip} |
| `task.started` | 执行第 {index}/{total} 个任务 · {task_id} |
| `task.completed` | 任务完成：{task_id} 判定 {label_outcome} |
| `instrument.report` / `fidelity.report` | 汇总报告已生成 |
| `search.calibration_started` | 标定阶梯成本（每任务只测一次，单独报告） |
| `search.calibration_rung` | 标定档位 {level_id} |
| `search.calibration_finished` / `search.calibrated` | 标定完成：可靠档位 {level_id} |
| `search.begin` | 任务 {task_id} · 臂 {arm} 开始，预算 {budget} |
| `search.plan` | 候选空间 {size} 个，预算 {budget} |
| `search.budget` | 预算确认：每任务 {budget} |
| `search.expanded` | 空间扩张到 {size} 个候选 |
| `search.round_started` | 第 {round_index} 轮开始 |
| `search.round_finished` | 第 {round_index} 轮完成：选中 {candidate_id} · 判定 {label_outcome} |
| `search.converged` | 提前收敛：{reason} |
| `search.confirmation_started` | 用全保真复核 {candidate_id} |
| `search.confirmation_finished` | 复核完成：{outcome} |
| `search.confirmation_skipped` | 跳过复核：{reason} |
| `search.report` / `search.summary` | 汇总报告已生成 |
| `experiment.completed` | 运行结束：{status} |
| `experiment.failed` | 运行失败：{error} |

跑完：`.toast`「实验已创建：{name}」+ 行动 `查看详情`；实验记录表对应行底色闪一次 `--surface-selected`（reduced-motion 下只改底色不闪）。

### C5. 成功 / 破坏性

- **Toast**：右上 `top:64px; right:24px`，宽 320px，堆叠 `gap:8px`，`role="status" aria-live="polite"`；成功 4s 自动消失，**含操作的 8s**，错误不自动消失且必须有关闭；移动端改底部 `bottom:16px; left:12px; right:12px`。
- 复制成功用**按钮内反馈**（§D4），不发 toast（避免噪声）。
- **破坏性**：当前 UI 无删除入口。若接入 `deleteArtifact`：不做 modal，改用行内二次确认（该行展开为「确认删除产物 {id}？产物文件会一并删除，不可恢复。」`删除`（danger-solid）`取消`（默认焦点）），并在 8s toast 内给 `撤销`（软删除可恢复）。

---

## D. 交互细节

### D1. 按钮与反馈

1. **尺寸**：默认 `--h-md 30px`（`padding:0 13px`、圆角 `--r-md`）；主提交 `--h-lg 36px`；表格内小按钮 `--h-sm 26px`；移动端 ≥44px。
2. **状态**：hover 走 design-system.md C1 表（secondary 底 `--surface-sunken`、边 `--text-3`）；`:active` 加 `--shadow-inset`（按下感，不做位移以外的动画）；`:focus-visible{outline:2px solid var(--accent); outline-offset:2px}`；`disabled` 用底/字/边三值替换，**禁用 `opacity`**。
3. **loading**：`aria-busy="true"` + `disabled` + 左侧 12px `currentColor` 旋转环 + 进行时文案（`启动中…` / `生成中…` / `请求中…`）；`min-width` 锁定原宽度，并用 `data-idle` 幽灵文本占位，避免宽度抖动。防重复提交双保险：`disabled` + 函数首行 `if (busy.value) return`。
4. **每屏唯一 primary 分配**（硬规则）：

| 页面 | 唯一 primary | 说明 |
|---|---|---|
| `/experiments` | `开始实验` | 表单内，`--h-lg`；`刷新`、`用默认参数跑 M` 均为 secondary |
| `/experiments/:id` | **0 个** | 只读页；`刷新` secondary，`下载 JSON`（若有）secondary |
| `/candidates` | `让模型提议` | 唯一会消耗真实额度的提交动作；`重新枚举` secondary |
| `/export` | `生成并校验` | `下载 JSON` 是 secondary（下载不是提交） |
| `/status` | **0 个** | `刷新`、`测试一次往返` 均 secondary（后者花钱但不是"提交"语义） |

5. **提交后的落点**：不整页静默跳走。原地显示进度（§C4），完成后 toast + `查看详情`；记录表新行高亮一次。

### D2. 表单（实验台 5 字段重排）

四个 `<fieldset class="form-group">` + `<legend>`（12px/600 `--text-2`）：

1. `跑什么`：通道用 **`.segmented`** 三选一（sunken 轨道 + 选中项浮起为白底 `--surface-card` + `--shadow-1` + `--text-1` / 600 + 边 `--border-subtle`，**不再是 primary，也不是左竖条**），`role="tablist"` + `aria-selected`。
2. `跑多少`：任务数上限 / 数据集 /（search）单任务。
3. `怎么算`：分析路径 /（search）**关闭四臂对比时**的算法选择用 `.segmented` 四选一（互斥）、预算、轮数上限、候选上限、四臂对比（复选）。
4. `命名并提交`：实验名（预填 `fidelity-run`）+ 右侧 `开始实验`（唯一 primary）。

**`.segmented` 与 `.toggle-tile` 的分工（不可互换）**

| 组件 | 表达的语义 | 用在哪 | 选中编码 |
|---|---|---|---|
| `.segmented` | **互斥单选**（选一个，另一个自动失效） | 三通道 M/F/S/A；关闭四臂对比时的算法臂 | 选中项"浮起"：白底 + `--shadow-1` + 600 + `--border-subtle` |
| `.toggle-tile` | **可叠加多选**（各项独立开关） | 保真档位 5 档；参考档用 `.locked` | tonal 底 + 右上角 `14×14` 圆勾 |
| `.choice-chip` | **已废除**（原"tonal + 左侧 3px 竖条"方案） | 不再使用 | — |

> **档位绝不能用 `.segmented`**：它表达互斥，而档位是可多选；反之通道用 `.toggle-tile` 会让用户以为能同时开两条通道。左竖条已收回到"侧栏当前页"专用（§0 第 14 条）——在 30px 高的 pill 里竖条会切掉圆角，也与导航的当前页语义打架。

- **排布**：`.form-grid{display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px 16px}`；label `12px --text-2` + `margin-bottom:4px`、固定 `min-height:18px`，控件 `--h-md 30px` 同高 → **基线天然对齐**，无需 `align-items:flex-end`。动作区独立一行：`.form-actions{border-top:1px solid var(--border-subtle); margin-top:16px; padding-top:14px; display:flex; justify-content:flex-end; gap:8px}`。
- **校验时机**：`blur` 校单字段 → `submit` 全校并聚焦第一个错误 → 出错后 `input` 实时消错。错误：控件下方 `.field-error`（12px `--danger-fg`，带 `!` 图标而非仅红色）+ 边框 `--danger-fg` + 环 `#f9dbd9`，控件 `aria-invalid="true"` + `aria-describedby`。
- **字段规则（文案即错误串）**：实验名必填、≤60 字符、`[\w\u4e00-\u9fa5-]`，否则「实验名只能包含中英文、数字、下划线与短横线」；任务数上限必填整数 `1..带 label 任务总数`，越界在 `blur` 时收紧并提示「已收紧到 74（带 label 的任务总数）」（**不得静默 clamp**）；空值 →「任务数上限不能为空」，**不得 `?? null` 传给后端**；预算/轮数 1–2000；候选上限 8–200。数字输入 `type="number" inputmode="numeric" step="1"`、`text-align:right`、`--font-numeric`、宽 ≥84px、`@wheel.prevent` 防误改。
- **单位与帮助**：单位进 label 括注「任务数上限（≤74）」；帮助文案 12px `--text-2`、单行 ≤34 字。
- **联动提示（必做）** `.form-hint-live`（12px `--text-2`，随输入实时更新）：
  `将执行 12 个任务 × 6 个档位 = 72 次真实执行`；search：`预算 60 × 4 臂 × 17 任务；轮数上限 400`；超上限时变 `--warning-fg`：「只能跑带 label 的 74 个任务，超出部分会被后端拒绝」。这把 `labelled_count` 的关系从注释变成界面事实。

### D3. 表格

- 视觉全部按 design-system.md C4：`td` `7px 10px`、行高 33px、表头粘性、无斑马纹（只读长表 >40 行可用 `--surface-sunken` 间隔行）。
- 交互：`tr:hover` → `--surface-hover`；`tr.is-selected` → `--surface-selected` + `inset 2px 0 0 var(--accent)`；可点击行 `cursor:pointer` + `tabindex="0"` + `aria-selected`，Enter/Space 选中。
- **排序结论**：只有「实验记录表」加排序（时间/状态/通道，表头点击 + `aria-sort`）。**候选表与逐轮表不排序**——候选顺序即枚举确定性顺序（`candidate_id` 可复现），改排序会破坏"同一任务必然同一 id"的语义；改为 caption 常驻「按深度升序，与枚举顺序一致」。逐轮表 caption「按轮次升序」。
- 行高档位：候选列表 `--row-compact 28px`，审计表 `--row-default 33px`，产物列表 `--row-comfy 40px`。
- **长表：限制高度，不折叠内容**（口径以 design-system.md §C4「长表」为准，我上一版写的"折叠前 60/40 行"作废——见 §H）。
  - 容器 `max-height:560px` + `overflow:auto` + 粘性表头（≈20 行 compact / 17 行 default）。
  - caption 固定写 `共 {{ rows.length }} 行`，**不随滚动变化**。
  - **默认不折叠、不做"显示前 N 行 + 展开"**。理由与 §H 自我修正同源：折叠＝数据不在视野里，读者必须主动点击才知道有没有失败任务，而审计工具的可信度恰恰来自"我能看见全部"；`max-height` + 滚动条则是"换视口"，数据在 DOM 里、滚动条本身就在提示还有更多。一个是隐藏，一个是换视口，不能混为一谈。
  - 只有 **>200 行**才引入分页（当前最大 74 行，未触发；`逐轮明细`单个 (任务, 臂) 上限 400 轮会触发 → 每页 200 + `第 1/2 页`）。
  - **`ExperimentDetail` 现有的 `slice(0,80)` 必须删除**：它是隐藏，不是换视口。若因性能必须截断，则写明「前 80 轮 / 共 N 轮」并提供"显示全部"——但优先做法是交给 `max-height` 滚动。
- **隐藏式截断黑名单（`slice` 三处，实测行号，必须改）**：
  | 位置 | 现状 | 为什么最坏 |
  |---|---|---|
  | `ExperimentDetail.vue:692` | `Object.entries(task_outcomes).slice(0, 60)` | **最隐蔽**：任务集 74 个 → 静默吞 14 行，且在 `computed` 里，页面完全看不出还有别的，读者会以为这台实验只跑了 60 个任务 |
  | `ExperimentDetail.vue:1100` | `searchRounds.rounds.slice(0, 80)` | 轮次可到 400，截断后"没有失败轮次"这个结论可能是假的 |
  | `ExperimentList.vue:393` | `row.error.slice(0, 110)` | **不可逆**：把错误信息截成字符串（不是 CSS 省略）且无 `title`，全文永久丢失——最该先改 |
  合法用途仅四类，别混入：`ExportCenter:48`（生成 slug）、`DagView:131`（节点内 26 字符 + `<title>` 全值）、`ExperimentList:412`（时间格式化）、以及 `571/632` 的 top-N 排行（但必须按下条标注）。
- **完整性硬规则**：**凡界面呈现的数据量 ≠ 实际数据量，必须在可见位置写明差额**。三类场景同一原则：偷偷少列（`slice`）、偷偷少画（top-N 图）、偷偷省字段（`error` 截断）。取 top-N 的图必须在标题或 caption 写「前 14 / 共 N」（N 用变量渲染，不写死），例：`信用最高的 14 个组件（共 87）`。

### D4. 复制与下载

- `.btn.icon` + SVG 双矩形（`--icon-sm 14px`，`stroke-width:1.5`）+ `.btn.icon` 盒 `26×26`，紧跟值右侧 `--sp-1`；`aria-label="复制 {值}"`。点击 → 图标变勾 + 气泡「已复制」**停留 1.2s**；失败 → 气泡「复制失败，请手动选择」（`navigator.clipboard` 失败回退 `textarea + execCommand`，再失败才提示）。
- 复制点：实验 id / 候选 id / 产物 id / `workflow_id` / `main_system.path` / `lab_root` / curl 片段 / 完整 JSON / 启动命令。
- 下载：`.btn.secondary` + `download`，文案 `下载 JSON`，同排显示文件名 `{artifact_id}.workflow.json`（现裸 `<a>` 用户不知道下什么）。

### D5. 键盘与无障碍

- **skip link**：`<a class="skip-link" href="#main">跳到主内容</a>`，`position:absolute; top:-40px`，`:focus{top:8px; left:8px}`，`--surface-card` 底 + 边框 + `z-index:70`；`<main id="main" tabindex="-1">`。
- **焦点（两套机制，token 已拆开，禁止混用）**：
  - 按钮 / 链接 / tab / 行：`outline: var(--focus-ring)` + `outline-offset: var(--focus-ring-offset)`（2px，可偏移、不占布局）；表格行用 `outline-offset: -2px` 防裁切。
  - 输入框 / 下拉 / 复选：`border-color: var(--accent)` + `box-shadow: var(--focus-halo)`（`0 0 0 3px var(--accent-ring)`）。**不能用 outline**——它会把同排控件推 1px，并与 1px 边框叠成双线。
  - 混用的后果是 focus 环在深底（`--surface-sunken`/抽屉遮罩上）消失，验收单独查这一条。
- **aria 清单**：侧栏 `aria-current="page"`；抽屉 `aria-expanded/aria-controls`；tabs `role="tablist"` + `role="tab"` + `aria-selected` + `aria-controls`，面板 `role="tabpanel"` + `aria-labelledby`；`.segmented` 用 `role="radiogroup"` + `role="radio"` + `aria-checked`（互斥语义，不要用 tablist），`.toggle-tile` 组用 `role="group"` + `<input type="checkbox">`（真复选，不要用 aria-pressed 模拟）；表格 `<th scope="col">` + 首列 `<th scope="row">`（候选表、逐档表、任务集表、能力表）；徽章不得是唯一信息载体（旁必须有文字或形状）；进度 `role="progressbar"`；toast `role="status"`。
- **图表**：容器 `role="img"` + `aria-label` 写**结论 + 关键数字**（例：`各档保真度：5 档中 2 档通过闸门（rho≥0.8 且 CR≤0.25）；F2 rho 0.31，flip 0.42`）；`<figure>` 内加 `.sr-only` 一句摘要；每图給 `details`「查看数据表」提供同数据表格（色弱/读屏等价路径，同时满足"数据不隐藏"）。
- **`--border-control` 合规**：输入/下拉/复选/默认按钮边框必须 3:1（design-system.md B1.2），禁止退回浅灰。
- **prefers-reduced-motion 关闭项**：`.sk` shimmer、spinner 旋转（改静态「⋯」）、进度条纹、`--shadow-inset` 以外的一切位移、图表初始/更新动画（`animationDurationUpdate: 0`）、toast 位移（改纯透明度）、`scroll-behavior:smooth`（改 auto）、记录表新行闪烁、`running` 徽章的 1.6s 呼吸。统一：`@media (prefers-reduced-motion: reduce){ *,*::before,*::after{animation-duration:.01ms!important; animation-iteration-count:1!important; transition-duration:.01ms!important} }` + 逐项覆盖。

---

## E. 数据呈现规则

### E1. 数字格式化（统一 `fmt` 工具，返回 `{text, title}`；数值规则以 design-system.md C7 为准）

| 量 | 显示 | 示例 | title（原值/口径） |
|---|---|---|---|
| 比例 / 准确率 / 覆盖率 / hit_rate | 一位小数百分比 | `83.8%` | `0.837838（n=37）` |
| rho / Kendall tau | 两位小数，负号用 U+2212 | `0.81` / `−0.32` | `0.812308` |
| flip / regression / CR | 三位小数 | `0.037` | `0.037037` |
| 成本倍率 | 最多两位 + `×`（KPI 用 `--unit`） | `0.45×` | `estimated_cost 0.45` |
| 后验均值 / std | 四位小数，**仅表内**，不进 KPI | `0.5123` | — |
| 计数 | 千分位整数 | `1,204` | — |
| 轮数 / 节点数 / 任务数 | 整数 | `400` | — |
| 无数据 | `—`（U+2014），色 `--text-3` | `—` | 「该档全部 blocked，没有可评分项」 |
| 不适用 | `n/a`（11px mono，`--text-3`）+ `title` 说明原因 | `n/a` | 后端原文 |
| 度量存在但未达成（`first_correct_cost=null`） | 徽章 `未命中`（warning 三角） | `未命中` | 「该臂在预算内没有拿到可验证正确结论」 |
| 真值 0 | 必须显示 `0`，**不得显示为 `—`** | `0` | — |

禁止 `?? 'n/a'` 与 `?? '—'` 混用；禁止裸浮点（`0.837838`、`0.937141`）出现在任何 UI 文本；同一指标不得百分比与小数混排。数字列 = 右对齐 + `--font-numeric` + 固定小数位，**无衬线**（见 §0 第 3 条）。

### E2. 时间

- 表格与元信息用**绝对时间**：`YYYY-MM-DD HH:mm`（本地时区），`title` 给 ISO UTC 全量。**不再出现 `2026-11-28T13:58:06Z` 裸露**，也不再用 `replace('T',' ').slice(0,19)`（会丢掉时区语义）。
- 相对时间只用于两处：实验记录表 <24h 的行（`3 分钟前`，title 绝对）、进度与 toast 的时长（`已用 01:23`，是时长不是时刻）。
- 时区统一按浏览器本地渲染，`details` 里声明「所有时间按本机时区显示，title 中为 UTC」。
- `wall_seconds` → `12.4s`；>60s → `1 分 12 秒`。

### E3. 图表卡片结构模板

```html
<section class="card chart-card">
  <header class="card-head">
    <h2 class="chart-title">结论式标题（数据填充，≤24 字）</h2>   <!-- 16px/600 --text-1 -->
    <span class="caption">怎么读：…（≤48 字，一句）</span>        <!-- 12px --text-2 -->
  </header>
  <figure class="chart-figure">
    <div ref="host" role="img" aria-label="…"></div>
    <figcaption class="chart-foot">口径与陷阱：…（≤80 字，超 2 行改 details）</figcaption>  <!-- 12px --text-2 -->
  </figure>
</section>
```

层级：标题（是什么结论）＞ 怎么读（横轴/纵轴/颜色各代表什么）＞ 图 ＞ 脚注（口径、非单调、陷阱）。`.card-head{margin-bottom:10px}`、`.chart-foot{margin-top:8px}`。图表容器高度只有 `240/300/340`；`grid` 用全局 `{left:8,right:16,top:36,bottom:8,containLabel:true}`。**标题必须由数据算出来**，不得写死结论（换数据时会变成假话）。

**7 个改写示例**（`{}` 为运行期填充；「怎么读」为固定文案）

| 现标题 | 新标题模板 | 怎么读 |
|---|---|---|
| rho 与翻转率 | `{pass}/{n} 档能替代全保真（闸门 rho≥0.8 且 CR≤0.25）` | 柱=该档与全保真的排序相关 rho，越接近 1 越像；红线=逐任务标签翻转率，越接近 0 越稳。两者都过才可替代。 |
| 两两翻转矩阵 | `哪两档互换会把判定改掉：最差一对 {a}→{b} 翻转 {x}%` | 行档换到列档后判定发生变化的任务占比；对角线恒为 0，**颜色越深＝越不可互换**（越坏）。 |
| 成本—准确率 | `省下的成本有没有买走准确率：{n} 档中 {k} 档在闸门内` | 每点一档：横轴估计成本、纵轴标签准确率；左上=又便宜又准，同成本两点的高度差＝削减哪根轴的价值。 |
| 逐任务 utility 分布 | `均值之外：{worst} 档有 {m} 个任务落在最低四分位` | 每档在全部任务上的 utility 箱线；箱体重叠＝差异在噪声里，长尾来自故意喂差数据的合同检查。 |
| 四臂成本 | `谁先拿到可验证正确结论：{arm} {cost}，比最慢省 {delta}` | 横轴=首次命中前的花费，越短越快；`未命中` 徽章的臂没有可比的成本，它不是更便宜。 |
| 学习曲线 | `策略什么时候开始相信正确答案：第 {r} 轮，花掉 {c}` | 蓝线=策略当前的最高后验均值；绿阶跃=实际已找到正确；绿阶跃晚于蓝线上升＝过度自信。 |
| 组件信用 | `信用被谁拿走：前 {k} 个组件占 {share}，其中 {p} 个是共享前缀` | 灰=所有候选共享的前缀（含它等于没区分）；紫=真正有区分力的组件。 |

补一条：`事件类型分布` → 标题 `{n} 个事件，其中 {failed} 个 failed`／怎么读「按类型计数；红=failed、绿=completed、青=其他。若几乎全是 blocked，问题在量具不在工作流。」

---

## F. 优先级

> 视觉改造按 design-system.md §G 顺序并行推进；其步骤 1（token 替换）与 2（选中态 + 徽章双编码）顺带修掉本表 P0-2 与 disabled/对比度问题。

**P0（必须做：影响正确性、直接花钱、或让一类用户完全无法操作）**

1. **详情页补 `watch(() => props.id)`**：现只在 `onMounted` 拉数据，在详情页内切实验（点另一行 / 手改 hash）时 URL 变了内容不刷新——用户会拿 A 实验的结论当 B 实验读。错误数据比没数据更坏。
2. **删除 `text-transform: uppercase`**：`anchored_sct`→`ANCHORED_SCT`、`带 label`→`带 LABEL`，破坏标识符可复制性与术语一致性。
3. **局部失败不覆盖整页**：`loadRounds` 的 404 现写进全局 `failure` 并盖住整页，一次"该臂没走到这个任务"的正常结果会让整份报告看起来坏了。拆出 `roundsError`。
4. **表单校验 + 联动提示**：现可提交 `0`/负数/空值，直接产生一次真实执行（真花钱）或一个无意义的运行；`labelled_count` 关系只写在注释里。
5. **表格粘性表头 + 首列粘性**：520px 滚动区里表头会滚走，11 列数据读错列＝读错结论。
6. **骨架屏落地（`loading` 真正使用）**：详情页首次进入整页空白，被误判为"没数据/坏了"。
7. **焦点可见 + skip link**：键盘用户当前完全无法定位焦点，是一类用户被整体挡住。同时把控件边框换成 `--border-control`（1.4.11 合规）。
8. **长路径溢出**（状态页 `D:\智能排故Agent开发\workflow-research-lab` 撑出卡片）：改 `.path-block` 2 行 clamp + 点击展开 + `title`，`minmax(0,1fr)` 兜住列宽。

**P1（显著提升，按序做）**

9. 侧栏分组 + 抽屉（<1080）+ 单滚动模型 + `wrl.sidebar` 持久化。
10. 页面骨架模板：面包屑、≤40 字 `.hint`、长 hint 进 `details`、返回入口。
11. 详情页标签重命名 + `?view=` 记忆 + `v-show`/`resize` 不闪烁；搜索通道补 4 标签。
12. 实验台拆两个 `.section`（新建默认折叠）+ 通道改 `.segmented` + 每屏唯一 primary。
13. 候选分栏 380–420px + 弹性、DAG 横向提示与小屏列表优先。
14. 状态页六卡 `auto-fit 300px`；`kinds`/`datasets` 原始 JSON 改「键 值」对齐列表（键名 mono、值右对齐）。
15. 错误四分类型 + 可重试矩阵；进度事件中文映射；toast 规范；提交后的「已创建」确认。
16. 数字/时间格式化统一 `fmt` + 7 张图表卡片改写（结论式标题 / 怎么读 / 脚注）。
17. 表格行选中与键盘化、长表 `max-height:560px` + 粘性表头 + 行数常驻（**不折叠**，>200 行才分页）。
18. 一键复制点 + 下载按钮化。
19. 六条空状态文案与主行动。

**P2（锦上添花）**

20. 实验记录表排序（其余表不排序）。
21. 破坏性操作的二次确认 + 撤销 toast（当前无入口）。
22. `--sidebar-rail` 56px 图标轨（token 已预留，本期不实现）。
23. DAG 节点 hover 高亮依赖链、点击滚到节点表行。
24. `details` 数据表替代视图（读屏/色弱完整等价路径）。
25. 数字滚轮防误改、表单脏数据 `beforeunload` 提醒。

---

## 给前端的 5 条机械执行约束

1. 类名与文案按本文件逐字实现；CSS 只引用 design-system.md 的 token。**字面量的唯一合法位置是 `frontend/src/tokens.ts`（canvas 用）与 `styles.css` 的 `:root`（DOM 用）**——`DagView.vue` 现有 12 处、`ExperimentDetail.vue` 41 处、`useECharts.ts` 13 处必须全部清零。
2. 任何"隐藏/截断"必须同时**可见地声明总量**：`共 214 行`、`前 80 轮`、`共 N 节点`。这是本项目「如实报出」的底线。
3. 后端返回的 `null` 不得转成 `0` 或 `''`；按 §E1 三态处理，并在 `title` 说明为什么没有。
4. 后端 `detail` 原文一律照录：不改写、不截断、不折叠进 tooltip（它是信息，不是噪声）。
5. 每屏 `primary` 数量 ≤1，且必须命中 §D1.4 的分配表；`--accent` 出现在非交互元素上即为 bug。
6. **写类要"自足"**（design-system.md §E.26）：新类必须自带**字号 / 颜色 / 行高 / 最大宽度（或 `white-space` 策略）**四维，缺一维调用点就会外挂 inline style。判据反过来用：**某类被 inline 覆写 >30%，判定"类设计不完整"，不是"用得不对"**（`.note` 在 `td` 上 71%）。写视图时若发现自己要写 `style=`，先问"是不是缺一个变体/组件"，而不是就地补属性。
7. **新增类名前 grep 一遍全仓**（1 秒成本）：`.sub` 在侧栏是品牌副标题、在表格里想表达"次级说明"，同名两义是典型的类名通胀——现已改 `.subline`。同名不共存，改名不共用。

---

## G. 验收清单（机械可执行：前端自测 + team-lead 抽查）

### G1. grep 项（在 `frontend/src` 下执行；右侧为改造**前**实测基线，交付后必须为 0）

| # | 检查 | 命令 | 基线 |
|---|---|---|---|
| 1 | 裸十六进制（vue / css / ts 全量） | `grep -rnE '#[0-9a-fA-F]{3,8}\b' . --include=*.vue --include=*.css --include=*.ts` | **53** vue + **13** ts + `styles.css` token 定义块；交付后**只允许命中 `tokens.ts` 与 `styles.css` 的 `:root`**（`ExperimentDetail.vue` 41、`DagView.vue` 12 全清零） |
| 2 | 图表/DAG 取色通道 | `grep -rn 'palette\.' .`（应全部经 `tokens.ts`） | canvas 读不到 CSS 变量，故 ECharts 的 `theme`/`palette` 一律从 `frontend/src/tokens.ts` 取（`getComputedStyle` 读 `--series-*` 等）；`tokens.ts` 是**唯一**允许出现 fallback 字面量的文件。DAG 在 DOM 里，直接 `stroke="var(--success-fg)"` 或 class，不写 `:fill` 字面量 |
| 3 | 图表 grid 硬编码 `left` | `grep -rnE 'grid: \{' views/*.vue useECharts.ts` | **7 处**：`useECharts:93`(52)、`Detail:179`(62)、`354`(168)、`431`(92)、`575`(132)、`635`(320)，另 `119/498` 只覆盖 `top` |
| 4 | `containLabel: false` | `grep -rn 'containLabel: false' .` | **4**（179/354/431/575/635 中的长标签图） |
| 5 | `text-transform` | `grep -rn 'text-transform' . \| grep -v '/\*\|//'`（**必须排除注释**，否则规范里那句"不用 text-transform"会被自己算成违规） | 基线 1，现为 **0**（剩余命中均为注释） |
| 6 | `tabular-nums`（应 >0） | `grep -rn 'tabular-nums' .` | **0** |
| 7 | `transition: all` | `grep -rn 'transition: all' .` | 0 ✓（保持） |
| 8 | 非标准字重 | `grep -rnE 'font-weight: (550\|650)' .` | **4**（`styles.css:101/139/464/502`） |
| 9 | `disabled` 用 `opacity` | `grep -rn 'opacity' . \| grep -v '/\*\|//\|@keyframes' -` 逐条看上下文 | 基线 6。**合法的只有两处**：`@keyframes badge-pulse` 的 `1 → .45 → 1`（`running` 徽章唯一的允许动画）。其余必改：`ExperimentList:341` 的 `style="opacity:.65"`（档位按钮内的 `operator · cost`，改 `--text-3`）、`ExperimentList:183` 的 `.rung-fixed{opacity:1}`（为绕开 disabled 而写的补丁，随 `.toggle-tile.locked` 删除）。`styles.css` 的 `button:disabled` 已改为底/字/边三值 |
| 10 | Unicode 几何图标 | `grep -rn '[▤◈⇥◎]' .` | **4**（`App.vue` 导航，改 `--icon-md 16px` SVG + `20px` 盒） |
| 11 | Web 字体死声明 | `grep -rn 'JetBrains' .` | **1**（`styles.css:18`，删除） |
| 12 | 白卡套白卡 | `grep -rnE 'class="card"[^>]*background' views/*.vue`（**不要**写成 `<div class="card"` —— 214 行是 `<div v-if="selected" class="card" …>`，前置属性会让它漏掉） | **3**（`CandidateExplorer.vue` 214/300/308，改 `.panel-inset`） |
| 13 | 隐藏式截断（数据完整性） | `grep -rn 'slice(0' views/*.vue components/*.vue` | **8 处**，其中 **3 处必须改**：`ExperimentDetail:692`（任务矩阵吞 14 行）、`:1100`（轮次 80/400）、`ExperimentList:393`（错误串截断，不可逆）。合法 4 处：`ExportCenter:48` slug、`DagView:131` 节点标签、`ExperimentList:412` 时间、`571/632` top-N（须标注「前 N / 共 M」） |
| 14 | 载荷列被降级成说明文字 | `grep -rn 'td class="note"' views/*.vue` | **7 处**（实测，不是 1 处）：`ExperimentDetail:1104`（原因）、`ExportCenter:197/248/276`（issue.message / 不可导出原因 / fidelity_note）、`StatusPage:280`（rung.description）、`CandidateExplorer:272`（动作含义）→ 全部回到 `td` 默认 `13px / --text-1` + 换行；`CandidateExplorer:197`（组件链）不属载荷，是**标识符链**→ 走 `.mono` + 尾省略 + `title` |
| 15 | 语义色只染文字（不配形状/底色） | `grep -rn 'style="color' views/*.vue components/*.vue` | **18 处**；其中 **4 处是语义违规**（`ExportCenter:276` 用 `--warn` 染色、`:197/:248`、`StatusPage:280` 用 `--text-dim` 覆盖 `.note`）。合法用途仅限"随数据变色的数值"（如正负差值），语义必须配 `.badge` 形状 + 底 + 边 |

**按页统计 inline 染色密度**（同一把尺子量"哪一页从没定过规范"，比看总数更能定位该重写的页面）：

| 页面 | `style="color"` 处数 | 判断 |
|---|---|---|
| `ExperimentDetail` | **0** | 有图表配色，作者被迫先想"这个颜色代表什么"——**规范可执行性已被证明** |
| `CandidateExplorer` / `ExperimentList` | 3 / 3 | 零散补色 |
| `ExportCenter` | 4 | 语义漂移（`--warn` 染字） |
| `StatusPage` | **8** | 全是"可达/缺失/已配置"判定，本该一组 `.badge` 就够，但没有 → 每处自己染 |

> **验收口径**：改造后 `ExperimentDetail` 应保持 0；`StatusPage` 应从 8 降到 ≤1（只剩"随数据变色的数值"）；任一新页面 >3 处即视为该页未接入 `.badge` / `.tag`。
>
> **根因（上游规则，详见 design-system.md §E.26）**：`color: var(--warn)` 出现的原因是**没有带形状的语义组件可用**——缺组件的地方，人一定用属性凑。所以 `--accent` 等语义色出现在文字上时，先问"是不是缺了个组件"，而不是先加规则。

### G2. grep 测不出的两项（人工核对，最易"只做一半"）

- **数字列**：`tabular-nums` 与 `text-align:right` 必须**同时**命中同一个 `.num`（design-system.md C4）。只加 `tabular-nums` 不加右对齐＝列不对齐；只右对齐不加 `tabular-nums`＝小数位不对齐。抽查 `逐档明细`、`逐轮明细`、`四臂对比`、`能力表` 四张表各 1 列。
- **徽章灰度可辨**：对 `pass / fail / blocked / running / undetermined / ref` 六种徽章截图 → 去色 → 仍能靠**形状**区分（圆/方块/三角/空心圆/横条/紫圆）。任何两个只剩深浅差异即为不通过。

### G3. 四个已知风险点（改这些地方时按此判断，不要"改完看起来对"就过）

1. **`containLabel: true` 会改变绘图区宽度**：现有 `left:168 / 320` 是给**Y 轴类目名**让位的，而 `right: 56` 是给**条形末端数值标签**让位的——**两者在不同轴上，不能互相替代**（这是我上一版写错的地方）。
   收敛到全局 `{left:8,right:16,containLabel:true}` 后，左边长类目名的正确解法是**像素级截断**，不是回退大 `left`，也**不要写 formatter 数字符**（字符数换算对中英混排必然出错，而且多余的东西才会算错）：
   ```ts
   axisLabel: { width: 132, overflow: 'truncate', ellipsis: '…' }
   ```
   `width` 是唯一需要按图调的参数，值 = 最长类目名的实测宽度（DevTools 量一次）。基准三档：**组件信用图**（ASCII `envelope_spectrum_analysis`）→ `124`；**四臂条形图**（中文 `无转移（去结构消融）`，12 全角）→ `132` 不截断；**档位/臂对照**（混排 `F4 · fft_envelope`）→ `110`。全名进 `tooltip`。
   需要换行而非截断时用 `overflow: 'break' | 'breakAll'`，但必须同步加大 `grid.top` 与容器高度，且**不要与单行标签的图并排**（高度对不齐）。回退大 `left` 会让同页短类目图的绘图区起点不同，等于把刚修好的参差换个形式复现。
2. **热力图第 4 档已从 `#d4562f` 换成 `#c24a22`（已裁决，第 2 版）**：原值白字 4.06:1、`--text-1` 4.35:1，两个方向都不达 4.5，等于这一档放不了任何颜色的字；新值白字 4.89:1，留 8% 余量不贴线。**废弃替换，不是微调**，`#d4562f` 不得再出现。`visualMap` 的 5 段 `pieces` 直接抄 design-system.md §D3，不要自己推值域边界。
3. **热力图第 1→2 档亮度差仅 1.13:1**（`#eff2f5` L=0.884 → `#fbdfd0` L=0.778）：**第 1 档维持 `#eff2f5` 不动**。要拉开只能让第 1 档更浅，但纯白 `#ffffff` 会和单元格间隙的 `2px #ffffff` 融成一片、丢掉网格边界——用更大的问题换更小的问题不值得。因此把它转成硬规则：**单元格数值标注是强制项，禁止用纯色块表达热力图；热力图外层必须有 `1px --border-strong` 外框 + 轴标签**，浅色格的边界靠文字定位与外框，不靠底色。
4. **`ExperimentDetail.vue` 的图表 option 大量内联 style 十六进制**（41 处）：**逐条替换，不整段重写**——这些 option 与 `setOption(option, true)`（notMerge）及 `series` 数组顺序耦合，整段重写会出现"切档位后旧系列残留 / 轴重复"。

### G4. 已裁决记录（终值，供后来人复核）

> **第 4 档由 `#d4562f` 调为 `#c24a22`，因前者配白字仅 4.06:1；调后仍满足明度单调。**

| 项 | 终值 |
|---|---|
| 5 档明度单调性 | **通过**：相对亮度 0.884 → 0.778 → 0.466 → 0.165 → 0.071，严格递减（新第 4 档 `#c24a22` 的 L=0.165），"越深＝越坏"的读法不受影响 |
| 第 4 档 | `#d4562f` → **`#c24a22`**：旧值白字 4.06:1、`--text-1` 4.35:1（两个方向都不达 AA，等于这一档放不了任何颜色的字）；新值白字 **4.89:1**，留 8% 余量不贴线 |
| 第 1 档 | **维持 `#eff2f5`**（我原建议的 `#e7ebf0` 方向搞反了：更暗会靠近第 2 档，1.13 → 1.06，反而更难分） |
| 第 1↔2 档弱差异的补偿 | 数值标注强制 + `1px --border-strong` 外框，不靠底色 |
| 色相冲突备选 | `#c24a22`（16°）与 `--series-4 #c26a2e`（27°）色相接近；目前热力图独立成卡可接受，**若将来与四臂条形图并排**，第 4 档改 `#b8431d`（白字 5.4:1，单调性保持） |

---

## H. 否决与改名记录（防止后来人重新发明）

**保留否决理由，不只删干净**——否则同一个东西会被改名后再提一次，理由还要再吵一遍。完整旧→新映射见 design-system.md §F.1/§F.2，此表只记"被否掉的方案"与前端会直接撞上的改名。

> **抄理由前先分清"事实"与"论证"**：事实（11 列 / 9 列 / 74 行 / 6×6）**必须实测**；论证（为什么 1320 会溢出）**必须能复算**。
> 本表曾把一条"听起来像论证、实际是未验证断言"的说法（"N 档 × 4 臂矩阵会横向滚动"）当成理由留档，传了整整一轮；同类错误还包括"18 字符 ≈ 132 ÷ 11 的换算"——**凡是带数字的说法，落进文档前先算一遍**。
>
> **判断一个类是否还有语义，看它被 inline style 覆盖的比例**：>30% 就说明它已退化为"不确定该用什么时的默认值"。
> 实测 `.note`：全仓 43 处使用，其中 7 处落在 `<td>` 上，**5 处自带 inline style（71%）、4 处在用 `style="color"` 改回颜色**——它早就不是"说明文字"这个语义，而是"某某东西的默认样式"。同一把尺子可量 `.badge` / `.mono`：覆盖率高的类要么补语义变体（`.badge.pass` 等），要么废掉。

| 旧物 | 现状 | 否决理由 |
|---|---|---|
| `.choice-chip` | 废除，拆为 `.segmented`（互斥单选）/ `.toggle-tile`（可叠加多选） | 左侧 3px 竖条在 30px pill 里会切掉圆角，且与"侧栏当前页"的竖条语义打架 |
| `.rung-fixed`（`ExperimentList` scoped） | 已由 `.toggle-tile.locked` 取代 | 原先是靠覆盖 `button:disabled{opacity:.45}` 换来的可读性，是补丁不是方案 |
| 三组导航（研究/交付/环境） | 收为两组：`研究`（实验台·候选空间·回插导出）/ `数据`（数据与就绪） | 前三者是同一条工作流的高频往返，拆成三组只是把"分组"当装饰 |
| `--space-N`（我最初的编号） | 否决，用 `--sp-N`，`N = px ÷ 4` | `space-5 = 24` 破坏了索引规律，之后一插值就要全表重排 |
| `--content-max: 1320px` | 否决，用 `--page-max: 1680px`，且所有路由同宽 | **可用宽度算一遍就清楚**：1320 视口减去侧栏 208 与主区左右 padding 64 = **1048px**，而双列图表需要 `2 × --chart-min-col 520 + gap 16 = 1056px` —— 差 8px，双列在 1320 上会直接折成单列，这是可见的功能损失。1680 让 1440 屏可用 1168px、稳定双列。另加"全路由同宽"：表单页单独收窄会让切路由时外壳横向"呼吸"。<br>**留档**：早前"N 档 × 4 臂保真矩阵横向滚动"的论证是错的（该表不存在，矩阵是 6×6，1320 下也不滚），已由 team-lead 指出并改为上面的算术；错误结论被当成理由留档比没留档更坏。 |
| `--text-faint #8c959f` | 删除，用处并入 `--text-3 #68727d` | 白底 3.0:1，不达 AA；而"按字号定对比度"（≤12px 一律 7:1）会抹掉 caption 与正文的层级 |
| `#d4562f`（热力图第 4 档） | 废弃 → `#c24a22` | 白字 4.06:1、深字 4.35:1，两个方向都不达 AA |
| `#e7ebf0`（热力图第 1 档，我提过） | 否决，维持 `#eff2f5` | 压暗是向第 2 档靠近（1.13 → 1.06），方向反了；纯白又会与 `2px #ffffff` 单元格缝隙融成一片 |
| `.error-box` | 别名 → `.alert--danger` | 单个红框无法区分网络断开 / 4xx 拒绝 / 5xx / 局部失败，而四者该给的动作完全不同 |
| `.table-more`（"显示前 60/40 行 + 展开"，我提过） | 作废，改为 `max-height:560px` + 滚动 + 行数常驻 | **折叠 = 数据不在视野里**，读者必须点击才知道有没有失败任务；74 行砍到 40 是砍掉 46%，为省 1.5 屏引入一个"展开/收起"状态，多一个怀疑、多一个 bug 面。`max-height` 是"换视口"，不是隐藏 |
| `.snippet`（`ExportCenter` scoped） | 提升为全局 `.code-block` | 同一形态在三个页面各写了一遍 |

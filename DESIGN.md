# DESIGN.md — AI Intelligence Workspace 设计系统

> 任何 UI 任务开始前必须先阅读本文档。设计参考 Linear 一类高密度专业工具的布局逻辑、层级、间距和状态反馈，不复制其 Logo、品牌或专属视觉资产。

## 1. 产品与主任务

- 产品类型：单用户 AI Intelligence Workspace，不是营销官网。
- 第一视口要帮用户回答：今天找到什么、哪些值得看、系统正在做什么、成本是否安全。
- 主交互是浏览、比较、判断和批准；不放大型 Hero、营销文案或装饰图在工作台之前。

## 2. 最高优先级原则：Complex system, simple surface

**功能复杂度留在系统内部，界面复杂度不暴露给用户。**

系统可以同时具备发现、研究、测试、证据、内容和 Persona 学习等能力，但每一个界面必须保持简洁、有主次、能立即判断下一步。

### 硬性规则

1. 每个页面必须有一个明确的视觉焦点。
2. 每个区域最多突出 1 个 Primary Action。
3. 次要操作收入更多菜单、Context Menu、Dropdown、Drawer、二级页面或 Hover Action，不平铺成按钮墙。
4. 低频信息默认折叠，详细内容优先进右侧 Drawer 或详情页。
5. 主列表只展示当前做判断真正需要的信息。
6. 文案能短则短；不让大段说明文字长期占据主界面。
7. 状态优先视觉化，但仍保留简短文字/图标以保证可访问性，不依赖长文解释。
8. 统一使用 Progressive Disclosure：**先给结论，再按需展开细节**。
9. 不为了展示“功能完整”而让所有功能一直可见。
10. 禁止一个页面同时摆十几个按钮、所有功能平铺同一层、每个操作都做独立按钮、卡片同时塞满标签/状态/操作/解释。

### 关键页面的首层信息

- **Dashboard** 只优先回答：今天最值得我看什么？有没有需要我处理的事？有没有测试完成？有没有内容等我审核？它不是数据库全量报表，也不是传统 SaaS 数据大屏。
- **Project 列表** 首层只突出：项目名、一句话是什么、相关度/趋势、测试状态、最重要的一个行动。
- 十几个指标、完整研究报告、测试日志、所有标签和来源都在用户点击项目后，通过 Drawer 或 Detail Page 展示。

## 3. 信息架构

| 主导航 | 主要内容 | V0.1 关键状态 |
| --- | --- | --- |
| Dashboard | 今日发现、Top 项目、测试中、待处理、待发布、成本 | 发现数、Top 5、Running Jobs、Budget |
| Projects | 全部、收藏、测试过、采用、忽略 | NEW/WATCHING/SAVED/TESTED/ADOPTED/IGNORED |
| Test Lab | Queue、Running、Completed、Failed、Reports、Evidence | L1/L2/L3、Approval、Confidence A–D |
| Content | Candidates、Drafts、Ready、Published | X/小红书、Quality Gate、Review Inbox |
| Persona | Persona、Voice、Examples、Learning Events、Suggestions | Pending/Accepted/Rejected |
| Settings | Providers、Budgets、Discovery、Telegram、Image、Testing | Connected/Missing/Paused/Budget blocked |

左侧导航在桌面端固定展示，在小屏折叠为 Drawer。详细内容优先在右侧 Drawer 打开，保留当前列表上下文；复杂深度任务再进独立页。

## 4. 视觉方向

- 默认深色，背景是带轻微蓝色倾向的炭黑，不是纯黑。
- 强调色为克制的 cyan/teal，只用于主操作、活动项和健康运行信号。
- 成功/警告/失败/待批准分别使用绿/琥珀/红/紫，必须同时有文字或图标，不能只靠颜色。
- 边框比阴影更重要；表面只有 2–3 层，禁止 Card 套 Card、大量玻璃拟态和无意义渐变。
- 圆角保持 6–10px，不使用过度柔软的大圆角。

### 颜色 Token（目标值）

| Token | 用途 |
| --- | --- |
| `--background` | 工作台底色，约 `#080c12` |
| `--card` | 主表面，约 `#0e141d` |
| `--muted` | Hover/次表面，约 `#151d28` |
| `--border` | 约 10% 白色透明边框 |
| `--foreground` | 主文字，约 `#edf4f7` |
| `--muted-foreground` | 次文字，约 `#84929f` |
| `--primary` | cyan/teal，约 `#43d7c3` |

## 5. 字体与排版

- UI 字体：Geist + 系统中文无衬线字体回退。数据、ID、成本、时间用 Geist Mono。
- 页面标题 20–24px/600；区块标题 13–15px/600；正文 13–14px；辅助信息 11–12px。
- 数据使用 `tabular-nums`；标签和状态不使用全大写长文字。
- 中文界面避免多个不必要英文名词，但对 Job、Provider、L1/L2/L3 等有稳定技术含义的词保留。

## 6. 间距与密度

- 基础间距 4px；常用 8/12/16/20/24px。
- 桌面左导航 220–240px；顶工具栏 52–56px；内容边距 20–28px。
- 表格行高 42–48px；摘要数据块高度约 86–96px。
- 同一视口可以展示多个状态，但每个区块必须有单一层级和可扫描的对齐线。

## 7. 组件规则

### Navigation

- 活动项使用弱强调背景 + 高对比文字 + 2px 指示条。
- 图标来自 Lucide，线宽和尺寸统一；不用 emoji 充当功能图标。

### Table / List

- 项目列表默认用表格或紧凑列表，不把每一条做成大卡片。
- 标题、来源、分数、状态、时间和主操作对齐；次要信息在第二行或 Drawer。
- 整行可聚焦，键盘用户能打开详情。

### Card

- 只用于独立的摘要组（预算、Job 流、Top 项目）。
- 一张 Card 一个主结论；禁止内层继续包多层 Card。

### Drawer

- 用于项目、Job、测试报告、Evidence 的快速详情。
- 顶部固定标题/状态，底部固定主操作，中间内容可滚动。

### Button

- 每个区域只有一个高强调主操作。
- 高风险操作使用明确文案和二次确认，不用含糊的“继续”。
- 按钮必须有 hover/focus/disabled/loading 状态。

### Status

- Job：Queued 灰、Running 青 + 动态点、Waiting approval 紫、Succeeded 绿、Failed 红、Cancelled 灰。
- Test：L1/L2/L3 与 A/B/C/D 分开展示，防止把测试级别和证据可信度混淆。
- 任何状态都应有文字，不仅靠颜色。

## 8. Loading / Error / Empty / Progress

- **Loading**：保留布局的 Skeleton；超过 2 秒显示正在处理的 Job 名称。
- **Error**：说明哪一步失败、是否产生成本、证据是否保存，并给出有限重试或查看日志。
- **Empty**：区分“尚未运行”、“过滤后无结果”和“配置不完整”，给出对应下一步。
- **Job Progress**：同时展示阶段、已用时、当前状态、已用成本；不伪造精确百分比。
- **Success**：优先就地反馈与更新状态，不用大型弹窗打断工作流。

## 9. 响应式和可访问性

- 桌面端：保留高密度表格和并列概览。
- 平板：折叠次要列，右 Drawer 改为宽 Sheet。
- 手机：主导航变 Drawer，表格变为紧凑行列表，主操作保持至少 44px 触摸高度。
- 文字对比、键盘焦点、ARIA label、语义化标签不能在追求密度时丢失。
- `prefers-reduced-motion` 下关闭非必要动效。

## 10. Phase 设计节奏

- Phase 0：本文档、信息架构、Token、基础页面 Shell。
- Phase 1：核心功能始终按本设计系统实现，不等业务做完再统一。
- Phase 2：真实使用 3–7 天，记录不懂、点击过多、反馈弱、信息过密。
- Phase 3：UX 重构和视觉精修。
- Phase 4：品牌、微交互和高级动效。

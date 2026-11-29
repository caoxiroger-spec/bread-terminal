# 假设调整建议与 Forward P/E 实现规格

本文综合 2026-10-26 三套已完成设计（宏观优先、指引优先、集成优先），补上当时未合成的实现规格，并纳入 Forward P/E 追踪。基线为本地 main（已含 PR #1–#6）。实现直接在本机进行。

## 1. 目标

在工作台中，根据关键宏观事件和管理层官方指引，给出可复核的估值假设调整建议；并根据管理层预计建立 Forward P/E 追踪。建议必须由用户确认后才进入模型。

## 2. 不可违反的原则

- 生产者和扫描流程不得调用 workspace.save_document，不得自动改写任何情景或工作簿单元格。
- 「应用」只改前端草稿中的 cases。真正落盘仍走现有「保存修订」：PUT /api/workbooks/{ticker}。
- 建议状态变为 pplied，当且仅当已保存的修订里出现带该 suggestion_id 的编辑。丢弃草稿则建议保持开放。
- 每条建议必须带出处：证据、规则编号与公式、调整前/后值、对照的模型修订号。
- 目标单元格按假设表 A 列标签定位，不写死地址；必须恰好一个匹配、无公式、且 
aw 为数字。公式单元格即使 editable=true 也不得作为写入目标（例如 WACC）。
- 缺输入时不编造数字，记为缺口（「数据不可用：…」）。
- 第一期以确定性规则为主。大模型只做可选的指引抽取或 FOMC 摘要，且必须通过 schema / 原文引用校验；未配置 Key 时干净禁用，不得阻塞规则路径。

## 3. 总体结构

采用集成方案的共享框架，两个生产者并行：

| 生产者 | 职责 | 扫描间隔 |
|---|---|---|
| macro.ust10y | 美联储决议、10 年期国债收益率 → 无风险利率 / 税前债务成本 | 1 小时 |
| guidance.official | 官方财报/新闻稿中的管理层指引 → 增长、毛利率、税率等 | 6 小时 |

模块划分：

- ackend/app/services/macro_rates.py：FRED、财政部收益率、FOMC RSS/声明（均无需 Key）
- ackend/app/services/guidance_extract.py：从官方文本抽取结构化指引事实
- ackend/app/services/assumption_suggestions.py：定位单元格、换算、生命周期、持久化
- ackend/app/services/forward_pe.py：按优先级计算 Forward P/E
- 路由挂在现有 ackend/app/api/workbooks.py（使用已有 call() 错误映射）
- 后台挂在 workbook_monitor._research_loop 的独立 	ry 中，由开关控制

## 4. 单元格定位（按标签）

在「估值假设」角色表的 B 列中扫描，标签用 A 列正则，必须唯一命中：

| key | A 列标签 | 角色 |
|---|---|---|
| 
f | ^无风险利率 | 可建议写入 |
| kd | ^税前债务成本 | 可建议写入 |
| debt_weight | ^债务权重 | 只读门槛 |
| growth_fy1 | ^FY\+1\s*收入增长率 | 可建议写入 |
| gross_margin | ^毛利率 | 可建议写入 |
| 	ax_rate | ^有效税率 | 可建议写入 |
| wacc | ^WACC | 仅展示（公式，不写入） |

利润表同样按标签：财年 为表头行，营业收入 为收入行。基准年取最后一个非公式数字列，FY+1 取第一个公式列。金额单位取模型目录中的 unit_scale。

## 5. 宏观生产者

数据源（已于 2026-10-26 验证可直连、无需 Key）：

- FRED 10 年期美债收益率（DGS10）、联邦基金目标上下限（DFEDTARU / DFEDTARL）
- 美联储货币政策新闻稿 RSS 及声明正文
- 美国财政部收益率曲线作为备用
- 人民币模型的中国国债收益率：优先用已有东财接口；不可用则记缺口，不使用需要 POST 的中债接口

事件与规则：

- 解析 FOMC 声明时，锚定 “The Committee decided to …”，忽略委员异议句。
- 10Y 相对模型无风险利率的差距达到或超过阈值（默认 10bp，结果四舍五入到 1bp）才建议调整 
f；若债务权重大于 0，可对 kd 做同方向、受上限约束的建议，并与 
f 编成一组。
- |after - before| < 0.0005 的情景不产出目标。
- 人民币或其他无法取得对应国债曲线的模型，产出缺口而不是套用美债。

## 6. 指引生产者

只使用官方来源：SEC 8-K / Ex.99.1 等新闻稿、公司官方 IR 新闻。第一期不解析电话会逐字稿或 IR 网站杂页。management_briefing 保持展示用途，可复用抽取器改善条目，但不作为假设写入依据。

事实形状：metric, period（next_quarter / fiscal_year）, period_label, fiscal_year, quarter, low, mid, high, currency, basis, excerpt（≤300 字）, extractor。

换算（确定性，常量写在模块内）：

1. **FY+1 收入增长** guidance.revenue_runrate.v1：已公布季度用 SEC companyfacts，已指引季度用指引中值，未覆盖季度按最近指引季度持平外推；FY+1 收入 / 基准年收入 - 1。须在建议中写明覆盖情况（已报 / 已指引 / 外推）。
2. **毛利率** guidance.gross_margin.v1：有全年或可年化的毛利率指引时，建议将模型毛利率调入指引区间（已在区间内则不建议）。
3. **有效税率** guidance.tax_rate.v1：仅当存在与 FY+1 匹配的全年税率指引；超出区间则夹到区间边界。
4. 费用、资本开支等仅在官方文本有明确数字且能对上模型标签时产出；否则记缺口。

样本与边界（来自 12 家公司调研，2026-10-26）：

- 有可用量化指引：NVDA、MRVL、MU、ARM、GLW、TSM、MSFT（微软数字在电话会，第一期新闻稿路径可能为空，记缺口，不编造）。
- 新闻稿无可用财务数字：GOOG、TSLA、PDD、BRK.B；苹果新闻稿无 Outlook，区间只在电话会口头给出，第一期同样记缺口。
- 抽取规则与单元测试必须覆盖这些原文片段，避免再出现「NVDA 毛利率 ±50bp 被丢掉」这类漏检。

可选大模型抽取：仅在用户显式 
efresh {ai: true}，且规则未抽出某项指标时运行。输出必须能在原文中找到引用，数字必须出现在引用中，多余字段拒绝。未配置时返回 i.available = false，不发起请求。

## 7. 建议生命周期

状态：
ew → pplied / dismissed / superseded / expired。

- 同一 (producer, cell) 的更新事件：旧建议 superseded，新建议带 superseded_by。
- 用户关闭：dismissed，可选说明 ≤500 字；仅 dismissed 可 
estore 回 
ew。
- 过期或再次扫描不再产生任何情景目标：expired。
- 已保存修订包含该 suggestion_id：pplied（终态，即使此前已过期也以已应用为准）。
- 幂等：同一事件指纹重复扫描只原地更新，不新增大意重复卡片。
- 目标单元格出现在 document.source_conflicts 时，将该建议标为过期（「原工作簿已变更」）。

## 8. API

`
GET  /api/workbooks/{ticker}/suggestions
POST /api/workbooks/{ticker}/suggestions/refresh     {ai: false, force: true}
POST /api/workbooks/{ticker}/suggestions/{id}/dismiss  {note: "}
POST /api/workbooks/{ticker}/suggestions/{id}/restore

GET  /api/workbooks/macro/rates?currency=USD&refresh=false
GET  /api/workbooks/macro/events

GET  /api/workbooks/{ticker}/forward-pe
`

没有单独的「应用」或「预览」接口。预览复用现有 POST /api/workbooks/{ticker}/calculate。前端点「采纳」后写入草稿，用户再点「保存修订」。刷新时若已有扫描在进行，返回 409。

另提供宏观利率/事件接口，供工作台页头展示最新 10Y、联邦基金目标区间和最近 FOMC，数据不可用时给明确原因。

## 9. Forward P/E

每一档都标注来源与口径，按以下优先级取 EPS，再以有效现价计算 P/E：

1. 管理层 EPS 指引：全年指引直接用；单季指引按年化运行率，并标明年化方法。
2. 由管理层指引倒推：用收入、毛利率、费用、税率和稀释股本计算（如 NVDA 只给收入/利润率/费用/税率、不给 EPS 时）。
3. 市场一致预期：下一财年 EPS。
4. 模型口径：工作簿 Base 情景 FY+1「基本 EPS」（按 A 列标签查找，不写死行号）。

以下情况不输出数值，显示「不适用」或「数据不可用」，并给出原因：

- EPS 为负或为零
- 指引已经过期
- 币种或 ADS 口径不一致（例如人民币 EPS 对美元 ADS 股价）

现价必须是可信行情（沿用已合入的行情新鲜度与信任规则）；演示或不Fresh 的价格不得驱动 P/E。

## 10. 前端

工作台增加「待评估建议」：按生产者分组，展示调整前/后、公式、出处链接；操作是「采纳到草稿」和「忽略」。没有目标的情景显示「不建议调整」。
ull 显示「数据不可用」。GET 每 60 秒轮询。非法载荷不得让页面崩溃。

采纳后：假设表显示新值，理由框填入引用；保存修订的 PUT 正文须带 suggestion_id；再次 GET 后该建议变为已应用；导出原模型时把理由写入 C 列（若导出路径已支持批注/说明列）。

公司页或工作台增加 Forward P/E 区块：当前采用的档位、备选档位、来源和不可用原因。

## 11. 同期缺陷修复（不阻塞主功能，但应一并做）

- 大模型未配置时，POST /api/ai/research 应立即返回，不得先花费数十秒采集上下文。
- X 讨论摘要若模型用 \\\json 围栏包裹，应剥离后解析，不得误报「LLM 未配置」。
- 港股、A 股行情不得一律加 us 前缀；无报价时间或价格为空时不得伪装成可用数据。
- 新闻关键词改为词边界/词表匹配，避免 eps 误伤 keeps、steps、DeepSeek 等。

认证、独立敏感性路由、X 中文热度、模型目录清理等其余审计缺口不在本规格范围内。

## 12. 持久化

在工作区引擎上新增表（由 workbook_workspace._tables() 创建，测试可替换 engine，禁止在模块导入时钉死 engine）：

- ssumption_suggestions
- ssumption_suggestion_runs

## 13. 测试

不访问外网。固件使用已收集的官方原文片段和裁剪后的 FRED/FOMC 载荷。

必测：单元格定位（唯一/零/多命中、公式格）；生产者不调用 save_document；宏观阈值与 FOMC 解析（含异议句）；NVDA 收入运行率与毛利率漏检回归；苹果/谷歌等无数字指引时只出缺口；关闭、恢复、应用（保存带 suggestion_id 的修订后 GET 为 applied）；刷新冲突 409；Forward P/E 四档优先级与负 EPS/口径不一致；LLM 假提供者的引用校验失败。

前端：mock 提供 /suggestions 后，点击采纳应写入 Base 对应单元格和理由，PUT 含 suggestion_id。

## 14. 实现顺序

1. 本规格
2. macro_rates.py + guidance_extract.py
3. ssumption_suggestions.py + 工作簿 API + 监控钩子 + 后端测试
4. orward_pe.py + API + 测试
5. 工作台与 Forward P/E 界面
6. 第 11 节缺陷修复

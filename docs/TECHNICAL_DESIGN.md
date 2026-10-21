# DCF Investment Research Terminal — Technical Design

**版本**: v1.0
**日期**: 2026-08-20
**定位**: 专业投研终端的轻量级估值工作台
**核心原则**: 数据诚实性、数据来源可追溯、AI 建议永不自动修改核心估值假设。

---

## 0. 设计哲学 (Non-Negotiable Principles)

1. **数据诚实 (Data Integrity)**: 任何数据必须区分六大类 —— 原始数据 / 用户假设 / 市场共识 / AI推断 / 新闻X讨论 / DCF计算结果。AI 生成的数据**永不伪装**成真实财务数据。
2. **来源可追溯 (Provenance)**: 所有外部数据必须记录 `数据来源 / 抓取时间 / 数据期间 / 币种 / 单位 / 数据类型 / 是否实际值 / 是否预测值`。
3. **数据不可用即显示不可用**: 数据无法获得时必须显示「数据不可用」,绝不编造。
4. **AI 建议需人工确认**: AI 对 DCF 假设的修改建议必须以 `AI Suggested Assumption Change` 呈现,用户点击 **Apply** 后才会生效。
5. **Provider 可替换**: 数据源、LLM 均通过接口抽象,核心业务代码不感知具体实现。
6. **密钥安全**: API Key 只存于 `.env`,前端永不暴露。

---

## 1. System Architecture (系统架构)

```
┌────────────────────────────────────────────────────────────────────┐
│                         Frontend (Next.js 14)                      │
│   React 18 · TypeScript · Tailwind CSS · shadcn/ui · Recharts      │
│   pages: / /company/{t}/ /company/{t}/dcf /x /ai /sensitivity       │
│           /settings /watchlist                                      │
└───────────────▲───────────────────────────┬────────────────────────┘
                │ REST/JSON over HTTPS      │
┌───────────────┴───────────────────────────▼────────────────────────┐
│                       Backend (Python FastAPI)                     │
│  api layer → services layer → providers / dcf / ai / x / excel      │
│  Auth · Rate limit · Caching middleware                            │
└───────▲──────────────┬───────────────┬───────────────┬─────────────┘
        │              │               │               │
┌───────┴───┐   ┌──────┴──────┐  ┌────┴─────┐   ┌─────┴─────┐
│ PostgreSQL│   │   Redis     │  │ Celery   │   │  File /   │
│  (主数据)  │   │  (缓存/队列) │  │ (后台任务) │   │  S3(Excel)│
└───────────┘   └─────────────┘  └──────────┘   └───────────┘
        │               │               │
        │               │               └─ 调度: 30s价格 / 1min X / 1h AI / 1d 财务+DCF
        │               │
        └─── 外部数据源(通过 Provider 接口) ───┐
        Yahoo · AlphaVantage · Polygon · FMP · SEC · X(官方API)
        └─── LLM(通过统一 Provider 接口) ─────┘
        OpenAI · Claude · Gemini · Qwen · DeepSeek
```

### 1.1 分层设计
- **API 层**: FastAPI 路由,负责请求/响应校验、鉴权、错误统一封装。
- **Service 层**: 业务编排,组合多个 Provider / Engine。
- **Provider 层**: 数据源适配器,实现统一接口。
- **Engine 层**: DCF、WACC、Sensitivity、Reverse DCF 等纯计算逻辑(无副作用,可单测)。
- **Task 层**: Celery 后台任务。
- **Database 层**: SQLAlchemy ORM + Alembic 迁移。

---

## 2. Data Flow (数据流)

### 2.1 公司数据加载流程
```
用户输入 ticker
  → /api/company/{ticker}            (Service: company_service.load())
      ├─ CompanyProfileProvider  → 基本信息 (缓存7天)
      ├─ StockPriceProvider     → 实时价格 (缓存30s)
      ├─ FinancialProvider      → 5-10年财报 (缓存24h)
      ├─ EstimateProvider       → 分析师预期 (缓存24h)
      └─ XProvider              → X讨论 (缓存30s)
  → 统一写入 data_sources 记录来源与时间戳
  → 前端 Dashboard 渲染
```

### 2.2 DCF 计算流程 (后端独立计算)
```
user assumptions (前端提交, 标注 override)
  → POST /api/dcf/calculate
  → dcf_engine.compute_fcff() / compute_wacc() / discount() / terminal_value()
  → 返回 { EV, Equity, Intrinsic/share, bridge[], scenarios, sensitivity }
  → 前端图表渲染
```
> DCF 计算**永不**在前端执行,前端只负责展示与提交假设。

### 2.3 信息到估值的 Pipeline (Information-to-Valuation)
```
X / News → EventDetection → TopicClassification → CredibilityScore
  → FundamentalImpact → DCFAssumption 建议 → (用户 Apply) → DCFImpact → IntrinsicValueChange
```
每一步都可视化呈现「为什么 DCF 从 $180 变成 $193」。

---

## 3. Database Schema (数据库 ER 设计)

> 约定:所有表含 `id`(PK)、`created_at`、`updated_at`;所有金额字段用 `Numeric(18,2)`;所有币种/单位显式记录。

### 3.1 companies
| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID PK | |
| ticker | VARCHAR(20) | 标准化,如 NVDA / 0700.HK / 600519.SH |
| name | VARCHAR(255) | 公司名 |
| exchange | VARCHAR(50) | NASDAQ / HKEX / SSE |
| currency | CHAR(3) | 币种 |
| sector | VARCHAR(100) | 行业 |
| industry | VARCHAR(100) | |
| country | VARCHAR(100) | |
| description | TEXT | |
| website | VARCHAR(255) | |
| last_updated | TIMESTAMP | |

### 3.2 financials
| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID PK | |
| company_id | FK→companies | |
| period | VARCHAR(20) | FY2025 / 2025Q1 |
| fiscal_year | INTEGER | |
| statement_type | ENUM(income,balance,cashflow) | |
| currency | CHAR(3) | |
| unit | ENUM(millions,billions) | |
| is_actual | BOOLEAN | 实际 vs 预测 |
| data | JSONB | 指标字典(见 §6.1) |
| source_id | FK→data_sources | 来源追溯 |

### 3.3 financial_estimates
分析师预期: `company_id, period, metric, consensus, high, low, n_analysts, source_id, as_of_date`

### 3.4 market_data
| 字段 | 说明 |
|---|---|
| company_id FK | |
| price / market_cap / ev / pe / fcf_yield / ev_ebitda / ... | |
| currency / timestamp / source_id | |

### 3.5 dcf_models
`company_id, scenario(enum), name, version, created_by`

### 3.6 dcf_assumptions
`dcf_model_id, key, value, source(enum: auto/manual/user/ai), is_override, applied, applied_at`
> 每个假设记录 `source` 与 `is_override`,实现「数据诚实」。

### 3.7 dcf_scenarios
`dcf_model_id, scenario_type(bull/base/bear), params(jsonb), probability`

### 3.8 dcf_results
`dcf_model_id, scenario, fcff_series, ev, equity_value, intrinsic_per_share, upside, terminal_value, bridge(jsonb)`

### 3.9 sensitivity_analysis
`dcf_model_id, dim_x(enum: wacc/terminal_growth), x_range, y_range, grid(jsonb)`

### 3.10 x_authors
`handle, name, verified, follower_count, score_category, source_score`

### 3.11 x_posts
| 字段 | 说明 |
|---|---|
| company_id FK | |
| post_id (平台唯一) | |
| author_id FK | |
| text | |
| posted_at | |
| metrics (likes/retweets) | |
| url | |
| topic (enum §14) | |
| sentiment (pos/neu/neg) | |
| ai_summary | |
| dcf_impact (jsonb) | AI 建议的影响 |
| source_score | |

### 3.12 x_topics / x_events / x_insights
- `x_topics`: topic 名 + 计数 + 时间段汇总
- `x_events`: 检测到的重要事件(event_type, materiality: high/medium/low)
- `x_insights`: 周期摘要(1h/6h/24h/7d, 情绪占比, What Changed)

### 3.13 data_sources
`provider, source_type, url, retrieved_at, period, currency, unit, is_actual, is_estimate, raw_meta(jsonb)`

### 3.14 users / watchlists / alerts
- `users`: id, email, password_hash, settings(jsonb)
- `watchlists`: user_id, company_id, added_at
- `alerts`: user_id, type, company_id, condition(jsonb), triggered_at, is_active

---

## 4. DCF Engine Design (DCF 计算引擎)

### 4.1 纯 Python 计算模块 (无 IO,可单测)
```
dcf/
  engine.py        # compute_fcff, discount, terminal_value, enterprise_value, equity_value
  wacc.py          # CAPM Ke, WACC 加权
  scenarios.py     # bull/base/bear
  sensitivity.py   # 二维敏感表
  reverse.py       # Reverse DCF 反推隐含假设
  cross_check.py   # 多倍数交叉验证
```

### 4.2 核心公式 (标准 FCFF DCF)
```
NOPAT    = EBIT × (1 - TaxRate)
FCFF     = NOPAT + D&A - Capex - ΔNWC
DiscountFactor(t) = 1 / (1 + WACC)^t
PV(FCFF) = FCFF_t × DF_t
FCF_{n+1} = FCF_n × (1 + g)
TV       = FCF_{n+1} / (WACC - g)
EV       = Σ PV(FCFF) + PV(TV)
Equity   = EV + Cash + Investments - Debt - MinorityInterest
IntrinsicPerShare = Equity / DilutedShares
```

### 4.3 WACC
```
Ke = Rf + β × ERP
WACC = (E/(D+E)) × Ke + (D/(D+E)) × Kd × (1-T)
```
每个参数支持 **Auto / Manual**,WACC 支持 **Calculated / Manual Override**,所有 Override 必须标记。

### 4.4 三情景 (Bull/Base/Bear)
独立参数集独立计算,输出三个 intrinsic value。

### 4.5 校验与测试
内置 `test case`(见 §4.6),保证引擎输出与独立手算一致。提供 **Formula Check / Balance Check / DCF Check / Sensitivity Check**。

### 4.6 固定测试案例
```
Revenue=1000, Growth=10%, EBIT Margin=20%, Tax=20%,
D&A=50, Capex=70, ΔNWC=30, WACC=9%, g=3%, Debt=200, Cash=300, Shares=100
```
单元测试断言 FCFF / TV / EV / Equity / Intrinsic 与独立计算一致。

---

## 5. X Monitoring Architecture (X 监控架构)

### 5.1 合规约束
- 仅通过**官方 X API**(v2 search/recent + filtered stream)获取。
- 若未配置 → 显示 `X Provider Not Configured`,允许用户配置 `X_API_KEY / X_BEARER_TOKEN`。
- **禁止**绕过登录/验证码/破解 API 限制/违反 ToS 的爬虫。

### 5.2 Monitoring Engine
- 关键词自动生成: `$NVDA, NVDA, NVIDIA`, + 公司 CEO/CFO、主要分析师、竞争对手、供应链、关键产品、重大事件(可配置)。
- 后台任务每 60s 拉取,存 Redis(30s TTL)+ PostgreSQL。
- Pipeline: 抓取 → 去重 → 分类(17 类)→ 情绪分析 → 来源评分 → DCF 影响分析。

### 5.3 Source Score (来源可信度评分)
```
官方公司账号 100 · CEO/CFO 95 · 知名分析师 85 · 专业机构 85 ·
行业专家 75 · 普通用户 40 · 匿名账号 20
```
> 明确:这是**来源可信度**评分,不等同于事实真实性。

### 5.4 DCF Impact Analysis
AI 对每条信息输出:
```
Potential DCF Impact: { Revenue Growth: +3%~+5%, Probability: Medium,
                        Relevant Assumption: Revenue Growth 2027E, Confidence: 62% }
```
以 `AI Suggested Assumption Change` 呈现,**必须用户 Apply 才生效**。

---

## 6. AI Architecture (AI 架构)

### 6.1 统一 LLM Provider 接口
```
ai/
  base.py            # LLMProvider 抽象接口 (chat, embed)
  registry.py        # 按名称注册 provider
  providers/
    openai_provider.py / claude_provider.py / gemini_provider.py
    qwen_provider.py / deepseek_provider.py
```
切换模型仅改 `.env` 的 `LLM_PROVIDER` + `LLM_MODEL`,核心代码不动。

### 6.2 核心 AI 能力 (prompt 模板隔离)
```
ai/templates/
  x_classify.tpl      # 17类分类 + 情绪
  x_summary.tpl       # 周期摘要 + What Changed
  x_dcf_impact.tpl    # DCF影响分析
  event_detect.tpl    # 重要事件 + Materiality
  research_answer.tpl # AI投资研究(结合全部数据)
```
所有 AI 输出为**结构化 JSON**,有 schema 校验。**禁止编造数据**:prompt 中注入真实数据上下文;缺失字段输出 `Data unavailable.`。

---

## 7. Excel Architecture (Excel 导出架构)

### 7.1 技术选型
- `openpyxl`(保留公式、支持公式审计)。
- 后端异步生成(`Celery`),前端轮询 `/api/export/{file_id}` 下载。

### 7.2 Workbook 结构 (13 个 Sheet)
```
1 Cover · 2 Summary · 3 Assumptions · 4 Historical Financials
5 Forecast · 6 DCF · 7 WACC · 8 Sensitivity · 9 Bull/Base/Bear
10 Valuation · 11 Market Data · 12 X Insights · 13 Sources
```

### 7.3 公式优先 (可继续人工修改)
- 结果**尽量用 Excel 公式**而非硬编码数字:
  - `Revenue = prev × (1+Growth)`
  - `FCFF = NOPAT + D&A - Capex - ΔNWC`
  - `PV FCF = FCFF × DF`
  - `TV = FCF×(1+g)/(WACC-g)`
- 用户改 `Revenue Growth` → DCF 自动重算。

### 7.4 格式规范 (专业投行/PE 风格)
```
蓝色字体 = Hardcoded Input
黑色字体 = Formula
绿色字体 = External Link / External Data
灰色字体 = Historical Data
金额单位: USD millions / USD billions(可切换)
```
### 7.5 公式审计
导出后执行 `Formula Check(无 #REF!/#VALUE!/#DIV/0!/#NAME?)`、`Balance Check`、`DCF Check`、`Sensitivity Check`,写入审计报告。

---

## 8. API Specification (API 规范)

| Method | Path | 说明 |
|---|---|---|
| GET | `/api/company/{ticker}` | 公司信息+价格+快照 |
| GET | `/api/company/search?q=` | 搜索公司 |
| GET | `/api/company/{t}/financials` | 财报 |
| GET | `/api/company/{t}/market` | 市场数据 |
| GET | `/api/company/{t}/estimates` | 分析师预期 |
| GET | `/api/company/{t}/x` | X 帖子 |
| GET | `/api/company/{t}/x/summary` | X 摘要 |
| GET | `/api/company/{t}/x/events` | 重要事件 |
| GET | `/api/company/{t}/dcf` | 已有 DCF 模型 |
| POST | `/api/dcf/calculate` | 计算 DCF |
| POST | `/api/dcf/scenario` | 情景计算 |
| POST | `/api/dcf/reverse` | Reverse DCF |
| GET | `/api/dcf/sensitivity` | 敏感性 |
| POST | `/api/export/excel` | 导出 Excel(异步) |
| GET | `/api/export/{file_id}` | 下载/状态 |
| GET | `/api/watchlist` · POST `/api/watchlist` | 自选股 |
| GET/POST | `/api/alerts` | 告警 |
| POST | `/api/ai/research` | AI 投资研究 |
| GET/POST | `/api/settings/providers` | 数据源/LLM 配置 |

### 8.1 错误处理统一
```
{ "error": { "code": "PROVIDER_UNAVAILABLE", "message": "Market Data Provider unavailable",
             "retry_after": 60, "fallback": true } }
```
- Timeout / Rate Limit / AuthError / MissingData / InvalidSymbol / APIFailure 全部分类处理。
- 单数据源失败不拖垮系统,DCF 可用已有缓存数据。

---

## 9. Frontend Architecture (前端架构)

- **框架**: Next.js 14 (App Router) · React 18 · TypeScript
- **样式**: Tailwind CSS + shadcn/ui
- **图表**: Recharts(桥接图、敏感度热力图、情绪占比)
- **状态**: TanStack Query(服务端状态)+ Zustand(本地状态)
- **页面**:
  - `/` Dashboard(搜索、Watchlist、最近查看、市场热点、X Trending、DCF Opportunities)
  - `/company/{ticker}` 终端概览(价格/市值/EV、Bear/Base/Bull、Upside)
  - `/company/{ticker}/financials` 财报与历史/预测
  - `/company/{ticker}/dcf` DCF 假设编辑+桥接图
  - `/company/{ticker}/x` X 监控与摘要
  - `/company/{ticker}/ai` AI 投资研究
  - `/company/{ticker}/sensitivity` 敏感性 + Reverse DCF + Scenario Matrix
  - `/settings` Provider/API Key/颜色配置
  - `/watchlist` 自选股

### 9.1 关键交互
- 所有 AI 建议以 `AI Suggested Assumption Change` 卡片出现,**Apply** 才写入假设。
- 实时数据统一显示 `Last Updated` + `Data Age` + `Refresh` 按钮。
- Source 可点击查看来源详情。

---

## 10. Security Architecture (安全架构)

1. **密钥**: 全部在 `.env`(提供 `.env.example`),`.env` 加入 `.gitignore`。
2. **前端零密钥**: 后端代理所有外部请求,前端永不接触 API Key。
3. **JWT 认证**: 用户系统 + 每用户 watchlist/alerts。
4. **CORS**: 仅允许配置的前端域名。
5. **限流**: 对公开接口做 rate limit。
6. **LLM Prompt 隔离**: 系统提示与数据严格分离,结构化输出 schema 校验。
7. **Docker 容器隔离**: 各服务独立容器,最小权限。

---

## 11. Project Directory (项目目录结构)

```
DCF-Research-Terminal/
├── docker-compose.yml
├── .env.example
├── .env                      # (gitignored)
├── .gitignore
├── README.md
├── Makefile                  # 一键启动/测试
├── scripts/
│   ├── init_db.sql           # 数据库初始化
│   └── seed_demo.py          # 测试数据
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml / requirements.txt
│   ├── alembic/              # 数据库迁移
│   ├── tests/                # 单测/集成/DCF/Excel/API/Provider
│   └── app/
│       ├── main.py
│       ├── config.py         # 读取 .env
│       ├── api/              # 路由
│       ├── models/           # SQLAlchemy ORM
│       ├── schemas/          # Pydantic
│       ├── services/         # 业务编排
│       ├── providers/        # 数据源适配器
│       ├── dcf/              # DCF 引擎
│       ├── excel/            # Excel 生成 + 审计
│       ├── ai/               # LLM 统一接口 + providers + templates
│       ├── x/                # X 监控
│       ├── tasks/            # Celery
│       └── database/         # session, base
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── next.config.mjs
│   ├── tailwind.config.ts
│   └── src/
│       ├── app/              # 页面路由
│       ├── components/       # UI 组件
│       ├── hooks/            # 数据 hooks
│       ├── services/         # API 客户端
│       ├── types/            # TS 类型
│       └── utils/            # 格式化等
└── docs/
    └── TECHNICAL_DESIGN.md
```

---

## 12. Development Roadmap (开发路线图)

| 阶段 | 内容 | 验收标准 |
|---|---|---|
| **P0 骨架** | 目录、docker-compose、.env.example、DB init、Alembic | `docker compose up` 空跑成功 |
| **P1 核心** | Company Search、Market Data、Financials、DCF Engine、Dashboard | **NVDA 全流程可跑** |
| **P2 估值** | Bull/Base/Bear、WACC Auto/Manual、Sensitivity、Historical/Forecast、Cross Check、Reverse DCF、Scenario Matrix | 三情景+敏感表+反推 |
| **P3 X** | X API、Monitoring、AI 分类、摘要、DCF Impact | X 面板+AI建议(需 Apply) |
| **P4 Excel** | 13-sheet 专业模型、公式、Sensitivity、Sources、审计 | 导出后可人工改假设联动 |
| **P5 平台** | Watchlist、Alerts、AI Research、Provider 配置页 | 完整终端体验 |
| **P6 质量** | 全套测试(Unit/Integration/DCF/Excel/API/Provider)+ README | 测试全绿 |

---

## 13. Valuation Cross Check & Reverse DCF (专业投资者功能)

### 13.1 Cross Check
对比 `Current / Historical / 5Y Average / Peer / DCF Implied` 的
`Forward P/E · Forward EV/EBITDA · EV/Sales · P/S · FCF Yield`。
判断输出: `Multiple Expansion / Normalization / Compression`。

### 13.2 Reverse DCF
给定当前股价,反推市场隐含的 `Revenue CAGR / EBIT Margin / FCF Margin / WACC / Terminal Growth`。
回答「当前价格到底隐含了多高增长预期」。

### 13.3 Scenario Matrix & Probability Weighted DCF
三维(`Revenue Growth × EBIT Margin × WACC`)自动生成 100+ 组合,
叠加用户概率(Bear 20% / Base 60% / Bull 20%)→ 概率加权 Intrinsic Value。

### 13.4 Narrative vs Reality
比对「X 叙事」与「财务预估变化」,提示:
`"Market narrative has strengthened, but current financial estimates have not yet changed."`
或 `"Social sentiment is consistent with fundamental estimate revisions."`

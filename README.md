# DCF Investment Research Terminal

专业投研终端的轻量级估值工作台。

输入股票代码(如 `NVDA`),系统自动完成:**DCF 估值 + 实时市场数据 + 财务分析 + X 讨论跟踪 + AI 分析 + Excel 专业估值模型导出**。

> 核心技术原则:数据诚实、来源可追溯、AI 建议绝不自动修改估值假设、Provider 可替换。

---

## 一、功能概览

- **公司搜索**:支持美股 / 港股 / A股,ticker 标准化(`NVDA` / `0700.HK` / `600519.SH`)
- **财务数据**:5-10 年 Income / Balance / Cash Flow,自动计算 FCF
- **DCF 引擎**:FCFF DCF,与原始工作簿同口径(利息及其他非经营项按基准年延续、按税前利润计税),后端独立计算
- **三情景**:Bear / Base / Bull 独立计算 + 概率加权
- **WACC**:Auto / Manual,Calculated / Override(所有 Override 明确标记)
- **敏感性分析**:WACC × Terminal Growth 二维热力图(颜色可配置)
- **Reverse DCF**:反推市场隐含增长预期
- **Valuation Cross Check**:DCF / Forward P/E / EV/EBITDA / P/S / FCF Yield 交叉验证
- **X 讨论跟踪**:官方 API、17 类分类、来源可信度评分、DCF Impact 分析(需 Apply)
- **AI 投资研究**:结合财务 / DCF / 市场 / X 回答投资问题
- **原模型工作台**:直接读取用户的 DCF 工作簿(美股模板、控股模板、A 股模板),用原工作簿公式计算三情景,导出保留公式的原格式文件
- **Excel 快照导出**:13 个 Sheet 的计算快照(静态数值,不含公式联动)与公式审计
- **Watchlist / Alerts**:自选股;价格预警在终端运行期间每分钟后台检查,触发时顶栏提示(无邮件/系统推送;关闭终端后停止)

---

## 二、快速开始

### 方式 A:Docker(推荐)

```bash
cp .env.example .env    # 填写 API Key
docker compose up       # 启动 Frontend+Backend+PostgreSQL+Redis+Celery
```

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

### 方式 B:本地运行(Windows)

```bash
# 1. 初始化(创建 .env、venv、安装依赖)
.\scripts\setup_local.ps1

# 2. 启动后端(需本地 PostgreSQL,或将 DATABASE_URL 改为 SQLite)
.\scripts\run_backend.ps1

# 3. 启动前端(新终端)
.\scripts\run_frontend.ps1
```

### 方式 C:桌面启动器

Windows 使用 `launcher/bread_terminal_app.py` 作为桌面入口，可用
`launcher/Bread-terminal.spec` 打包为窗口应用（图标为 `launcher/bread.ico`）。
它会拉起本机后端与前端，不会重建或关掉已经在运行的服务；窗口还使用
`launcher/bread-icon.png`。

macOS 使用 `mac-start/start.sh`。该脚本调用 `mac-start/supervise.py`，
在独立会话中启动后端和 Next.js 前端，避免关闭桌面入口时把服务一起杀掉。

> Windows 首次使用请先执行 `.\scripts\setup_local.ps1` 初始化 venv 与依赖；
> 前端需已安装 Node.js。macOS 可先执行 `make setup`。

### 方式 D:本地运行(Linux / macOS)

```bash
make setup      # 初始化环境
make backend    # 启动后端
make frontend   # 启动前端
```

---

## 三、环境变量

复制 `.env.example` 为 `.env`。所有 API Key **仅存于 `.env`**,前端永不暴露。

```bash
DATABASE_URL=              # PostgreSQL
REDIS_URL=                 # Redis
X_API_KEY= X_BEARER_TOKEN= # X 官方 API
LLM_PROVIDER=              # zhipu | openai | mock(其余名称会降级为 mock 并在 /api/ai/status 标明)
OPENAI_API_KEY=            # 对应 LLM
MARKET_DATA_API_KEY=       # 可选
EXCEL_MODEL_ROOT=          # 原始 Excel 模型目录;留空则用 backend/models
```

原始模型仓库:<https://github.com/caoxiroger-spec/dcf-valuation-models>,把 `2026-08-10-16-39-04/` 复制(或软链)到 `backend/models/`,
或在 `.env` 中指定 `EXCEL_MODEL_ROOT`。目录结构为 `<TICKER>/DCF_<TICKER>_估值模型.xlsx`。

未配置的数据源统一显示「数据不可用」,**绝不编造数据**。

---

## 四、项目结构

```
├── docker-compose.yml       # 一键启动
├── .env.example             # 环境变量模板
├── docs/TECHNICAL_DESIGN.md # 完整技术设计
├── scripts/                 # 本地启动脚本
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI 路由
│   │   ├── services/        # 业务编排
│   │   ├── providers/       # 数据源适配器(可替换)
│   │   ├── dcf/             # DCF 引擎(纯计算)
│   │   ├── ai/              # LLM 统一接口
│   │   ├── x/               # X 监控
│   │   ├── excel/           # Excel 导出(models/builder/audit/generator)
│   │   ├── models/          # ORM
│   │   ├── schemas/         # Pydantic
│   │   └── tasks/           # Celery 后台任务
│   └── tests/               # 单元/集成/API 测试
└── frontend/
    └── src/                 # Next.js
```

---

## 五、测试

```bash
# 后端测试(在 backend 目录)
.venv\Scripts\python -m pytest          # Windows
pytest                                  # Linux/macOS
```

覆盖:DCF 计算测试(含固定测试案例)、WACC 测试、敏感性测试、情景测试、API 测试、Provider 测试、
原工作簿引擎对齐测试(需 `EXCEL_MODEL_ROOT` 指向模型目录,否则自动跳过)。

---

## 五·一、Excel 导出

两条路径,用途不同:

| 路径 | 入口 | 内容 |
|---|---|---|
| `GET /api/workbooks/{ticker}/export` | 首页模型工作台「导出」 | 用户原始工作簿 + 已保存的情景修改 + 重算结果;公式、样式、批注全部保留,Excel 打开即重算 |
| `POST /api/export/excel` | 公司页 **Excel Export** | 程序生成的 13 表计算快照,全部为静态数值 |

快照导出:选择情景与单位后点击生成。后端异步创建任务,
前端轮询 `GET /api/export/{file_id}` 获取进度与审计结果,完成后可下载 `.xlsx`。

- **13 个 Sheet**:Cover、Summary、Assumptions、Historical Financials、Forecast、
  DCF、WACC、Sensitivity、Scenarios、Valuation、Market Data、X Insights、Sources
- **静态快照**:Revenue / EBIT / FCFF / PV(FCF) / 终值均为模型计算结果,文件内没有公式;需要联动请用原工作簿导出
- **格式规范**:蓝 = 硬编码输入,黑 = 公式,绿 = 外部数据,灰 = 历史数据
- **公式审计**:Formula Check、Balance Check、DCF Check、Sensitivity Check,
  结果在页面与 Excel 中呈现(pass / warn / fail)

> 注:无 Redis/Celery 环境时,导出任务使用内存注册表 + 后台线程完成;
> 生产环境(Docker)下可平滑切换到 Celery worker。

---

## 六、开发路线图

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0 | 项目骨架、Docker、DB、脚本 | ✅ |
| P1 | 公司搜索、市场数据、财报、DCF 引擎、Dashboard | ✅ |
| P2 | 三情景、WACC Auto/Manual、Sensitivity 热力图、Cross Check、Scenario Matrix | ✅ |
| P3 | X 监控、AI 分类/摘要/DCF Impact | ✅ |
| P4 | Excel 快照导出、审计 | ✅ |
| P5 | Watchlist、Alerts(终端运行期间后台检查 + 顶栏通知;Docker 下 Celery 任务)、AI Research(需配置 LLM) | ✅(无邮件/系统推送) |
| P6 | 原模型工作台、桌面启动器、测试 | ✅(Windows 启动器依赖本机 Python/Node) |
| P7 | A 股模板、后台预警、列表密度/涨跌列偏好 | ✅,见 `docs/EXCEL_MODEL_REVIEW_2026-10-21.md` |
| P8 | 鉴权与多用户、显示币种折算、邮件/系统推送 | 待开始;当前为单机工具,所有数据归属同一演示用户 |

---

## 七、数据诚实声明

本系统严格区分 **原始数据 / 用户假设 / 市场共识 / AI推断 / X讨论 / DCF结果**。
任何 AI 生成内容都明确标注,缺失数据一律显示「数据不可用」,不伪造财务数据、市场价格或 X 帖子。

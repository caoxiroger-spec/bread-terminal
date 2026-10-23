# Excel 模型核对与功能实现方案

核对日期：2026-10-21。模型仓库：`caoxiroger-spec/dcf-valuation-models`（克隆到 `/home/user/dcf-valuation-models`）。代码仓库：`caoxiroger-spec/bread-terminal`，分支 `claude/modest-rubin-80uqll`。

本文件记录三件事：模型仓库里有什么、Bread-terminal 对这批模型的实际支持程度（全部经实测）、以及把所有功能做完需要改哪些地方。

## 一、模型仓库内容

### 1. 目录结构

`2026-08-10-16-39-04/` 就是 `backend/app/config.py` 里 `excel_model_root` 默认指向的 `D:\workbudy\2026-08-10-16-39-04`。里面有四类文件：

| 类别 | 文件 | 程序是否读取 |
| --- | --- | --- |
| 有效模型 | `<TICKER>/DCF_<TICKER>_估值模型.xlsx`，共 12 个（AAPL、ARM、BRK_B、GLW、GOOG、MRVL、MSFT、MU、NVDA、PDD、TSLA、TSM） | 读取 |
| 根目录副本 | `DCF_<TICKER>_估值模型.xlsx` 13 个（含 `DCF_BRK.B_` 与 `DCF_BRK_B_` 两份） | 不读取；内容与子目录版本全部不同 |
| 汇总表 | `DCF_估值模型_核心持仓.xlsx` | 不读取 |
| A 股模型 | `优彩资源/`、`优彩资源_v5/`、`2026-08-21-10-14-36/优彩资源DCF/` 共 8 个版本 | 不读取，解析失败 |
| 历史备份 | `_backup_pre_regen/`、`_backup_pre_upgrade/`、`*_pre_revenuefix.xlsx`、`*_pre_cnyfix.xlsx` 等 | 按规则跳过 |

### 2. 工作簿模板

12 个有效模型使用同一套 8 表模板：`估值摘要`、`估值假设`、`利润表`、`资产负债表`、`现金流量表`、`DCF计算`、`敏感性分析`、`营运资本与CapEx`。全部是公式链，修改 `估值假设` 蓝色单元格后三表和估值自动更新。NVDA 为例共 560 个公式单元格。

`估值假设` 关键单元格（服务层 `excel_model_service.py` 按固定地址读取）：

| 单元格 | 含义 |
| --- | --- |
| B5–B9 | FY+1 至 FY+5 收入增长率 |
| B12 / B13 / B14 | 毛利率 / 研发费用率 / 销售管理费用率；B15 = `B12-B13-B14` 为营业利润率 |
| B18–B22 | 有效税率、D&A/收入、CapEx/收入、营运资本变动/收入、股息支付率 |
| B25–B31 | Rf、ERP、Beta、Ke、Kd、债务权重、WACC（`=B28*(1-B30)+B29*(1-B18)*B30`） |
| B34 | 永续增长率 |
| B37 / B38 / B39 | 当前股价、流通股本（亿）、净债务（亿） |
| B40 | 模型类型（空 = OPERATING，`HOLDING` = 控股模型） |
| B42 / B43 / B44 | 控股模型：投资组合市值、经营利润基数、控股折扣 |

C 列是假设依据，D 列是 SEC 历史实际值；Workbench 把它们当作"理由"和"证据"展示。

DCF 口径：五年预测，中期折现（0.5、1.5…4.5 年），终值 `FCF5×(1+g)/(WACC-g)` 也按 4.5 年折现。现金流：`FCF = 净利润 + D&A + 营运资本变动 − CapEx`，其中净利润 = (营业利润 − 利息及其他非经营) × (1 − 有效税率)，"利息及其他非经营"按基准年常数延续。

### 3. 缓存值缺失

除 `2026-08-21-10-14-36/优彩资源DCF/DCF_优彩资源_估值模型2026.8.21.xlsx`（989 个缓存值）外，所有工作簿的公式单元格缓存值为空，说明文件由程序生成后没有在 Excel 中重算保存过。任何用 `data_only=True` 读取的工具都会得到空值。服务层已经规避（`_calc_valuation` 重新计算、Workbench 用 `formulas` 库求值），但用户在其他工具里打开时看到的是空白。

## 二、Bread-terminal 对这批模型的实际支持（实测）

### 1. 测试

把 `EXCEL_MODEL_ROOT` 指向模型目录后，之前 ERROR 的 6 个用例全部通过：

```
EXCEL_MODEL_ROOT=/home/user/dcf-valuation-models/2026-08-10-16-39-04 \
  python -m pytest -o addopts='' -q tests/test_workbook_updates.py tests/test_workbook_workspace.py tests/test_excel_model_service.py
# 22 passed
```

### 2. 首页 Workbench（`/api/workbooks/*`）：与 Excel 完全一致

`workbook_workspace.calculate()` 用 `formulas` 库直接执行原工作簿公式。用 LibreOffice headless 对 12 个模型重算后对比每股内在价值：

| 股票 | Workbench | LibreOffice | 差值 | 耗时 ms |
| --- | ---: | ---: | ---: | ---: |
| AAPL | 147.0598 | 147.0598 | −3.1e-13 | 1983 |
| ARM | 60.0503 | 60.0503 | −7.1e-15 | 1549 |
| BRK.B | 529.3898 | 529.3898 | −2.3e-13 | 1348 |
| GLW | 43.9278 | 43.9278 | −2.8e-14 | 1780 |
| GOOG | 184.2899 | 184.2899 | 3.4e-13 | 1527 |
| MRVL | 79.4984 | 79.4984 | 4.3e-14 | 1953 |
| MSFT | 368.0664 | 368.0664 | −4.5e-13 | 1408 |
| MU | 1581.1137 | 1581.1137 | −1.1e-12 | 2023 |
| NVDA | 189.1056 | 189.1056 | 3.1e-13 | 1597 |
| PDD | 1700.6533 | 1700.6533 | −1.6e-12 | 2578 |
| TSLA | −39.7757 | −39.7757 | 5.0e-14 | 1154 |
| TSM | 95.5437 | 95.5437 | −1.4e-14 | 1362 |

12/12 一致，无未解析公式、无错误单元格。`export_original()` 直接修补原 xlsx 的 ZIP 分片：保留全部公式、样式与附件，把编辑值写入输入单元格，把计算结果写入公式单元格缓存，并设置 `fullCalcOnLoad=1`。这条路径是真正的"公式联动导出"。

**纠正上一轮结论：**"Excel 导出没有公式"只对旧的 `/api/export/excel` 13 表快照路径成立，不适用于首页 Workbench 导出。

### 3. 旧 `/api/dcf/*` 引擎：与 Excel 有偏差

`/company/[ticker]/dcf`、`sensitivity`、`scenario-matrix`、`cross-check`、`/forecast`、`/legacy-dashboard` 这些页面走 `dcf_defaults.py → excel_model_service.model_to_defaults() → dcf/engine.py`。引擎用标准 FCFF（`NOPAT = EBIT×(1−t)`），不读 `利润表!行10 利息及其他非经营`，税基也不同。实测偏差：

| 股票 | 旧引擎 | Excel | 偏差 |
| --- | ---: | ---: | ---: |
| AAPL | 147.38 | 147.06 | −0.2% |
| ARM | 58.67 | 60.05 | +2.4% |
| BRK.B | 529.39 | 529.39 | 0 |
| GLW | 45.12 | 43.93 | −2.6% |
| GOOG | 182.75 | 184.29 | +0.8% |
| MRVL | 53.45 | 79.50 | **+48.7%** |
| MSFT | 360.16 | 368.07 | +2.2% |
| MU | 1582.56 | 1581.11 | −0.1% |
| NVDA | 185.06 | 189.11 | +2.2% |
| PDD | 1700.65 | 1700.65 | 0 |
| TSLA | −38.85 | −39.78 | +2.4% |
| TSM | 97.61 | 95.54 | −2.1% |

MRVL 偏差大是因为它的 `利息及其他非经营` 为 −19.26 亿，占收入 23%，工作簿把它当作常数延续到五个预测年。结果是：同一只股票，首页显示 79.50，公司子页面显示 53.45。

### 4. 两条导出路径

| 路径 | 页面 | 内容 |
| --- | --- | --- |
| `GET /api/workbooks/{ticker}/export` | 首页 Workbench "导出" | 原工作簿 + 编辑值 + 缓存结果，公式完整 |
| `POST /api/export/excel` | `/company/[ticker]/export` | 程序生成的 13 表，全部静态数值，`"formula"` 只是字体颜色 |

## 三、问题清单

1. **根目录 13 个副本是旧版本。** 摘要行没有"更新日期"，股价是 8 月初的（NVDA 224.09 vs 子目录 237.47），估值结果差一倍（NVDA 100.84 vs 189.11）。程序只读子目录，但人工打开容易拿错。
2. **`核心持仓` 汇总表是手填文本且已过期。** NVDA 写 WACC 14.0%、公允价值 $72.42，单模型实际是 10.25%、$189.11；BRK_B 写 $924.54，实际 $529.39；PDD 单位口径也不一致。12 行里没有一个公式。
3. **优彩资源（002998.SZ）A 股模型无法接入。** 三个原因：目录名 `优彩资源` 不满足 ticker 正则，`list_models()` 跳过；`估值假设` 布局不同（B40 是股价、B41 总股本、B34 WACC、B37 g、单位为万元），服务层按 B37/B38/B40 硬编码读取，报 `Unsupported workbook model type: 7.73`；2026-08-21 版本多了一张 `业绩预测` 表插在第二位，所有按索引取表的代码（`_sheet(wb, 1)`、`source["sheets"][1]`）都会错位。
4. **两套计算口径并存**（见二.3），公司子页面与首页数字不一致，MRVL 差 48.7%。
5. **旧 13 表导出是静态快照**，与 README "公式优先、可继续人工修改"不符。
6. **配置硬编码 Windows 路径**：`config.py` 和两个 `.env.example` 里都是 `D:\workbudy\...`；没有模型目录时 6 个测试 ERROR 而不是 skip。
7. **工作簿没有缓存值**（见一.3）。
8. **BRK.B 控股模型 `DCF计算!B9:F9` 用非复利投影，growth_y5 未使用**；服务层已识别并给 warning，但汇总表和导出不显示。
9. 上一轮已列的其他问题仍在：LLM 未实现的 provider 静默降级、Alerts 无后台任务、偏好设置不生效、无鉴权、仓库卫生。

## 四、修改方案

### P0 — 让现有功能对这批模型完全可靠

**a. 模型目录治理（在 `dcf-valuation-models` 仓库）** — 已完成（分支 `claude/model-repo-cleanup`）：根目录副本、手工汇总表、`_backup_*`、AAPL 单位试算版、优彩历史版本全部进 `_archive/`；优彩现行版归位为 `002998_SZ/DCF_002998_SZ_估值模型.xlsx`；核心持仓表改为 `/api/workbooks/portfolio/export` 生成的 13 行；README 写明规则。整理后 `list_models()` 识别 13 个模型，全量测试 301 passed

- 确立 `<TICKER>/DCF_<TICKER>_估值模型.xlsx` 为唯一有效版本。根目录 13 个副本、`DCF_BRK.B_估值模型.xlsx` 移入 `_archive/2026-08-初版/`。
- `优彩资源` 三个目录合并为 `002998.SZ/DCF_002998.SZ_估值模型.xlsx`，最新版取 `2026-08-21-10-14-36/优彩资源DCF/DCF_优彩资源_估值模型2026.8.21.xlsx`，其余移入 `_archive/`。
- `DCF_估值模型_核心持仓.xlsx` 不再手填：改成由程序生成（见 P1-i），或至少改成跨工作簿公式引用。
- README 写明以上规则。

**b. 配置与测试（`bread-terminal`）** — 已完成（提交见 git log）

- `backend/app/config.py:65` `excel_model_root` 默认改为 `./models`（相对 backend 目录），`.env.example` 与 `backend/.env.example` 同步；`docker-compose.yml` 增加卷挂载。
- `backend/tests/conftest.py` 增加 session 级 fixture：目录不存在时 `pytest.skip("需要 EXCEL_MODEL_ROOT")`，让 `test_workbook_updates.py`、`test_workbook_workspace.py`、`test_excel_model_service.py` 在干净 clone 下跳过而不是 ERROR。
- 推荐把 `dcf-valuation-models` 作为 git submodule 挂到 `backend/models/`，CI 直接 checkout 后跑全量测试。

**c. 统一计算口径** — 已按方案 2 完成：引擎增加 `non_operating_expense`（取 `利润表!F10`，按 `G10=F10` 常数延续；`G10` 为常数时取该常数；其它写法拒绝），12 个模型与 LibreOffice 重算误差 ≤ 2.3e-15，回归测试 `backend/tests/test_workbook_engine_alignment.py`。

原方案记录如下，方案 1 仍可作为后续选项：

1. 公司子页面改调用 Workbench 引擎。`/company/[ticker]/dcf`、`sensitivity`、`scenario-matrix`、`forecast` 的数据源从 `/dcf/default-assumptions + /dcf/calculate` 改为 `/workbooks/{ticker}/calculate`。敏感性矩阵用 `calculate(ticker, cases)` 对 WACC×g 网格批量求值（已有签名缓存，每格约 1.5 s，5×5 网格需加后台任务或缩减网格）。
2. 让 `dcf/engine.py` 对齐工作簿：`DCFInputs` 增加 `non_operating_income`（取 `利润表!F10`）和 `tax_on_pbt: bool`；`model_to_request()` 传入；`_build_fcff_series` 改为 `NI = (EBIT − other) × (1 − t)`，`FCF = NI + D&A − CapEx − ΔNWC`。验证目标：NVDA 189.1056、MRVL 79.4984（与表二.2 一致，误差 < 1e-6）。

不论哪种，页面上凡是非 Workbench 来源的估值都要标注计算引擎。

**d. 旧 13 表导出下线或改写** — 已完成（保留快照路径，页面增加指向原工作簿公式导出的入口；README 改为两条路径对照）

推荐：`/company/[ticker]/export` 页面改为跳转首页 Workbench 并打开导出；`/api/export/excel` 保留但响应里标明 `"engine": "snapshot"`。若要保留 13 表，`excel/builder.py` 的 `write_cell(..., "formula")` 必须真的写 `=` 公式，并新增测试断言公式单元格数量 > 0。

**e. README 修正** — 已完成

功能表、"公式优先"描述、LLM provider 列表（只剩 mock/openai/zhipu）、路线图 P5/P6 状态、测试数字（后端 250+22、前端 107）。

### P1 — 补齐缺失功能

**f. A 股模板支持** — 已完成（见第六节）

- `excel_model_service._parse_workbooks()` 改为按 A 列标签定位（"WACC"、"永续增长率"、"当前股价"、"总股本"/"流通股本"、"净债务"、"有效税率"），不再硬编码 B37/B38/B39/B40；单位从标题解析（亿 / 万 / 百万），统一换算为原始币种金额。
- 取表改为按名：`wb["估值假设"]`、`wb["利润表"]`、`wb["估值摘要"]`。`workbook_workspace.template()` 第 100 行和 `export_original()` 第 325 行的 `sheets[1]` 改为按名定位 `估值假设`。
- `_canonical_ticker` / `canonical()` 的正则放宽到 `002998.SZ`、`600519.SH`、`0700.HK`。
- 验证：三个优彩版本均能 `load_model`，Workbench 计算结果与 LibreOffice 一致。

**g. 工作簿缓存回填脚本** — 已完成：`scripts/recalc-workbooks.py <模型目录> [--in-place]`，默认只写 `_recalc_out/` 副本并打印每只股票的 `估值摘要!B6`

新增 `scripts/recalc-workbooks.py`：用 `soffice --headless --convert-to xlsx` 重算后，把缓存值写回原文件（保留公式），或输出到 `_recalc_out/`。让用户用任何工具打开都能看到数字。可选，不影响终端本身。

**h. 核心持仓汇总自动生成** — 已完成：`GET /api/workbooks/portfolio/export`（服务 `workbook_portfolio.py`），Workbench 股票池页「导出核心持仓汇总」按钮

后端已有 `/workbooks/monitor/overview` 与 `/workbooks` 列表。新增 `GET /workbooks/export/portfolio` 用 openpyxl 生成 `核心持仓.xlsx`：每行 = 一只股票的 Base 情景（股价、Beta、WACC、g、公允价值、上行空间、EV、终值占比、评级），数值来自 Workbench 计算，并附来源工作簿名与修订号。替代手填表。

**i. 控股模型警告外显** — 已完成：股票池列表带 `warnings` / `engine_available`，Workbench 股票代码旁显示 ⚠（悬停看原因）与「仅原公式」标记；汇总表「备注」列同样列出

`excel_model_service` 的 `audit.warnings`（BRK.B 非复利投影）在 Workbench 股票池和导出 Cover 中显示。

**j. 验收文档未完成项**（`docs/BREAD-WORKBOOK-ACCEPTANCE.md`）：财季到来后自动扩列滚动预测年度、X 中文热度、全部公司访谈摘要。

### P2 — 工程清理

- LLM：未实现的 provider 在 `/ai/status` 明确报错而非降级为 mock；README 和 `.env.example` 只列已实现的。
- Alerts：Celery beat 增加定时检查任务 + 至少一种通知渠道。
- 偏好设置：币种与密度下沉到 `utils/format.ts`，全站生效。
- 鉴权：部署到局域网之外前加登录；否则在 README 明确"单机工具"。
- 仓库卫生：移除被跟踪的 `_*.py`、`*.err`、截图、`.lnk`；`.gitignore` 加 `*.err`；删掉 `package-lock.json` 只留 pnpm；修正 `pnpm-workspace.yaml`。
- 弃用项：FastAPI `on_event` → lifespan；`utcnow()` → 带时区；pytest-asyncio 设置 loop scope。

## 五、验证命令

```bash
# 后端（backend 目录）
EXCEL_MODEL_ROOT=/path/to/dcf-valuation-models/2026-08-10-16-39-04 \
  python -m pytest -o addopts='' -q          # 期望 272 passed, 16 skipped

# 前端（frontend 目录）
./node_modules/.bin/vitest run                # 期望 107 passed
./node_modules/.bin/tsc --noEmit

# 公式引擎 vs LibreOffice（任选一只）
soffice --headless --calc --convert-to xlsx --outdir /tmp/out NVDA/DCF_NVDA_估值模型.xlsx
# 读取 /tmp/out/…xlsx 的 估值摘要!B6，与 /api/workbooks/NVDA/calculate 的 cases.base.metrics.intrinsic 比较
```

## 六、已落地的修改（2026-10-21）

| 文件 | 修改 |
| --- | --- |
| `backend/app/dcf/engine.py` | `DCFInputs.non_operating_expense`；FCFF 改为 `(EBIT − 非经营项) × (1 − t) + D&A − CapEx − ΔNWC` |
| `backend/app/services/excel_model_service.py` | 读取 `利润表!F10/G10`，写入 `historical.non_operating_expense_100m` 并带入 `dcf_request.assumptions`；不支持的 G10 写法拒绝 |
| `backend/app/services/dcf_service.py` | `_build_inputs` 透传该假设（calculate / sensitivity / scenario-matrix 共用） |
| `backend/app/config.py` | `excel_model_root` 默认改为空；`Settings.excel_model_dir()` 依次解析显式配置 → `backend/models` → 旧版 Windows 目录 |
| `backend/app/api/system.py`、`api/dcf.py` | 使用解析后的目录并在响应中返回 |
| `backend/tests/conftest.py`、`test_workbook_updates.py` | `real_workbooks` fixture：模型目录缺失时 skip 而非 ERROR |
| `backend/tests/test_workbook_engine_alignment.py` | 新增：口径单元测试 + 12 只股票与 LibreOffice 值对齐（无模型目录时跳过） |
| `.env.example`、`backend/.env.example`、`docker-compose.yml`、`README.md` | 去掉硬编码路径，补充模型目录说明与卷挂载 |

验证：无模型目录 254 passed / 34 skipped / 0 error；有模型目录 285 passed / 3 skipped。前端无改动（请求体直接使用 `dcf_request.assumptions`，自动带上新假设）。

### 第二批（A 股模板、导出入口、README）

| 文件 | 修改 |
| --- | --- |
| `backend/app/services/excel_model_service.py` | `_canonical_ticker` 支持 `002998_SZ → 002998.SZ`（SZ/SH/HK/BJ）；跳过 `备份/backup/旧版/_pre_` 文件；`_named_sheet` 按表名取 摘要/假设/利润表/DCF计算，索引仅作兜底；`估值假设` 参数按 A 列标签定位（FY+n 收入增长率、毛利率、销售费用率+管理费用率、有效税率、WACC、永续增长率、当前股价、总股本/流通股本、净债务……），固定地址兜底；单位从"(万股)/(亿股)/单位：万元"识别为 `unit_scale`（万=1e4、亿=1e8）；非模板 WACC 公式、逐年绝对 D&A/CapEx、非模板 `利润表!G10` 记录警告并让估值阶段拒绝，而不是整个模型消失；`list_models()` 列出所有可识别工作簿并带 `engine_available` / `error` / `warnings` |
| `backend/app/services/workbook_workspace.py`、`workbook_ratios.py` | `_sheet_roles()` 按表名定位摘要/假设/利润表，`role(source, …)` 取代 `sheets[1]`/`sheets[2]`/`worksheets[1]`（优彩 8.21 版多了"业绩预测"表） |
| `backend/tests/test_ashare_workbook.py` | 新增：ticker 规范化；真实优彩工作簿（存在时）列入股票池、引擎如实不可用、Workbench 计算 12.0192043261606 与 LibreOffice 一致、原格式导出；合成的"插表+行下移"布局按标签解析 |
| `frontend/src/app/company/[ticker]/export/page.tsx` | 快照导出页加"模型工作台的原工作簿导出"链接 |
| `README.md` | 功能表、两条导出路径对照、LLM provider 列表、路线图、测试说明 |

验证：有模型目录 295 passed / 3 skipped；无模型目录 262 passed / 36 skipped；前端 107 passed、`tsc` 通过。

优彩资源接入方式：把 `2026-08-21-10-14-36/优彩资源DCF/DCF_优彩资源_估值模型2026.8.21.xlsx` 放到 `<EXCEL_MODEL_ROOT>/002998_SZ/DCF_002998_SZ_估值模型.xlsx`。公司子页面的 `/dcf/*` 估值对它显示"不可用"并给出原因（市值加权 WACC、逐年绝对 D&A/CapEx、资产负债表驱动的营运资本都不是引擎口径），首页 Workbench 正常计算与导出。

## 七、本次未做

- 没有启动完整前后端做浏览器端到端检查。
- 没有真实调用行情、新闻、SEC、LLM 接口。
- 模型仓库（`dcf-valuation-models`）本身未改动：根目录副本归档、核心持仓表、优彩资源目录整理仍待做（P0-a / P1）。
- 鉴权 / 多用户仍未做：所有数据归属硬编码的 `demo@local`，部署到局域网之外前必须加登录。
- 偏好里的「显示币种」只保存设置，未做全站折算（没有汇率源）；页面上已如实标注。
- 预警通知只有终端内通知（顶栏铃铛与弹出提示）；没有邮件 / 系统推送；终端关闭后进程内检查停止（Docker 部署可由 Celery 任务接管）。

### 第四批（P2 工程项，2026-10-23）

| 文件 | 修改 |
| --- | --- |
| `backend/app/services/alert_service.py` | 新增：预警评估 / 落库 / 触发事件（`alert_events` 表）统一实现；行情缺失不触发不猜价 |
| `backend/app/api/alerts.py` | `/alerts/check` 改调服务；新增 `GET /alerts/events` |
| `backend/app/services/workbook_monitor.py` | 新增 `alert-monitor` 线程，每 `ALERT_MONITOR_INTERVAL`（默认 60）秒检查一次；`ALERT_MONITOR_ENABLED=0` 关闭 |
| `backend/app/tasks/alerts.py`、`celery_app.py` | Celery 任务 `app.tasks.alerts.check_all`，beat 每 60 秒（Docker 部署） |
| `backend/app/main.py` | `on_event` → `lifespan`；启动时幂等建表 |
| `backend/pytest.ini` | `asyncio_default_fixture_loop_scope = function` |
| `frontend/src/hooks/usePreferences.ts`、`components/layout/PreferencesBoot.tsx`、`app/layout.tsx`、`globals.css` | 偏好全站生效：启动读本地偏好并与服务端同步；密度写到 `<html data-density>`，comfortable 加大表格行距 |
| `frontend/src/app/{markets,screener,watchlist}/page.tsx` | 「涨跌」列受 `show_change` 控制 |
| `frontend/src/app/settings/preferences/page.tsx` | 复用同一组键；保存后派发事件即时生效；币种选项标注"仅保存设置" |
| `frontend/src/components/layout/TopBar.tsx` | 轮询 `/alerts/events`，触发时弹出提示并计入铃铛未读 |
| `.gitignore`、仓库 | 移除 56 个被跟踪的调试脚本、`.err` 日志、截图、`.lnk`、`last-session.json`、`package-lock.json`；`pnpm-workspace.yaml` 修正为单包 |
| `backend/tests/test_alert_service.py` | 新增：触发 / 恢复 / 重复不记录 / 行情缺失 / 后台周期吞错 |

LLM：`/ai/status` 与 `/ai/research` 对未实现的 provider 已返回 `unsupported_provider`，README 已只列 zhipu/openai/mock，无需再改。

验证：有模型目录 306 passed / 3 skipped（警告 11 → 7）；无模型目录 271 passed / 38 skipped；前端 107 passed、`tsc` 通过；TestClient 实测创建预警 → 检查 → 触发事件记录 1 条。

### 第三批（汇总表、回填脚本、警告外显）

| 文件 | 修改 |
| --- | --- |
| `backend/app/services/workbook_portfolio.py` | 新增：遍历股票池，对每只股票按已保存修订执行 `workspace.calculate()`，生成「估值汇总」+「说明」两表；评级阈值与原工作簿 `估值摘要!A26` 一致（>15% 低估 / −10%~15% 合理 / 其余高估），不输出加仓减仓建议；引擎不复现的模型标「仅工作簿公式」 |
| `backend/app/api/workbooks.py` | `GET /workbooks/portfolio/export` |
| `frontend/src/components/workbench/Panels.tsx`、`Workbench.tsx` | 股票池页加导出按钮；股票代码旁 ⚠ 与「仅原公式」标记 |
| `scripts/recalc-workbooks.py` | 新增：LibreOffice 无头重算，副本输出到 `_recalc_out/`，`--in-place` 才覆盖并先备份 |
| `backend/tests/test_workbook_portfolio.py` | 新增：评级阈值；真实模型下 NVDA/BRK.B 行与 LibreOffice 值一致、12 行齐全、无投资建议列 |

验证：有模型目录 303 passed / 3 skipped；无模型目录 268 passed / 38 skipped；前端 107 passed、`tsc` 通过；`recalc-workbooks.py` 在 NVDA/MRVL 副本上输出 189.1056 / 79.4984，原文件未改动；TestClient 实测 `/api/workbooks/portfolio/export` 返回 12 行。

这张自动生成的汇总表可以替代模型仓库里手填的 `DCF_估值模型_核心持仓.xlsx`（该表 NVDA 写 WACC 14%、公允 $72.42，已与单模型脱节）。

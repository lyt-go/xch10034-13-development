# 重大动物疫病防控系统

防疫员、检疫员和兽医主管共同管理养殖场免疫接种和疫情排查，记录抗体检测结果和扑杀处置，核验免疫密度后按防控方案启动应急响应。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 养殖场登记 | `farm_register` | 场户档案 | 场户编号、场户名称、所在区域 |
| 疫苗管理 | `vaccine_manage` | 疫苗档案 | 疫苗名称、疫苗类型、生产厂家 |
| 免疫记录 | `immunity_record` | 免疫档案 | 关联场户、畜种、疫苗名称 |
| 抗体检测 | `antibody_test` | 检测报告 | 关联场户、样品编号、检测病种 |
| 疫情报告 | `outbreak_report` | 疫情档案 | 报告来源、疑似病种、发生场户 |
| 扑杀处置 | `cull_disposal` | 处置档案 | 关联疫情、扑杀畜种、扑杀数量 |
| 疫区划定 | `epidemic_zone` | 疫区档案 | 关联疫情、疫点范围、疫区范围 |
| 检疫监督 | `quarantine_check` | 检疫档案 | 检疫对象、检疫畜种、检疫数量 |
| 消毒灭源 | `disinfect_work` | 消毒记录 | 消毒对象、消毒范围、消毒药剂 |
| 流行病学调查 | `monitor_survey` | 流调档案 | 调查病种、调查区域、调查户数 |
| 应急物资 | `emergency_supply` | 物资档案 | 物资名称、物资类型、数量 |
| 人员培训 | `personnel_train` | 培训记录 | 培训主题、培训对象、培训讲师 |
| 实验室认证 | `lab_accredit` | 认证档案 | 实验室名称、认证项目、认证机构 |
| 信息报送 | `data_reporting` | 报送档案 | 报送单位、报送内容、报送时间 |
| 跨境联防 | `cross_border` | 联防档案 | 联防区域、参与单位、联防措施 |
| 扑杀补偿 | `compensation_fund` | 补偿档案 | 关联疫情、补偿对象、扑杀数量 |
| 风险评估 | `risk_assessment` | 评估报告 | 评估对象、评估病种、风险因素 |
| 年度总结 | `annual_summary` | 总结报告 | 总结年份、免疫密度、疫情次数 |

## 分县批量交卷（信息报送增强）

信息报送在原有逐条登记/动作工作台之外，新增「勾选各县资料 → 多县批量交卷 → 分县接收回执」的专用工作台
（前端路由 `/data_reporting` 的 `BatchSubmitPanel`，后端业务集中在 `app/services/data_reporting.py`，
路由为 `app/routers/reporting.py`，且在 `app/routers/__init__.py` 中先于通用资源路由注册）。

核心规则：

- **按县勾选、一县一回执**：`POST /api/reporting/batches` 的 `selections` 按县给出 `paper_ids`，
  一次批量提交为每个县开立独立回执（`HZ-<轮次号>-<县代码>`），初始为「待回执」，支持县级响应延迟。
- **回执按县与报送原件归属**：回执核发（`POST /api/reporting/receipts/{id}/issue`）时由收件员核对落款，
  并冻结当时「落款 + 来源页」快照；跨县即使卷编号相同（种子中甲乙两县同为 `NJ-2026-001`）也互不替换。
- **撤旧补新、县内可追溯**：回执返回前可 `POST /api/reporting/papers/{id}/withdraw` 撤销旧稿；
  随后 `POST /api/reporting/replacements` 提交同县替换卷（必须带 `replaces_paper_id`，服务端校验同县归属），
  建立 `原件 → 替换卷` 链；`GET /api/reporting/papers/{id}/trace` 返回替换链、新旧落款对照与跨县同编号提示。
- **同轮同县仅一份有效件**：旧稿撤销后、替换卷补报前该县回执不能核发；存在多份有效件时同样拒绝出回执。
  一个县撤换不阻塞其他已满足条件的县，批次状态独立推进（进行中 / 部分回执 / 已完成）。
- **年度总结联动**（`app/services/annual_summary.py` + `/api/reporting/summaries/{id}/*`）：
  年度总结工作台（`/annual_summary` 的 `CountyReceiptPanel`）只能关联「已回执」的分县回执继续编制；
  `POST .../link` 支持逐县或一键关联，`POST .../claim` 按回执逐县补领该县本轮唯一当前合规替换卷，
  已撤销旧稿不可补领但落款仍可在追溯弹窗中对照。

工作流状态（批次、回执、事件、补领单）保存在 SQLite 的 `workflow_kv` 表（命名空间
`reporting_batch_flow`），报送卷本身仍是 `data_reporting` 模块记录并扩展 `区县/县代码/卷编号/落款/来源页/
交卷状态/替换自/被替换为` 等字段；既有 18 个模块的清单与概览口径不变。种子数据含完整演示开局：
甲县卷 `#4`、乙县旧稿 `#5`（同编号）、编制中的年度总结 `#4`。

主要接口：

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/reporting/state` | 工作台全量状态（县分组、批次、回执、事件、补领） |
| `GET /api/reporting/counties` | 按县归并的可勾选卷资料 |
| `POST /api/reporting/papers` | 登记县卷资料（卷编号、落款、来源页） |
| `POST /api/reporting/batches` | 勾选多县批量交卷，逐县开立待回执 |
| `POST /api/reporting/receipts/{id}/issue` | 收件员核对落款并返回分县回执（冻结快照） |
| `POST /api/reporting/papers/{id}/withdraw` | 回执返回前撤销本县旧稿 |
| `POST /api/reporting/replacements` | 县内补报替换卷（跨县同编号隔离校验） |
| `GET /api/reporting/papers/{id}/trace` | 替换链、落款对照、跨县同编号提示 |
| `GET /api/reporting/summaries/{id}/workbench` | 年度总结的关联回执与补领记录 |
| `POST /api/reporting/summaries/{id}/link` | 关联一份/多份分县回执到总结报告 |
| `POST /api/reporting/summaries/{id}/claim` | 逐县补领当前合规替代卷 |

业务校验失败沿用全站契约返回 HTTP 200 + `{ok:false,message}`；资源不存在返回 404。

验收与回放：

```bash
cd backend
.venv/bin/python -m pytest tests/ -q          # 甲/乙完整场景 + 隔离/校验单测（独立临时库）
./run.sh &                                     # 启动后端（首次自动播种演示数据）
.venv/bin/python scripts/run_live_scenario.py   # 对运行中的服务回放 21 项断言
cd ../frontend && npm run build                # vue-tsc 类型检查 + 生产构建
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

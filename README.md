# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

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
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 影像共享授权 | `image_grant` | 影像共享授权 | 授权编号、关联架次、调查区域、授权小组、授权版本 |
| 影像材料 | `image_material` | 影像片段 | 影像编号、关联架次、调查区域、影像版本、清晰度 |
| 原图处理时段 | `image_slot` | 处理时段 | 时段编号、关联架次、调查区域、班次、占用小组、开始时间 |
| 调查影像领用单 | `image_requisition` | 领用单 | 领用单编号、关联架次、调查区域、领用小组、申请版本、原授权编号、实际采用范围、签用版本 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 无人机影像分区共享与调查影像领用

无人机影像不再按整架次笼统授权，而是按「调查区域 + 申请小组」分别授权，
同架次 DR-748 的甲、乙两区相互独立。核心规则：

- **分区授权可撤回**：`image_grant` 撤回后，该区域片段立即失去签用资格；
  已出具调查的历史采用记录不受影响，仍可独立回查。
- **凭编号不能越权**：`image_material` 的查看/下载统一走权限确认
  `GET /api/image-sharing/access-check/{material_id}?team=...`，
  相邻项目即使查到 FIL-331 编号，没有本区域有效授权也一律拒绝。
- **领用单才是签用资格**：地质调查通过 `image_requisition` 领用材料。
  提交时逐区域核验授权，已失格区域（如被撤回的乙区）记入「剔除区域」，
  不得记作本次采用；独立有效的区域（甲区）可继续办理。
- **原图时段先到先得**：`image_slot` 中班次+区域唯一，原图签用必须先占用时段，
  占用即固化「占用小组、开始时间、关联领用单」；低清副本/预览图无需时段。
- **签用留痕**：确认签用时固化实际采用范围、原授权编号、影像版本与材料快照，
  可经 `GET /api/image-requisition/adoption` 回查。
- **可取材料对比**：`GET /api/image-sharing/availability/{sortie}?team=...`
  逐片段返回授权/时段/可取用状态，用于区分旧工作副本与当前可签材料。

前端在「影像共享与领用」页（`/image-sharing`）集中上述三个查询，
四个业务模块仍可在各自工作台登记与执行动作。

端到端场景验证（需先启动后端）：

```bash
python3 scripts/e2e_image_requisition.py   # 主场景：56 项断言
python3 scripts/e2e_edge_cases.py          # 边界场景：15 项断言（需全新数据库）
```

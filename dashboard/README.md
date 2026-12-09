# Energy Atlas Dashboard

FastAPI 提供只读 API，并在同一地址托管现有深蓝前端。价格数据来自项目的
PostgreSQL，复用 `database.query_data.list_series()`、`query_prices()` 和
`energy.v_monthly_prices`。全球油气田与天然气管道使用随项目提供的静态
GeoJSON，由前端直接读取；网页不运行采集、入库或数据库管理命令。

## 启动

所有命令从**项目根目录**运行。老师首次本地复现分三步：

1. 准备已安装、正在运行的 PostgreSQL，以及可创建 `energy` schema 和表的
   数据库账号。在根目录按 `.env.example` 配置 `.env` 中的 `DB_HOST`、
   `DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD`。保留已有配置；密码仅由
   后端读取，不放入前端或 Git。程序不负责安装 PostgreSQL 或创建账号与数据库。
2. 使用 Python 3.10 或以上，创建并激活虚拟环境，再安装根目录依赖：

   ```bash
   python -m pip install -r requirements.txt
   ```

3. 首次采集、入库并启动网页：

   ```bash
   .venv/bin/python run_dashboard.py --prepare-data
   ```

已有价格数据库时，运行 `.venv/bin/python run_dashboard.py` 即可启动并打开网页。
普通启动只读取现有数据，不会重新采集。仓库已包含整理后的
地图 GeoJSON，老师下载项目后无需重新采集地图。具体环境与数据库配置示例见
[根目录复现说明](../README.md#7-reproducing-the-project)。首次采集需要联网，
之后网页读取本地 PostgreSQL，无需在每次打开时重新下载来源数据。

打开 <http://127.0.0.1:8000>；接口文档在 <http://127.0.0.1:8000/docs>。
项目使用 Ubuntu/WSL 的 `.venv`。如果浏览器没有自动打开，手动访问上面的本地地址即可。
启动入口首次发现依赖缺失时，会将根目录依赖安装到项目虚拟环境中。
终端保持运行，按 Ctrl+C 停止网页服务。

尚未配置、数据库尚未初始化或没有观测时，网页显示等待状态。
完成入库后，在页面点击“重试”或刷新页面即可。
如果修改了 `.env`，需要停止并重新启动服务。
后续更新继续使用 `update_project.py`，API 不缓存旧价格。

## 文件

| 文件 | 作用 |
| --- | --- |
| `backend/app.py` | 接口路由、参数验证、数据库状态和前端托管 |
| `backend/repository.py` | 复用查询层，补充真实覆盖范围和来源元数据 |
| `backend/prices.py` | 月份对齐、缺月处理、原价／美元价／指数输出 |
| `frontend/index.html` | 页面结构：入口、地图、比较、项目说明 |
| `frontend/styles.css` | 颜色、排版和响应式布局 |
| `frontend/app.js` | 国家选择、价格筛选、API 请求与绘图 |
| `frontend/map.js` | Natural Earth 国家边界的展示路径 |
| `frontend/infrastructure.js` | 读取静态 GeoJSON，在同一投影下绘制背景 |
| `frontend/assets/infrastructure/` | 随项目提供的油气田、管道 GeoJSON 与来源记录 |
| `requirements.txt` | 运行 dashboard 所需依赖 |
| `../run_dashboard.py` | 使用 Ubuntu 环境启动服务并打开网页；显式选项可先采集数据 |

## 与项目其他目录的关系

`collect/US/`、`FR/`、`JP/`、`NZ/`、`CL/` 同时包含 `collect_*.py`
和 `process_*.py`：前者下载原始快照，后者整理出月度记录。
无需另建根目录 `process/`，也无需在 dashboard 内复制采集代码。

```text
价格：官方来源 → collect_* → data/raw → process_* → database/load_data.py
                                                        ↓
                                                   PostgreSQL
                                                        ↓
                                           database/query_data.py
                                                        ↓
                                           dashboard/backend → API
                                                        ↓
                                              dashboard/frontend

地图：随项目提供的 frontend/assets/infrastructure
            → frontend/infrastructure.js → 网页
```

`reproduce.py` 完成价格和汇率入库。已有国家价格模块继续
复用：价格处理器返回 Python 记录，通过 `prepared_data.json` 交接，不要求
先导出 CSV。地图使用已提供的 `fields.geojson`、`pipelines.geojson` 和
`sources.json`，直接供前端读取，不进入数据库或 `reproduce.py` 流程。
`update_project.py` 负责后续新月份及汇率更新，直接调用入库函数。
`database/` 管理连接、表、视图、写入和通用查询；dashboard 只负责查询和展示。
启动 dashboard 不会运行上述采集或更新程序，也不会安装定时任务。

## 全球静态地理图层

油气田和天然气管道默认直接显示，没有图层开关。它们独立于五国价格覆盖，
使用制作网页时可用的固定数据版本，不随价格月份改变，地图仍可缩放。
这些 GeoJSON 保存在 `dashboard/frontend/assets/infrastructure/`，不入数据库，
也不设置自动更新流程。

- `fields.geojson`：优先使用公开油气田轮廓，只有坐标的用固定大小位置点；
  不根据产量推算面积。点和轮廓按来源标识去重。
- `pipelines.geojson`：全球在运营管道，仅保留中等及以上路线精度，
  排除来源标记的 AI 路线。
- `sources.json`：原始地址、固定版本、下载时间、校验值、筛选与简化说明。

地理数据来自 Global Energy Monitor 的官方地图快照，按 CC BY 4.0 署名；
不是全球设施普查，也不是所有设施在同一天完成核验的记录。
来源、固定版本、校验值和已有处理方法保存在同目录的 `sources.json`；
网页“来源说明”提供发布机构链接。

本项目交付固定的已处理地图文件，老师无需重新下载或重建地图，也无需
安装地图处理软件包。保留上述三个文件即可显示同一版基础设施图层。
`update_project.py` 只更新价格和汇率，地图继续使用随项目提供的版本。

GitHub 应包含 `dashboard/`（包括整理后的 GeoJSON）、`collect/`、`database/`、
根目录脚本和依赖。
`.env`、`.venv`、`data/` 和本地数据库不提交；`.env.example` 说明连接参数，
老师运行价格复现入口生成自己的价格下载文件和数据库，地图使用仓库中的文件。

## API

| GET 接口 | 内容 |
| --- | --- |
| `/api/status` | 是否已配置、连接／初始化／入库状态、实际观测覆盖 |
| `/api/catalog` | 有观测的国家、产品和完整序列目录；各序列来源、口径、起止月 |
| `/api/countries/FR` | 法国序列；也支持地图 ISO3，例如 `FRA` |
| `/api/prices` | 按序列、时间和显示方式返回对齐后的月度数组 |

价格查询示例（序列 ID 以实际 catalog 为准）：

```text
/api/prices?series_ids=US_crude_oil_WTI_spot&start_month=2021-01&end_month=2025-12&mode=index&base_month=2021-01
```

多条序列重复传入 `series_ids`。`mode` 为 `native`、`usd` 或 `index`。
返回 `months` 和每条序列等长的 `values`；缺失月份为 `null`。
未知序列返回 404，月份／显示方式不合法返回 422，数据库不可用返回 503。
`/api/status` 本身返回 200，并用 `ready` 和 `status` 表达数据库状态。

## 显示口径

- **原价**：直接使用 `value`，保留币种、单位和原始等级；不同单位分别绘图。
- **美元价**：使用视图的 `value_usd_standard_unit`，同时统一币种和单位。
  缺少汇率或换算因子时留空。天然气的 MMBtu 与质量口径的 kg 仍分别绘图。
- **指数**：原币原单位价格 ÷ 固定基月原价 × 100。基月可在时间窗口外；
  缺少基价或基价为零时不生成指数，返回说明。
- **同月比较**：只使用选定月份，不拿别的月份替代缺值。
- **新西兰原油参考**：Dubai 序列保留 `country_code=null`、`market_scope=benchmark`，
  通过 `reference_for=["NZ"]` 关联到新西兰详情，不改写其数据库归属。
  [RBNZ 官方说明](https://www.rbnz.govt.nz/monetary-policy/monetary-policy-statement/monetary-policy-statements/2026/sep-0209/monetary-policy-statement-september-2026/web-version)
  将 Dubai crude 认定为与新西兰最相关的原油基准；价格数值来源仍由 catalog 单独列明。
- **智利 LNG**：沿用项目视图的 52.54 MMBtu/tonne 参考假设，并返回换算说明。

## 当前验证范围

2026-12-08 的本地验证使用已有五国数据库：38 条价格序列、
2,570 条价格观测、287 条汇率记录。17 个 processor 离线重放得到相同
序列与观测数量；这些数量是验证时的快照，不是应用要求的固定数量。
本次地图调整复用该价格库，没有再次完整在线采集五国价格。

API 的原始价格、美元标准单位价格和固定基期指数已逐项对照 PostgreSQL，
7,707 个有效数值一致，387 个缺月／缺基价位置返回空值。
各序列按自己的实际月份显示；美元换算不填补来源缺失月份。
核验结果在本地 `data/validation/live-api-report.json`，数据库来源核验在
`data/validation/existing-database-report.json`。这两个文件只含统计和核验信息。

浏览器已确认五国高亮、点击国家后读取真实价格、NZ Dubai 参考价与来源、
原价按单位分图、美元价统一单位、指数走势和同月条形图。
条形图默认选择已选序列的最后共同有效月；手动选择缺月仍明确显示缺失。
15 条汽油序列同时显示时，各自使用不同的颜色／线型组合。

这一版为本地服务。现有 ChatGPT Site 仍为独立的静态原型；
本机 PostgreSQL 尚未通过这个版本发布到公网。

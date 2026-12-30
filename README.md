# Nexus Admin Backend · 后端

电商中台后端服务，基于 FastAPI 实现，为前端提供认证、商品、交易、物流、支付、退款、会员、营销、系统管理等全套业务接口。当前采用**内存工作集 + 数据库集合快照**：配置 `DATABASE_URL` 后持久化到 PostgreSQL 或 SQLite，显式开发模式未配置数据库时仅使用内存。当前仅支持单进程、单实例。

## 技术栈

| 类别 | 选型 |
|------|------|
| Web 框架 | FastAPI + Uvicorn |
| 认证 | PyJWT（HS256）+ bcrypt |
| 数据存储 | 内存工作集（`app/common/db/`）+ SQLAlchemy 集合快照持久化 |
| 接口风格 | RESTful，统一响应体 `{ code, success, data, message }` |

## 业务板块与接口

### 认证与权限
| 模块 | 路由前缀 | 说明 |
|------|----------|------|
| 认证 | `/api/auth` | 登录、登出、获取当前用户信息、刷新 Token |
| 用户 | `/api/users` | 后台用户 CRUD（返回时剔除密码） |
| 角色 | `/api/system/roles` | 角色 CRUD，支持 L1–L5 等级、`dataScope` 数据范围、`permissions` 权限集合、状态启停 |
| 权限 | `/api/system/permissions` | 权限码 CRUD（菜单/按钮类型） |
| 字典 | `/api/system/dicts` | 系统字典与字典项 |
| 部门 | `/api/system/departments` | 部门树与平铺列表 |
| 菜单 | `/api/system/menus` | 菜单树与平铺列表 |
| 系统设置 | `/api/settings` | 站点、交易、通知、安全等参数读取与保存 |

### 经营分析
| 模块 | 路由前缀 | 说明 |
|------|----------|------|
| 工作台 | `/api/dashboard` | `overview` 经营概览、`trends` 交易趋势、`order-status` 订单状态分布、`payment-channels` 支付渠道分布、`todos` 运营待办、`recent-orders` 最新订单、`stock-alerts` 库存预警、`ranking` 热销商品/高价值会员排行、`pie` 访问来源 |

### 交易中心
| 模块 | 路由前缀 | 说明 |
|------|----------|------|
| 订单 | `/api/orders` | 列表、详情（附物流与退款单）、创建、编辑、删除、`GET /stats` 统计、`POST /{id}/transition` 状态流转 |
| 物流 | `/api/logistics` | 列表、详情（附关联订单）、统计、快递公司、补录运单、`POST /{id}/transition` 状态流转 |
| 支付 | `/api/payments` | 列表、详情（附关联订单）、统计（含渠道汇总）、创建、`POST /{id}/transition` 状态流转 |
| 退款售后 | `/api/refunds` | 列表、详情（附关联订单）、统计、创建退款申请、`POST /{id}/transition` 状态流转 |

### 商品、会员与营销
| 模块 | 路由前缀 | 说明 |
|------|----------|------|
| 商品 | `/api/products` | 商品列表/详情/CRUD、`/stats`、`/{id}/transition` 上下架、`/{id}/stock` 库存调整；分类 `/categories` CRUD |
| 会员 | `/api/members` | 会员列表（关键词/等级/状态/来源筛选、排序）、统计、详情（附最近订单）、CRUD、`/{id}/level` 调级、`/{id}/points` 积分调整 |
| 会员等级 | `/api/member-levels` | 等级列表（含会员数）、CRUD（有会员的等级禁止删除） |
| 优惠券 | `/api/coupons` | 列表、统计、详情、CRUD、`POST /{id}/transition` 状态流转 |
| 营销活动 | `/api/promotions` | 列表、统计、详情、CRUD、`POST /{id}/transition` 状态流转 |

### 内容与审计
| 模块 | 路由前缀 | 说明 |
|------|----------|------|
| 内容文章 | `/api/articles` | 文章 CRUD、状态管理 |
| 文件管理 | `/api/files` | 多文件上传（multipart 字段名 `files`）、列表、下载、单文件重命名、批量重命名（`prefix` 前缀编号 / `replace` 查找替换）、删除；文件内容保存在 `UPLOAD_DIR`（默认 `fast-backend/uploads`，磁盘与元数据同步重命名） |
| 邮件通知 | `/api/emails` | 模拟发送（`POST /send`，支持多收件人与附件，每个收件人生成一条记录）、记录列表/详情、删除；不接真实 SMTP |
| 客户 CRM | `/api/customers` | 客户 CRUD（会员数据共用 `db.customers`） |
| 日志 | `/api/logs` | 操作日志/登录日志查询与清空 |
| 健康检查 | `/api/health` | 服务状态、时间与运行时长 |

## 核心状态机与跨模块联动

### 订单状态机（`app/modules/orders/router.py`）
| 当前状态 | 动作 action | 目标状态 | 联动副作用 |
|----------|-------------|----------|------------|
| `pending` 待付款 | `pay` | `paid` 待发货 | 更新支付流水为成功、写入支付时间与订单时间线 |
| `pending` | `cancel` | `cancelled` 已取消 | 关闭支付流水、记录取消时间 |
| `paid` | `ship` | `shipped` 已发货 | 生成物流运单（初始 `pending_pickup`）、记录物流公司与运单号 |
| `paid` / `shipped` / `completed` | `refund` | `refunding` 退款中 | 创建退款单（`pending_review`），记录 `refundFrom` 原状态 |
| `shipped` | `confirm` | `completed` 已完成 | 将关联运单更新为 `signed` 并追加签收轨迹 |

### 物流状态机（`app/modules/logistics/router.py`）
| 当前状态 | 动作 | 目标状态 |
|----------|------|----------|
| `pending_pickup` 待揽收 | `pickup` | `picked_up` 已揽收 |
| `picked_up` | `transit` | `in_transit` 运输中 |
| `in_transit` | `deliver` | `delivering` 派送中 |
| `delivering` | `sign` | `signed` 已签收 |
| `pending_pickup` / `picked_up` / `in_transit` / `delivering` | `exception` | `exception` 运输异常 |
| `exception` | `resume` / `sign` | `in_transit` / `signed` |

- 每次流转追加轨迹事件并写入订单时间线。
- `sign` 签收时，若关联订单仍为 `shipped`，自动将订单置为 `completed`。

### 支付状态机（`app/modules/payments/router.py`）
| 当前状态 | 动作 | 目标状态 | 联动副作用 |
|----------|------|----------|------------|
| `pending` 待支付 | `confirm` | `success` 支付成功 | 生成第三方交易号；若订单为 `pending` 则同步为 `paid`（仅允许待付款订单收款） |
| `pending` | `fail` | `failed` 支付失败 | 记录失败备注 |
| `pending` | `close` | `closed` 已关闭 | 关联待付款订单取消 |
| `failed` | `retry` | `pending` 待支付 | 重新发起支付（关联订单须仍为待付款） |
| `success` | `refund` | `refunded` 已退款 | 关联订单置为 `refunded`，复用或创建退款单并回退库存/会员权益/优惠券 |

- 订单取消时同步将待支付/失败的支付流水置为 `closed`，避免「订单已取消但支付成功」。
- 订单支付成功统一通过 `mark_order_paid` → `apply_order_benefits` 完成交易联动：扣减库存、累计销量、累计会员成长值/积分并自动升降级、核销优惠券；支付流水缺失时会自动补建成功流水。
- 新建订单会按商品库价格、会员等级折扣、优惠券门槛与满 99 包邮自动计算金额，并自动创建一条待支付流水。

### 退款状态机（`app/modules/refunds/router.py`）
| 当前状态 | 动作 | 目标状态 | 联动副作用 |
|----------|------|----------|------------|
| `pending_review` 待审核 | `approve` | `refunding` 退款中 | 记录审核人与审核时间 |
| `pending_review` | `reject` | `rejected` 已拒绝 | 记录拒绝原因，订单从 `refundFrom` 恢复原状态 |
| `pending_review` | `cancel` | `cancelled` 已撤销 | 订单恢复原状态 |
| `refunding` | `complete` | `refunded` 已退款 | 订单与支付流水置为 `refunded`，回补库存/扣减销量、回退会员成长值与积分并重算等级、退回已核销优惠券，追加联动时间线 |

### 优惠券 / 营销活动状态机
```
draft 草稿 ──publish──► active 进行中 ──pause──► paused 已暂停 ──resume──► active
active / paused ──end──► ended 已结束
```
- 进行中的优惠券/活动禁止删除。

### 角色权限与等级
- 角色字段：`level`（1–5）、`levelName`、`dataScope`（`all` / `department` / `self` / `custom`）、`permissions`（权限码数组）、`status`。
- 登录时 `get_user_permissions(role)` 从 `db.roles` 读取权限集合；`admin` 拥有全部权限码。
- 内置角色：`admin` 超级管理员、`ops_manager` 运营主管、`auditor` 审计员、`editor` 运营编辑、`support` 客服专员、`viewer` 查看者、`partner` 外部协作者。
- 接口权限守卫 `app/common/permission_guard.py`：按「请求方法 + 资源路径」推导读写权限码（如 `GET /api/orders` → `order:read`，`POST /api/orders` → `order:write`，`POST /api/members/:id/level` → `member:level`），非 `admin` 角色权限不足时返回 `code=403`。
- 所有状态流转与关键写操作通过 `add_operation_log()` 记录到操作日志，便于审计。

## 目录结构

```
fast-backend/
├── run.py                      # 启动入口（uvicorn，默认 3001 端口，自动加载 .env）
├── init_db.py                  # 数据库初始化/重置工具（--reset / --check）
├── .env.example                # 环境变量示例（DATABASE_URL 等）
├── requirements.txt / requirements-dev.txt
├── tests/                      # pytest 冒烟测试（API 基础 + 文件/邮件批量操作）
└── app/
    ├── main.py                 # FastAPI 实例、CORS、异常处理、路由注册、权限守卫、持久化中间件、健康检查
    ├── common/
    │   ├── db/                 # 业务数据种子包，按业务模块拆分数据定义
    │   │   ├── __init__.py     # Database 单例与各集合装配
    │   │   ├── orders.py / payments.py / shipments.py / refunds.py
    │   │   ├── products.py / product_categories.py / customers.py / member_levels.py
    │   │   ├── coupons.py / promotions.py / roles.py / permissions.py
    │   │   └── users.py / menus.py / dicts.py / departments.py / logs.py / articles.py / files.py / emails.py / settings.py / helpers.py
    │   ├── persistence.py      # Neon PostgreSQL / SQLite 持久化层（启动加载、种子写入、写请求增量同步）
    │   ├── business.py         # 跨模块联动：订单时间线、支付同步、退款创建/完成/恢复、库存/会员/优惠券联动
    │   ├── permission_guard.py # 接口读写权限码校验中间件逻辑
    │   ├── deps.py             # Bearer Token 认证依赖 AuthError
    │   └── utils.py            # JWT、权限、分页、树构建、统一响应、操作日志写入
    └── modules/
        ├── auth/               # 登录/登出/用户信息/刷新
        ├── users/              # 后台账号
        ├── roles/              # 角色分级与权限
        ├── permissions/        # 权限码
        ├── dicts/              # 字典
        ├── departments/        # 部门
        ├── menus/              # 菜单
        ├── settings/           # 系统设置
        ├── dashboard/          # 工作台聚合数据
        ├── orders/             # 订单与状态流转
        ├── logistics/          # 物流运单与轨迹
        ├── payments/           # 支付流水与流转
        ├── refunds/            # 退款售后与审核
        ├── products/           # 商品与分类
        ├── members/            # 会员
        ├── member_levels/      # 会员等级
        ├── coupons/            # 优惠券
        ├── promotions/         # 营销活动
        ├── articles/           # 内容文章
        ├── files/              # 文件上传/下载/重命名（磁盘存储 + 元数据）
        ├── emails/             # 邮件模拟发送记录
        ├── customers/          # 客户 CRM
        └── logs/               # 操作/登录日志
```

## 统一约定

- **认证**：除登录、刷新、健康检查外，接口均通过 `Depends(auth_required)` 校验 `Authorization: Bearer <token>`。
- **Token**：JWT HS256，有效期 2 小时；refreshToken 有效期 7 天，刷新时轮换。
- **响应格式**：`{ code: 200, success: true, data, message }`；既有业务错误和认证错误保持 HTTP 200 + 业务码。输入校验使用 HTTP 422；请求过大使用 413；持久化失败返回 503 并撤销内存与可补偿的文件操作。
- **分页**：查询参数 `current`、`pageSize` 必须为正整数，每页最多 200，返回 `{ list, total, current, pageSize }`；名称等字符串支持模糊筛选，`status/role/ext` 使用精确匹配。
- **操作日志**：`add_operation_log()` 写入 `db.operation_logs`，记录操作人、模块、动作、详情与时间。
- **数据存储**：配置 `DATABASE_URL` 后使用 Neon PostgreSQL 持久化（表 `app_state(collection, payload JSONB, updated_at)`：启动时加载到内存集合，写请求完成后仅增量写回发生变化的集合）；未配置 `DATABASE_URL` 时自动退回纯内存模式（重启重置为种子数据）。

## Neon 数据库接入

后端已内置 Neon（PostgreSQL）持久化支持，接口与前端无需改动：

1. 在 Neon 控制台 **Connect** 页面复制连接串（也可使用 Neon CLI 的 `neon init` / `neon deploy` 初始化项目后获取）。已登录并 link 项目后，也可在 `fast-backend` 目录执行 `neon connection-string production --pooled` 直接获取连接池连接串。
2. 在 `fast-backend` 目录创建 `.env`（可复制 `.env.example`）：
   ```bash
   cp -n .env.example .env
   # 编辑 .env，填入 DATABASE_URL
   ```
   Serverless 后端建议使用带 `-pooler` 的连接池连接串。
3. 安装依赖（新增 `sqlalchemy`、`psycopg[binary]`、`python-dotenv`）：
   ```bash
   .venv/bin/pip install -r requirements.txt
   ```
4. 初始化数据库（首次启动服务也会自动建表并写入种子数据；此命令可选）：
   ```bash
   .venv/bin/python init_db.py          # 建表 + 空库写入种子数据
   .venv/bin/python init_db.py --reset  # 清空并重新写入演示种子数据
   .venv/bin/python init_db.py --check  # 检查连接与各集合文档数
   ```
5. 启动服务，日志出现 `[persistence] 数据库已连接：...` 即生效；重启后数据保留。
6. 部署平台（Vercel / Render / Railway 等）只需在环境变量中配置 `DATABASE_URL`，构建时安装 `requirements.txt` 即可。

> 说明：持久化采用「内存工作集 + 写请求后增量快照写回 `app_state` JSONB」模式，适合当前中小规模后台与免费 Neon 实例；请保持单个后端实例运行以获得一致的数据写入。数据量或并发增大后可再平滑替换为按表拆分的关系模型。

## 本地运行

```bash
cd fast-backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp -n .env.example .env     # 配置 DATABASE_URL 后可启用 Neon 持久化；不配置则使用内存模式
APP_ENV=development .venv/bin/python run.py
# 默认 http://localhost:3001，健康检查 GET /api/health
# 可选环境变量：DATABASE_URL、PORT（默认 3001）、RELOAD=1（热重载）、CORS_ORIGIN（默认 http://localhost:3000）、JWT_SECRET
# 本地无 Neon 时可用 SQLite 验证持久化：DATABASE_URL=sqlite:////tmp/nexus_admin.db .venv/bin/python run.py
```

演示账号：`admin / admin`（超级管理员）、`editor01 / 123456`、`viewer01 / 123456`。

## 冒烟测试

- `tests/test_api_smoke.py`：通过 HTTP 校验健康检查、登录返回 token 与用户信息、未登录访问受保护接口返回业务码 401。
- `tests/test_batch_automation.py`：调用上述脚本验证批量上传、重命名、全量附件/逐文件发送邮件全流程。
- `tests/test_resource_smoke.py`：自动化批量操作验证——上传两个真实文件、批量前缀编号重命名、批量查找替换、单文件重命名、下载校验内容；批量发送带附件的模拟邮件并检索验证，结束后自动清理测试数据。

```bash
.venv/bin/pip install -r requirements-dev.txt
# 需先启动本地后端（默认 http://localhost:3001）
.venv/bin/pytest tests
# 针对已部署后端执行
SMOKE_BASE_URL=https://fast-backend-qy21.onrender.com .venv/bin/pytest tests
# 可选：SMOKE_USERNAME / SMOKE_PASSWORD 覆盖默认账号 admin / admin
```

## 批量上传并自动发送邮件脚本

`scripts/batch_upload_email.py` 用 Python 串联完整自动化流程：登录后端 → 批量上传目录下文件 →（可选）前缀编号批量重命名 → 发送邮件（模拟发送，附件为已上传文件）。

```bash
.venv/bin/pip install -r requirements-dev.txt   # 脚本依赖 httpx（已包含在测试依赖中）
# 上传 reports 目录下全部文件，按 report_01.pdf 规则重命名后，作为附件发给两个收件人
.venv/bin/python scripts/batch_upload_email.py \
  --dir ./reports --to a@example.com,b@example.com \
  --subject "月度报表" --content "附件为本月报表，请查收。" \
  --prefix "report_"
# 每个文件单独发一封邮件（主题自动追加文件名）
.venv/bin/python scripts/batch_upload_email.py --dir ./reports --to a@example.com --per-file
# 指定线上后端、只看 JSON 结果
.venv/bin/python scripts/batch_upload_email.py --dir ./reports --to a@example.com \
  --base-url https://fast-backend-qy21.onrender.com --json
```

可选参数：`--dir` 可一次传多个目录（如 `--dir ./a ./b`）、`--recursive`（递归子目录）、`--ext txt,pdf`（按扩展名过滤）、`--start/--padding`（重命名序号）、`--username/--password`、`--timeout`。脚本会收集目录下全部文件，上传按每批 20 个文件分片提交，重命名与发邮件均一次性批量调用。

## 新增模块指引

1. 在 `app/modules/<module>/` 下创建 `__init__.py` 与 `router.py`，定义 `router = APIRouter()`。
2. 如需新数据结构，在 `app/common/db/` 对应模块中定义种子数据，并加入 `app/common/db/__init__.py` 与 `app/common/persistence.py` 的 `COLLECTIONS` 列表。
3. 在 `app/main.py` 中 `include_router(xxx_router, prefix="/api/xxx", tags=["xxx"])`。
4. 需要跨模块联动时复用 `app/common/business.py` 中的时间线、支付与退款辅助函数，并调用 `add_operation_log()` 记录审计日志。
5. 接口沿用 `success()` / `fail()` 统一响应，写操作返回明确的中文 `message`。

## 可靠性与资源分析改造

- 启动默认按生产模式检查：`JWT_SECRET` 至少 32 字节且不能是默认值，必须配置数据库；本地明确设置 `APP_ENV=development` 可使用随机进程密钥及内存模式。开发随机密钥重启后失效，生产请使用稳定的独立密钥。不要覆盖已有 `.env`。
- JWT 检查实时用户存在、启用状态与会话版本。刷新令牌校验期限并单次轮换；登出、删除账号、禁用、修改身份或密码会撤销会话。会话版本写入数据库，refresh 记录仍在内存，服务重启需重新登录。
- 当前只支持单进程、单实例；`WEB_CONCURRENCY` 必须为 1，也不要在启动命令追加多个 workers。请求体在数据锁外有界接收，超时返回 408；普通请求最大 1MB；上传每请求最多 20 文件、单文件 20MB、完整 multipart 最大 100MB。
- 文件/邮件参数有长度和数量限制。邮件继续模拟发送；详情的 `attachmentAvailability` 区分 `available/deleted/missing`，保留发送时附件快照。发送可携带 `Idempotency-Key`，同用户同键同内容重放原响应，内容不同返回 409；没有键则允许再次发送。幂等登记随数据库保存。
- 写请求在数据库事务提交后才成功返回；可捕获失败时回滚内存、上传、改名与删除。文件补偿不覆盖强杀/断电场景；删除成功后残留备份清理失败会记日志，不回滚已提交的数据。
- `UPLOAD_DIR` 必须部署到真正的持久磁盘，默认本地目录不具备云持久化保证，Render 临时磁盘可能在重启/部署后丢失文件。数据库只保存元数据。对象存储和关系型业务表迁移尚未接入。
- `GET /api/health` 是存活检查；`GET /api/health/ready` 检查数据库及上传目录可写，失败返回 503。自定义请求日志记录 requestId、路径、HTTP/业务状态、耗时，不记录查询串或请求正文；响应带 `X-Request-ID`。业务日志默认保留 5000 条，可用 `LOG_RETENTION_LIMIT` 调整。
- `GET /api/resource-analytics?days=7|30|90` 返回文件大小/类型、每日上传与模拟邮件数量、收件人排名、缺失文件与附件、无效日期。需要同时具有 `file:read` 和 `email:read`，admin 放行。按当前保留记录创建日期统计，删除记录不计入历史累计；未采集任务耗时/成功率，不提供虚构指标。简单汇总使用 Python 标准库，原 Pandas/Matplotlib 离线脚本保留为可选工具。
- `PUT /api/users/{id}/password` 是显式密码重置接口，需要管理员或用户写权限，重置后撤销会话；普通用户更新不允许注入 `id/password/sessionVersion` 等字段。新用户初始密码仍为演示用 `123456`，真实部署前应修改演示账号密码。

### 备份与本地恢复演练

```bash
.venv/bin/python scripts/backup_db.py backup /absolute/private/backup.json
# 恢复会覆盖集合；先停止服务并保留当前备份，然后明确确认
.venv/bin/python scripts/backup_db.py restore /absolute/private/backup.json --confirm-restore
.venv/bin/python -m pytest tests/unit tests/test_analytics.py -q
```

备份含敏感业务数据，以 0600 权限独占创建，已有文件不会覆盖；恢复验证格式、集合完整性和 SHA-256 校验和。此工具只备份数据库，上传目录需单独备份并一起恢复；本次恢复测试仅使用临时 SQLite，不操作线上数据库。

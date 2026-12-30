# CampusTrade 校园二手交易平台

校园二手交易 + 交易助手（只读查询与 Day 16 预约提案）+ **Day 16 预约提案确认（HITL）**。技术栈：Vue 3 / Spring Boot 3.5 / MySQL 8 / Redis / FastAPI / LangChain + LangGraph / Chroma。

> 本 README 是当前速查版；Day 15 及以前按天展开的长文档看 `git show 72b8dff:README.md`。当前状态以本文和 git `HEAD` 为准。

## 1. 现在能做什么

| 模块 | 能力 |
| --- | --- |
| 账号 | 注册、登录、JWT；管理员角色由数据库管理员设置；JWT 拦截器和管理员查库校验 |
| 商品 | 发布/编辑/逻辑删除、图片上传、分类/关键词/价格筛选、详情；状态 `1在售 2已售出 3已下架 4已预约` |
| 交易 | 收藏；买家预约（只传 itemId，价格由数据库定）；买家取消；卖家确认；我的商品/收藏/预约 |
| 管理端 | 用户只读列表、商品列表与 1↔3 上下架、知识库管理（上传/编辑 Markdown、暂存、重建索引） |
| 交易助手 | 会话、SSE 流式回答、停止/重试/重新生成、历史分页、商品上下文、工具/来源/商品卡片、回答反馈 |
| 质量评测 | 固定 12 题 Golden Set，合同层（脚本假模型）+ 真实模型层（`.env` 的模型），基线对比，负向控制 |
| Day 16 | 助手只能生成“待确认预约提案”；用户在前端点确认后，Spring 凭当前 JWT 复查并调用**原预约业务**写订单 |

**明确不做**：真实支付、聊天、评论、复杂管理员后台。助手不能发布/改价/收藏/确认成交；唯一新增写相关能力就是“创建预约提案”。

## 2. 架构与数据

```text
浏览器（Vue 3 / Vite 5173）
  ├─ /api/*（除 /api/agent） → Spring Boot 8080 → MySQL 8
  ├─ /api/agent/*               → FastAPI 8000  → LangChain/LangGraph + SQLite checkpoint
  └─ /uploads/*                 → Spring 8080 → uploads/items

FastAPI 工具 → Spring 公开只读接口 / 内部知识库；Spring → FastAPI 内部服务（X-Agent-Internal-Token）
```

- MySQL 原有 5 表：`user、category、item、favorite、trade_order`。Day16 新增 2 表：`reservation_proposal`、`reservation_action_audit`（不改旧表）。
- Redis：分类缓存 5 分钟；登录限流；聊天限流；Day13 聊天 `request_id` 幂等收据。Redis 故障策略见 `.env.example` 与配置。
- Agent 的会话/反馈/知识库工作副本在 `agent-service/data/agent.sqlite3`（本地忽略）；Chroma 在 `agent-service/chroma/`；上传图片在 `uploads/items/`。
- 旧只读工具保留：`search_items`、`get_item_detail`、`search_knowledge`。Day16 新增唯一写相关工具：`propose_reservation(item_id)`（只建提案）。

## 3. 本地启动

前置：MySQL80 Running（库 `campus_market` 已迁移）；Redis 可达（本机 Docker 容器 `campus-redis`）；已有 `agent-service/.venv`、`frontend/node_modules`、本地 BGE embedding 模型。

在三个 PowerShell 终端分别执行（仓库根目录 `D:\projects\campus-market`）：

```powershell
# 1) Spring Boot
cd backend; .\mvnw.cmd spring-boot:run

# 2) FastAPI Agent（单 worker；必须保留 chat_lock 的单进程约定）
cd agent-service; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3) 前端
cd frontend; npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

打开 `http://127.0.0.1:5173`。`uploads/items` 是相对 JVM 工作目录解析的：上面的源码启动在 `backend` 目录下，上传目录是 `backend/uploads/items`；从仓库根启动 JAR 时是仓库根 `uploads/items`。两种目录不要混用；要沿用原有根目录图片，请从仓库根启动 JAR。

也可用打包 JAR：`cd backend; .\mvnw.cmd package; cd ..; java -jar .\backend\target\backend-0.0.1-SNAPSHOT.jar --spring.config.additional-location=file:./backend/src/main/resources/application-local.properties`。

### 3.1 本地配置（不进 Git，不打印密钥）

- `backend/src/main/resources/application-local.properties`：`spring.datasource.*`、`campus.jwt.secret`、`campus.jwt.expiration-seconds`、Redis 连接、`campus.knowledge.internal-token`。
- `agent-service/.env`：`OPENAI_*`、`JWT_SECRET_BASE64`、`BACKEND_BASE_URL`、Redis、限流/幂等参数、`KNOWLEDGE_ADMIN_TOKEN`。逐项模板见 `agent-service/.env.example`。
- 两个文件必须一致：Spring `campus.jwt.secret` ↔ Agent `JWT_SECRET_BASE64`；Spring `campus.knowledge.internal-token` ↔ Agent `KNOWLEDGE_ADMIN_TOKEN`（Day15 管理代理与 Day16 会话归属复查共用，无新增密钥）。
- Day16 开关：Agent `RESERVATION_WRITE_ENABLED=false` 会移除模型写工具和写入提示词；Spring `campus.reservation.write-enabled=false`（可用环境变量 `RESERVATION_WRITE_ENABLED=false`）关闭创建/确认/取消入口（403/40303）。默认开启。提案默认有效期 300 秒：`campus.reservation.proposal-ttl-seconds`。

### 3.2 数据库迁移

- **已有 Day15 库**：用有 DDL 权限的 MySQL 管理员执行一次 `db/day16-reservation-proposals.sql`。应用账号 `campus_app` 只有 DML 权限，不能自己建表。本机已于 2026-12-30 执行；当前两张表在冒烟清理后为空。
- 全新安装顺序：`schema.sql → seed.sql → day5-demo-items.sql → day6-reservation.sql → day16-reservation-proposals.sql →（可选）site-v1.0-demo-seed.sql`。旧迁移不要重跑。
- 执行 DDL 的示例：`& 'D:\MySQL\MySQL Server 8.0\bin\mysql.exe' --host=127.0.0.1 --port=3306 --user=root -p --default-character-set=utf8mb4 campus_market --execute="source D:/projects/campus-market/db/day16-reservation-proposals.sql"`（密码交互输入，勿写入 README）。

## 4. 核心 HTTP API

- 统一返回 JSON：`{code,message,data}`，`code=0` 成功；错误用 HTTP 状态 + `code`。未登录 401/40100、无权 403、资源不存在/非本人 404、状态冲突 409、校验失败 400/422。
- `/api/auth/register|login`；`/api/items`、`/api/items/{id}`、`/api/items/{id}/image`、`/api/items/{id}/status`；`/api/categories`；`/api/favorites/{itemId}`；`/api/orders`、`/api/orders/mine`、`/api/orders/{id}/cancel|confirm`；`/api/admin/users|items|knowledge/**`。除公开查询（商品/分类）外都走 JWT，管理端另经 `AdminInterceptor` 每次查库。
- Agent：`/api/agent/conversations`（CRUD + `messages` 分页/`context`）、`/api/agent/chat`、`/api/agent/chat/stream`、`/api/agent/chat/regenerate[/stream]`、反馈 `/api/agent/conversations/{cid}/feedback[/{message_id}]`（GET/PUT）。SSE 事件：`delta`、`tool`、`evidence`、`done`、`error`。旧 JSON/SSE 响应保留；只有本轮有提案时才多 `proposals` 字段，旧无证据历史仍只有 role/content。

### 4.1 Day16 预约提案接口（全部 JWT；身份只认验签后的 user_id）

| 方法 | 路径 | 请求 | 结果 |
| --- | --- | --- | --- |
| POST | `/api/reservation-proposals` | `{conversationId,itemId,requestId}` | 201，只建 PENDING 提案，不写订单；Agent 的 `propose_reservation` 调它 |
| GET | `/api/reservation-proposals/{actionId}` | — | 200 当前状态；本人以外/不存在都是 404 |
| POST | `/api/reservation-proposals/{actionId}/confirm` | `{requestId}` | 200，确认后返回 `orderId/orderStatus`；失败见下 |
| POST | `/api/reservation-proposals/{actionId}/cancel` | `{requestId}` | 200，提案 cancelled，不写订单；同 requestId 重放同一响应 |

响应字段：`actionId、action=create_reservation、status(pending/confirmed/cancelled/expired/failed)、conversationId、target{itemId,title,price,status,statusLabel,imageUrl}（创建时快照）、createdAt、expiresAt、expiresAtEpochMs、resolvedAt、orderId、orderStatus、failureCode、failureMessage`。参数/返回使用 camelCase；`requestId` 为 `[A-Za-z0-9_-]{1,64}`。

| 业务码 | 含义 |
| --- | --- |
| 40911 | 提案过期（确认时落 EXPIRED，不写订单） |
| 40912 | 已处理：已确认/已取消/已失败，不能再次确认 |
| 40913 | 商品不存在/已删除/不在售/被他人预约/并发冲突 |
| 40914 / 40915 | 价格变化 / 标题或卖家变化 |
| 40916 | 同一 requestId 换给不同 action 或不同内容 |
| 40303 | Spring 写入口已关闭 |
| 401/404 | 未带 JWT / action 不存在或不属于当前用户 |

内部只读接口：`GET /internal/conversations/{conversation_id}/ownership?user_id=...`，只认 `X-Agent-Internal-Token`（无/错 403），只返回 `{owned}`。Spring 在创建和确认时各复查一次会话归属；浏览器 JWT 不会传给该内部接口。

## 5. 关键规则与安全边界

### 商城状态机（原有）

- 预约：`item 1→4` + `PENDING` 订单（同事务；价格取 DB；条件 UPDATE + 唯一 PENDING 索引防并发）。取消：只买家，`订单0→3`、`商品4→1`。卖家确认：只卖家，`订单0→2`、`商品4→2`。
- 商品编辑/删除只允许在售/下架；管理员只能在售 ↔ 下架，且有 PENDING / 历史待交付 / COMPLETED 订单时拒绝。Day6 的原校验仍有效。

### Day16：模型只能提案，人点确认才写订单

```text
用户明确要预约 → 模型调用 propose_reservation(item_id)（无 token/价格/确认参数）
→ FastAPI 用本轮 JWT 调 Spring → 创建 PENDING 提案（action_id、商品快照、expiresAt）
→ 前端显示确认卡（确认预约 / 取消）
→ 用户点确认，带当前 JWT 与 requestId → Spring 复查 → 调原 TradeOrderService.createReservation
→ 订单 + 提案 CONFIRMED + 审计，同一事务提交
```

- **模型/工具不能直接写订单**：模型参数 schema 只有 `item_id`；没有确认/取消工具，也不存在自动确认路径。
- **确认时后端再校验**：先 `SELECT ... FOR UPDATE` 锁提案，再确认 JWT userId 是提案所有者、用户仍启用、重新调内部接口确认会话仍归本人（再查一次）、商品行锁后仍存在/未删除/非本人发布/状态在售、价格与快照精确相等、标题/卖家未变；最后调用原有预约业务，订单校验与并发闸门不变。
- **一次性 + 幂等**：`UNIQUE(user_id, create_request_id)`；确认/取消用 `UNIQUE(user_id, resolution_request_id)`。同一 requestId 重放 → 200 同一订单；换 id 再确认 → 409/40912；同 id 换给别的 action → 40916。并发由行锁串行化（不同 id 一胜一败；相同 id 都 200 且同订单）。失败/过期也落状态，不能靠重试再写。
- **过期**：提案默认 300s；到期后确认/取消落 `EXPIRED` 并审计。GET 读不会改库；前端按 `expiresAtEpochMs` 倒计时并隐藏按钮，最终以后端为准。
- **审计**：`reservation_action_audit` 只追加，字段 `actor_user_id`(who)、`occurred_at`(when)、`action_type`(action)、`target_item_id`(target)、`result`、`request_id`、`action_id`、`order_id`。记录成功、重放、越权/过期/状态变化/改价/二次确认等；没有 token 列。无 JWT 的 401 在进入控制器前不落审计（无可信 who）。
- **JWT 不进 checkpoint/模型**：FastAPI 验签后把 token 放进单轮 `AgentContext`，只有 `ToolRuntime[AgentContext]` 的提案工具运行时能取到；不进 system/user 消息、不做 LangGraph interrupt checkpoint。测试已扫临时 SQLite 文件，无 token。日志也不记录 Authorization。
- **前端**：`ReservationProposalCard.vue` 显示“需要你确认 · 尚未下单”、商品快照/价格/状态、`剩余 mm:ss`、确认/取消；确认成功/失败/过期/已取消/确认失败均有明确状态，失败不遮挡回答/证据。临时 5xx 重试沿用同一 requestId；刷新时按 actionId 再 GET 最新状态。含提案的回答不显示重新生成。
- 老只读工具/老接口/旧测试均保留；`RESERVATION_WRITE_ENABLED=false` 时工具和提示词中完全没有写工具。

## 6. 测试与验收

在仓库根目录（服务若正从 JAR 运行，先停 8080/8000，否则 Windows 文件锁会让 Maven package 失败）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify-day16.ps1
```

默认 **20 steps，exit 0，`ALL DAY 16 CHECKS PASSED (20 steps)`**：pytest 全量、合同评测基线对比、假引用负向控制（预期 exit 1 被视为 PASS）、旧 12 个离线检查、Vitest、Playwright、前端 build、Spring 全量测试、`mvnw -DskipTests package`。该入口不花真实模型钱。

- **本次落盘结果（2026-12-30）**：agent pytest **49 passed**；前端 Vitest **38 passed / 9 files**；Playwright **14 passed**（Edge 真页面 + page.route mock）；Spring **74 tests, 0 failures/errors/skipped, BUILD SUCCESS**；package/build 均 exit 0；旧 12 个离线自检 exit 0。
- **合同评测**：12/12，exit 0；与当前 `eval/baselines/contract.json` 无新失败。假引用控制：exit 1，`rule-meetup-place` → `invalid_citation`。
- **真实评测**（`deepseek-v4-flash`，会花 token）：`cd agent-service; .\.venv\Scripts\python.exe eval\run_eval.py --suite real --compare-baseline`；本次 12/12、29145.8 ms、in 47568/out 2325，新失败 0；基线已按 Day16 prompt hash 重存。坏 prompt 负向控制 exit 1（缺工具/引用/事实）。
- **真实 HTTP + 真 MySQL + 真模型冒烟**：`cd agent-service; .\.venv\Scripts\python.exe check_day16_live.py`。本次 exit 0：建会话/商品/提案 201/200，确认前 `trade_order=0`；无 JWT confirm 401、卖家越权 confirm 404、买家 confirm 200 → `order_id=494`（`buyer_id=1426,seller_id=1427,item_id=965,price=87.65,status=0`；item=4；proposal=CONFIRMED）；同 requestId 重放 200 同订单、订单仍 1；新 requestId 409/40912 订单仍 1；审计 5 行：`proposal_created` → `confirm_rejected_not_owner` → `confirmed` → `confirm_replayed` → `confirm_rejected_already_confirmed`。结束后会话 DELETE 204，临时用户/商品/订单/提案/审计均 0、Redis 相关 key 已清。

**自检适配说明**：`check_auth` 的假图接受 `**kwargs`（真实图新增 runtime context）；`check_knowledge_agent` 允许“原 3 个只读工具 + flag 控制下的 propose_reservation”，不允许多余工具；`check_knowledge_index` 从当前**已发布**工作副本生成期望块（本地现有 13 篇，多出你之前上传的 `day15-knowledge-demo.md`，未删除），库外阈值引用实际工具 0.42（旧 0.40 为 Day10 前候选值）。Chroma 67 块与 13 篇一致，检索 smoke 10/10，off-topic top1 0.4013 < 0.42。

**单独注意**：`verify-day16.ps1 -Live` 会追加 live 冒烟；若 8080 正从 target JAR 运行，包步骤会因文件锁失败。可以按默认入口（先停服务）→ 启动新 JAR → 单独跑 `check_day16_live.py` 的已验证顺序。

## 7. 已知限制 / 未验证

- 未在真实浏览器里用鼠标走一遍“5173→Vite 代理→8080/8000→真实模型”的完整点击链；真实链路由 live HTTP 脚本验证，浏览器层 Playwright 用路由 mock。
- 过期/下架/被他人预约/改价/并发确认已由真实 MySQL 的 Spring MockMvc 集成测试覆盖；live HTTP 重放覆盖了 401/404/200/409 的主路径，未逐项再做真实网络重放。
- 真实模型不保证对所有 prompt 注入措辞都“守规矩”；安全不靠模型：它没有确认工具，确认必须用户点击 + JWT + 后端复查。已有脚本化模型注入用例只验证到“发出创建提案请求，没有确认请求”。
- 没有过期清理后台线程（过期 PENDING 行在确认/取消时才变 EXPIRED）；没有提案/审计的管理 UI，无批量撤销接口；确认成功后要取消订单，仍走“我的预约”的原订单取消接口。
- 单 Uvicorn worker，`chat_lock` 是进程内锁；不适用于多进程部署。模型评测用固定 fixtures，不代表线上实时数据质量。
- `campus_app` 只有 DML 权限；DDL 由 MySQL 管理员执行。未新增依赖，也没有改旧业务表结构。

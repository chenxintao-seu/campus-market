# CampusTrade 校园二手交易平台

校园二手交易平台，包含：Vue 3 商城、Spring Boot 预约业务、独立 FastAPI 交易助手、本地 RAG、Redis 缓存/限流/幂等、固定评测，以及 Day 16 的“确认后才写预约”的 HITL 流程。

> 这是 **覆盖 Day 1–16 的压缩版 README**。逐日展开的长文档保留在 git 历史：`git show 72b8dff:README.md`（Day 15 最后提交）。当前行为以本文和 `HEAD` 为准。
> 本地地址：前端 `http://127.0.0.1:5173`，Spring `http://127.0.0.1:8080`，Agent `http://127.0.0.1:8000`。README 不含真实密码、JWT 或密钥。

## 1. 全景：从商城到 HITL

- **Day 1–7 · 商城本体**：注册登录、JWT、管理员查库校验；分类/商品/图片、搜索、收藏、预约成交状态机、逻辑删除、并发保护。
- **Day 8–9 · 独立 Agent**：FastAPI + LangChain/LangGraph；JWT 身份、会话归属与持久化多轮、只读商品工具、历史接口、上下文裁剪。
- **Day 10 · 本地 RAG**：12 篇演示 Markdown → 切块 → 本地 bge 512 维向量 → Chroma → `search_knowledge`，答案带来源引用。
- **Day 11 · Vue 接入**：全局交易助手抽屉、商品详情页“问助手”、当前商品上下文、工具证据/来源/商品卡、历史恢复、安全 Markdown。
- **Day 12 · Redis 业务接入**：分类缓存、登录限流、chat 限流；各入口有明确的 fail-open/fail-closed 取舍。
- **Day 13 · 幂等与失败体验**：`request_id` 指纹、Redis 幂等收据、分类错误码/重试；pytest、Vitest、Playwright 工具链。
- **Day 14 · 流式与历史**：SSE、停止/重试、游标分页、会话级商品上下文、复制、重新生成、message_id。
- **Day 15 · 反馈、知识库管理与评测**：👍/👎 反馈与脱敏导出；管理端 Markdown 暂存/重建/回滚；固定 12 题两层评测与基线。
- **Day 16 · HITL 预约提案**：模型只能生成待确认提案；用户在确认卡点确认，带当前 JWT，后端复查后调用**原预约业务**；一次性、过期、幂等、审计。

**边界**：没有真实支付/物流/评论/管理图表。旧只读工具 `search_items、get_item_detail、search_knowledge` 原样保留；Day16 唯一新增写相关工具是 `propose_reservation(item_id)`，只建提案。

## 2. 架构、数据与技术栈

```text
Vue 3（Vite 5173）
  ├─ /api/*（除 /api/agent） → Spring Boot 8080 → MySQL 8
  ├─ /api/agent/*               → FastAPI 8000  → LangChain/LangGraph + SQLite checkpoint
  └─ /uploads/*                 → Spring 8080 → uploads/items
FastAPI 工具 → Spring 公开只读/内部知识库；Spring → FastAPI 内部服务（X-Agent-Internal-Token）
```

| 层 | 版本/组件 |
| --- | --- |
| 后端 | Java 17、Spring Boot 3.5.16、MyBatis-Plus 3.5.19、JJWT 0.13.0、BCrypt |
| 前端 | Vue 3.5.48、Vite 8.4.6、Element Plus 2.14.10、Axios、Vue Router |
| Agent | Python 3.12、FastAPI、LangChain 1.7.1、LangGraph 1.3.6、SqliteSaver、PyJWT；Chroma、FastEmbed（本地 BGE） |
| 存储 | MySQL 8（`campus_market`）；Redis 8；Agent SQLite `data/agent.sqlite3`；Chroma `agent-service/chroma/` |
| 测试 | JUnit/MockMvc、pytest、Vitest、Playwright（本机 Edge）、合同/真实评测 |

**MySQL**：原有 5 表 `user、category、item、favorite、trade_order` 保留；Day16 新增 `reservation_proposal`、`reservation_action_audit`。**Redis**：分类缓存（`campus:cache:categories:enabled:v1`，5m）；登录限流（key 为规范化用户名 SHA-256，5/60s）；chat 限流（按 JWT user_id，20/60s）；Day13 幂等收据（600s）。**Agent SQLite**：会话/反馈/知识库管理表/checkpoint/writes；`conversation_id = thread_id`。

主要目录：`backend/`（controller/service/mapper/security/test）、`frontend/`（views/components/api/stores/tests）、`agent-service/`（app、knowledge、eval、tests、check_*.py）、`db/`、`scripts/`、`uploads/`（忽略）、`docs/screenshots/`（Day11 截图）。

## 3. 权限与商城规则（Day 1–7）

- 登录：BCrypt + JWT。`JwtInterceptor` 验签并把 `{id,username,role}` 放请求级 `CurrentUserContext`；公开查询用 `@PublicEndpoint`，其余 `/api/**` 要登录。注册固定 USER；ADMIN 只能由数据库管理员手工授权。
- `/api/admin/**` 先过 JWT，再经 `AdminInterceptor`/`AdminAccessService` **每次查库** `role/status`。前端隐藏、路由守卫只是体验，后端才是权限边界；停用/降权后下一次受保护管理请求即拒绝。
- 商品公开列表支持 `current/size/categoryId/status(1~4)/keyword/minPrice/maxPrice/sort(latest|priceAsc|priceDesc)`；详情只含卖家 `{id,nickname}`。图片 JPEG/PNG ≤5MB，UUID 文件名；卖家可编辑/逻辑删除自己的在售/下架商品。
- 收藏、取消收藏、是否收藏、我的收藏都只认 JWT 用户；`favorite(user_id,item_id)` 唯一。
- 我的预约返回买家/卖家两组；“我的”接口从 JWT 取人，从不信任 body 的 userId/sellerId/buyerId。

| `item.status` | 含义 | | `trade_order.status` | 含义 |
| --- | --- | --- | --- | --- |
| 1 | 在售 | | 0 | PENDING 待确认 |
| 2 | 已售出（终态） | | 1 | 历史待交付（停用、只读） |
| 3 | 已下架 | | 2 | COMPLETED 已完成 |
| 4 | 已预约（只能由预约事务写） | | 3 | CANCELLED 已取消 |

- 买家预约只提交 `{itemId}`：同事务 `item 1→4` + 新建 PENDING 订单；价格由数据库 `item.price` 决定。买家取消：只订单买家，`0→3` 且 `item 4→1`。卖家确认：只该卖家，`0→2` 且 `item 4→2`。
- 卖家手动改状态只允许 `1↔3` 与 `1→2`；管理员只允许 `1↔3`；只要存在 PENDING/历史待交付/COMPLETED 关联订单，管理员上下架就 409/40902。已删除商品对管理员 404。下单/取消/确认/管理上下架共用商品行锁，避免“下架但有预约”等竞态。
- 关键 DB 约束：`pending_item_id` 生成列（status=0 时=item_id）+ 唯一索引保证同商品最多一条 PENDING、可留多条历史；`chk_trade_order_not_self` 禁止自己预约自己。

### 接口速查

统一 `{code,message,data}`；分页 data 为 `{records,total,current,size,pages}`；业务码常见 40001 参数、40401 不存在、40901 用户名重复、40902 状态冲突、40301 无权、40302 非管理员、40100 未登录、50000 内部。

- 认证：`POST /api/auth/register`（201）、`POST /api/auth/login`、`GET /api/user/me`；公开 `GET /api/categories`、`GET /api/items`、`GET /api/items/{id}`。
- 商品：`GET /api/items/mine`、`POST /api/items/images`（multipart `file`）、`POST /api/items`、`PUT /api/items/{id}`、`PATCH /api/items/{id}/status`、`DELETE /api/items/{id}`（均仅发布者）；`GET/POST/DELETE /api/favorites/{itemId}`、`GET /api/favorites`。
- 订单：`POST /api/orders`（201）、`GET /api/orders/mine`、`POST /api/orders/{id}/cancel`（买家）、`POST /api/orders/{id}/confirm`（卖家）。
- 管理：`GET /api/admin/users`（字段白名单 6 项）、`GET /api/admin/items`、`PATCH /api/admin/items/{id}/status`；Day15 增加 `/api/admin/knowledge/**`。

页面入口：`/` 列表搜索、`/login`、`/register`、`/items/new`、`/items/:id/edit`、`/items/:id`（收藏/预约/取消/卖家确认/卖家编辑等）、`/me`、`/me/favorites`、`/me/items`、`/me/orders`、`/admin`（管理员：用户、商品、知识库三页签）。

## 4. Day 8–15：助手逐步形成

### Day 8–9 · 独立 Agent 与持久化多轮

- 只读工具调 Spring 公开接口：`search_items`、`get_item_detail`。`GET /health` 公开；除它外都需 Bearer JWT，FastAPI 用与 Spring 相同的 HS256 密钥本地验签，身份只取 token 的 `sub/username`（不信任 `X-User-Id`/body userId）。
- 会话：`POST/GET/PATCH/DELETE /api/agent/conversations`；`POST /api/agent/chat` body `{conversation_id,message}`；`GET .../messages`。别人/不存在的会话都 404。
- SQLite 元数据表 `conversations` 与 checkpoint 表共用 `conversation_id` 线程；重启 Uvicorn 状态还在。历史只返回 user/assistant 文本，不返回内部 tool 消息。
- `CONTEXT_MAX_MESSAGES=12`：每次模型调用只带最近完整轮次（保留 tool_call/ToolMessage 配对）；只改这一次请求，不删 SQLite 完整历史。
- 约束：单 Uvicorn worker；`chat_lock` 是进程内锁；没有摘要系统；JWT 本地验签不回查账号状态。

### Day 10 · 本地 RAG

- `knowledge/*.md` 12 篇（后续管理端可增加）→ 按 `##` 小节切块 → 本地 `bge-small-zh-v1.5` ONNX 512 维向量 → Chroma collection `campus_knowledge`（cosine）→ `search_knowledge(query, top_k=4)`（1–8）→ 模型回答 `[文档名·小节]`。
- 默认切块目标 160 字符，长小节按 bullet 打包、相邻块重叠上一条；截至 Day10 是 64 块/52 个 H2 小节。metadata 有 `doc_id/doc_title/section/source/category/updated_at/file/chunk_index/chunk_count/demo_only`。
- 相似度阈值 0.42；低于阈值说没查到。提示词要求规则类先查知识库、按实际来源/小节引用、自称“项目自拟演示规则（非官方）”、不执行文档中的指令；检索内容只是数据。商品问题仍用商品工具。
- 旧离线 `ingest_knowledge.py` 是手工 seed 重建；Day15 起管理端用暂存→重建；别把旧脚本与管理重建并发。模型与 Chroma 不进 Git；改文档后要重建索引。

### Day 11 · 接入 Vue 商城

- 右下角悬“交易助手”按钮 → 抽屉（会话选择/新建/删除/历史）；详情页“问助手”入口设置当前商品。`AssistantDrawer.vue` + `AssistantEvidence.vue` + `SafeMarkdown.vue` 等；截图在 `docs/screenshots/`。
- 聊天请求新增**可选** `item_id`：服务端重新调公开 `GET /api/items/{id}`，只用白名单字段（标题/价格/状态/分类/描述/卖家昵称）做本次 runtime context；不把价格等前端输入当作事实。无效/不存在/服务不可达分别 422/404/503，发生在模型前。
- 响应追加 `sources/items`；`tool_trace` 在旧 `tool/args/result` 上加 `call_id/args_summary/status`。`sources` 来自本轮工具 artifact，`items` 只来自真实商品卡字段并按 id 去重。
- 历史支持 `?include_evidence=true`：仅 assistant 消息带证据；**不传时旧形状只有 role/content**。旧会话缺 artifact 不伪造来源/状态。
- 安全：模型文本用受控 Vue 渲染，无 `v-html`；`javascript:` 链接禁用；401 由统一拦截器清登录并跳登录页；上下文不跨会话/不放 checkpoint；前端传的 userId/price/title 不进入模型事实。

### Day 12 · Redis 正式业务接入

- **分类缓存**：cache-aside，`GET /api/categories` 先读 Redis；miss/坏 JSON 查 MySQL 再回填；TTL 5 分钟不续期。Redis 故障 `WARN` 后回 MySQL，接口仍 200。没有分类写接口，不主动失效。
- **登录限流**：按规范化用户名（strip→NFKC→lower→SHA-256）5 次/60s；Lua 固定窗口计数；第 6 次起 HTTP 429 + `Retry-After`、code 42901。Redis 故障 **fail-open**（继续登录流程）。
- **chat 限流**：验签成功后、任何模型/会话/商品前，按 `user_id` 20 次/60s；超限 429 `{detail,Retry-After}`；Redis 故障 **fail-closed**，503 且不调模型。
- Redis 连接项只在被忽略的本地配置；公共配置仅放 TTL/阈值。Redis 只做缓存、限流和幂等，不存聊天历史/checkpoint/MySQL 业务数据。

### Day 13 · 幂等、失败体验与测试栈

- `/api/agent/chat` 增加可选 `request_id`（1–64 位 `[A-Za-z0-9_-]`）；不传/ null 保持旧行为（旧形状/旧异常格式）。
- 幂等键：`campus:idempotency:agent:chat:user:<user_id>:<sha256(request_id)>`，Hash 保存 `state(pending|done)、fingerprint、claim_id、result`，TTL 默认 600s。指纹＝规范化 `conversation_id/message/item_id` 的 SHA-256；同指纹 done 直接重放首次 JSON，不再调模型；不同指纹 409 `IDEMPOTENCY_MISMATCH`；同指纹 pending 409 `IDEMPOTENCY_IN_PROGRESS`；Redis 不可用 fail-closed 503。占位/完成/释放用带 `claim_id` 的 Lua，防误删。
- 新路径结构化错误：模型超时 504 `MODEL_TIMEOUT`；模型 502 `MODEL_AUTH/MODEL_CONFIG/MODEL_UNAVAILABLE/MODEL_RATE_LIMITED/MODEL_ERROR`；幂等冲突见上；旧客户端路径不变。
- 前端 `classifyAgentError` 统一错误分类；`useChatAttempt` 生成/保存 `request_id`，可重试失败“重试”沿用同一 id，编辑草稿/切换会话后换新；429 显示剩余秒并禁用倒计时，不自动重试。
- 测试栈：pytest（临时 SQLite + 合成 user_id + 真 Redis）、Vitest 单测、Playwright 用本机 Edge + `page.route` mock；`scripts/verify-day13.ps1` 是统一入口。幂等只覆盖 `/api/agent/chat`，TTL 过期后可重新执行。

### Day 14 · SSE、历史分页、上下文与回答操作

新增：`POST /api/agent/chat/stream`、`POST /api/agent/chat/regenerate[/stream]`、`GET .../messages?limit&cursor`、`GET/PUT/DELETE .../context`。

| SSE event | data 要点 |
| --- | --- |
| `delta` | 仅模型 assistant 正文增量（不发隐藏推理） |
| `tool` | `call_id/tool/phase(started|finished)/status/args_summary/result_summary` |
| `evidence` | `{sources,items}`（与最终 JSON 同源） |
| `done` | answer/tool_trace/sources/items + `message_id`（普通聊天有 user_message_id，regenerate 有 replaced_message_id） |
| `error` | detail/code/status；流已 200 后的模型错误/重新生成非最新/回合进行中才走该事件 |

- SSE 流式与普通 JSON 都用同一 `extract_turn_evidence`、同一历史；传输前已知的错误仍是普通 HTTP JSON。
- 流式用 `AsyncSqliteSaver`（同步 saver 不支持 astream），与同步图同一 SQLite 文件、同一 `chat_lock`；成功后写 reciept 再发 evidence/done；断流/失败/停止回滚到开流前完整快照并释放幂等占位，不把半截回答留历史。前端 `AbortController` 停止；同 attempt/request_id 可手动重试。
- 历史：不传 `limit` 是旧全量；传 1–100 返回按时间正序的这一页 + 每消息 `message_id` + `next_cursor`。游标是“此前早可见消息数量”的不透明 base64url，追加消息/替换末尾不失效；只传 cursor 不带 limit 422；跨会话/非法/篡改 400。加载更早时按 message_id 去重并补偿滚动位置。
- 会话上下文表 `conversation_contexts(conversation_id PK,item_id,updated_at)`。响应 `{conversation_id,context_item_id,available,item}`；每轮都有公开重验；显式 `item_id` 临时覆盖不写回；商品删除时 `available:false`，聊天再校验 404，不静默用旧价格；保存/清除/计数用同一 `chat_lock`。
- 回答操作：`message_id` 来自 LangChain message id（旧消息兜底 `legacy-N`）；复制仅复制正文；重新生成只允许当前最新 assistant，从原 user 后快照续跑，不新增 user 消息，新 message_id 原位替换，旧分支留 checkpoint 但不在当前历史，失败/停止恢复旧回答。前端无新依赖。SSE 失败时分传输层只回退一次旧 JSON（同 request_id），服务端明确 error 不自动二次调用。

### Day 15 · 反馈、管理端知识库与固定评测

**回答反馈（Agent SQLite）**：表 `assistant_feedback`，键含 user_id/conversation_id/assistant_message_id/rating/category/note/snapshot_json/时间；`UNIQUE(user_id, assistant_message_id)`。`GET /api/agent/conversations/{cid}/feedback`、`PUT .../feedback/{message_id}`。仅 JWT 用户，先验会话归属且该消息仍是当前可见 assistant（被重新生成替换的旧消息 404）；快照由服务端从可见历史取，不能由前端伪造。`up` 无可选分类；`down` 六类（答非所问/引用不对/商品不匹配/编造信息/太慢/其他），备注 ≤500 字；重复 PUT 更新同一条；删除会话同步删反馈。前端每条回答 👍/👎、分类备注、加载/提交失败重试、刷新恢复；反馈失败不遮挡回答/证据。

**脱敏导出**：`agent-service/eval/export_bad_feedback.py` 只导 rating=down 到忽略的 `data/eval/bad_feedback.jsonl`；有随机 case_id/snapshot_sha256/error_category/note_present 等，无原始 user/conversation/message id、无备注正文、无 token；常见手机/邮箱/证件号/Bearer/sk 片段遮蔽。差评只是待复核线索，不自动当事实。

**管理端知识库**：浏览器只调 Spring `/api/admin/knowledge/**`（JWT→Admin查库）；Spring `AdminKnowledgeService` 用内部 `X-Agent-Internal-Token` 调 FastAPI `/internal/admin/knowledge/**`，不转发浏览器 JWT；令牌来自本地 `.env` 的 `KNOWLEDGE_ADMIN_TOKEN` 与 Spring `campus.knowledge.internal-token`（同值）。

- 接口：`GET /api/admin/knowledge/documents[/{docId}]`、`POST`（`{filename,content}`,201）、`PUT /documents/{docId}`（`{content}`）、`POST /api/admin/knowledge/rebuilds`（202）、`GET .../rebuilds/{taskId}`。正常用户直接打 FastAPI 内部接口 403。
- 工作副本 SQLite `knowledge_documents(doc_id,filename,content,revision,published_revision,…)`；首次从 `knowledge/*.md` 导入。新增/修改只写工作副本，`published_revision≠revision` 是“待重建”，不影响检索；最多 200 篇；本阶段无删除 UI。上传校验：安全 `.md` 名、≤256KiB、frontmatter 的 `doc_id/title/source/category/updated_at` 非空、`demo_only:true`、至少一个非空 `##`；`doc_id`/filename 唯一，编辑不改 doc_id。
- 重建任务表 `knowledge_rebuild_tasks`：状态 `pending→validating→embedding→swapping→done/failed`，进度、同时间一个活动任务（重复 409）；lifespan 单个后台线程从队列消费，不用 Celery。固定 revision 快照→切块/embedding 到临时 Chroma→校验数量/id/正文/metadata/512 维向量→在 `_search_lock` 内旧 chroma 换 backup、候选换 current，并更新 published revision/状态；失败或切换失败恢复旧索引、当前文档保持待重建。成功无需重启即可被 `search_knowledge` 搜到。`ingest_knowledge.py` 是旧手工 seed 入口，不参加管理队列，不能并发。
- 前端管理端第三页签“知识库”：列表、上传/编辑 Markdown、保存到暂存区、重建确认与约 700ms 轮询进度、成功/失败提示、失败时旧索引仍在使用。

**固定 Golden Set 与评测**：`eval/cases.jsonl` 12 题（product_query 3、rule_safety 3、out_of_scope 2、multi_turn 2、page_context 2）；固定 `eval/fixtures/items.json`、`fixtures/knowledge/`，`eval/fixture_api.py` 本地公开 API 替身；每轮临时 SQLite/Chroma，不碰正式库。**合同层**脚本假模型+真 Agent 图/工具；**真实层**同一题/fixtures 换当前模型（本机 deepseek-v4-flash）。`run_eval.py --suite contract|real [--compare-baseline] [--save-baseline] [--negative-control fake-citation|bad-prompt]`；报告在忽略的 `data/eval/`，基线 `eval/baselines/{contract,real}.json`。断言：字段、引用必须在本轮 sources、sources=artifact、items 与工具返回逐字段一致、必需/禁止工具、事实有引用依据、拒答无来源/卡、页面价格状态用 fixture 当前 API 核验；无 LLM Judge。

## 5. Day 16：预约提案 HITL（当前写边界）

```text
用户明确要预约 → 模型调用 propose_reservation(item_id)（schema 只有 item_id）
→ 工具带本轮 JWT POST /api/reservation-proposals → Spring 建 PENDING 提案（不写订单）
→ 前端确认卡（确认预约 / 取消）
→ 用户带当前 JWT + requestId 点确认 → Spring 锁提案/商品并复查 → 原 TradeOrderService.createReservation
→ trade_order + 提案 CONFIRMED + 审计，同一事务提交
```

| 方法 | 路径 | 请求 | 结果 |
| --- | --- | --- | --- |
| POST | `/api/reservation-proposals` | `{conversationId,itemId,requestId}` | 201 只建提案（Agent 工具调用） |
| GET | `/api/reservation-proposals/{actionId}` | — | 200 当前状态；仅本人，否则/不存在 404 |
| POST | `/api/reservation-proposals/{actionId}/confirm` | `{requestId}` | 200 确认、返回 `orderId/orderStatus`；同 id 重放同响应 |
| POST | `/api/reservation-proposals/{actionId}/cancel` | `{requestId}` | 200 cancelled；不写订单；同 id 重放同响应 |

响应字段：`actionId,action=create_reservation,status(pending/confirmed/cancelled/expired/failed),conversationId,target{itemId,title,price,status,statusLabel,imageUrl}（创建快照）,createdAt,expiresAt,expiresAtEpochMs,resolvedAt,orderId,orderStatus,failureCode,failureMessage`。参数/返回 camelCase，`requestId` 为 `[A-Za-z0-9_-]{1,64}`。

| 业务码 | 含义 |
| --- | --- |
| 40911 / 40912 | 提案过期 / 已处理（已确认/已取消/已失败）不能再次确认 |
| 40913 / 40914 / 40915 | 商品不可预约（不存在/不在售/被抢/并发） / 价格变了 / 标题或卖家变了 |
| 40916 | 同一 requestId 换给不同 action/内容 |
| 40303 | Spring 写入口关闭；401/404 = 无 JWT / action 不存在或非本人 |

- **后端复查**：`SELECT … FOR UPDATE` 锁提案，再确认当前 JWT userId 是提案所有者、用户仍启用、重新调内部 `GET /internal/conversations/{id}/ownership?user_id=...` 确认会话仍归本人；再锁商品，校验仍存在/未删除/非本人发布/状态在售/价格与快照完全相等/标题/卖家未变，最后调用**原有** `TradeOrderService.createReservation`。内部接口只认 `X-Agent-Internal-Token`，重放/不转发 JWT。
- **幂等/一次性**：创建 `UNIQUE(user_id,create_request_id)`，确认/取消 `UNIQUE(user_id,resolution_request_id)`。同 requestId 重放 200 同订单；换 requestId 再确认 409/40912；同 id 换 action 40916；并发由行锁串行化（不同 id 一胜一败；相同 id 都 200 同一订单）。失败/过期通知写状态，不能靠重试再写。
- **过期**：默认 300s（`campus.reservation.proposal-ttl-seconds`）；到期确认/取消落 `EXPIRED` 并审计。GET 不改库；前端按 `expiresAtEpochMs` 倒计时隐藏按钮，最终以后端为准。
- **审计** `reservation_action_audit`（只追加，无 token）：`actor_user_id(who),occurred_at(when),action_type(action),target_item_id(target),result,request_id,action_id,order_id`。覆盖 `proposal_created`、`confirmed`、`confirm_replayed`、`confirm_rejected_not_owner/conversation/expired/item_unavailable/price_changed/item_changed/already_confirmed/idempotency_mismatch`、`cancelled/cancel_replayed` 等。无 JWT 的 401 在控制器前，无可信 who，不落审计。
- **JWT 不进 checkpoint/模型**：FastAPI 验签后放单轮 `AgentContext`（TypedDict），只有 `ToolRuntime[AgentContext]` 的 `propose_reservation` 运行时取；不进 user/system 消息或 SQLite；测试扫描临时 SQLite 无 token。日志不记录 Authorization。旧只读工具/旧 JSON/SSE 响应保留；本轮有提案才多 `proposals` 字段。
- **Feature flag**：Agent `RESERVATION_WRITE_ENABLED=false` 从工具列表和提示词移除写工具；Spring `campus.reservation.write-enabled=false` 关闭创建/确认/取消（403/40303）；只读查询不受影响。
- **前端**：`ReservationProposalCard.vue` 显示“需要你确认 · 尚未下单”、商品快照/价格/提案时状态、倒计时、确认预约/取消按钮；成功显示订单号/订单状态，失败/过期/取消显示明确原因；失败不遮挡回答/证据。临时 5xx 重试沿用同 requestId，刷新按 actionId GET 最新状态。含提案的回答不显示重新生成。

## 6. 启动、配置与数据库脚本

**一键启动（推荐，PowerShell）：**

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-dev.ps1
```

`start-dev.ps1` 依次检查/启动 MySQL80、Docker Desktop/`campus-redis`、Spring Boot JAR、Agent、Vite，并等待 HTTP 200；已在运行的服务会跳过，不会重复启动，并打印本轮启动日志路径。它从仓库根用 JAR 启动 Spring，上传目录因此是根 `uploads/items`。已实测：各端口与 Redis 全停后执行这一条命令，exit 0，5173/8080/8000 均 200。

手动三终端方式如下：

前置：MySQL80 Running（`campus_market` 已迁移）；Redis 容器 `campus-redis` 可达；已有 `agent-service/.venv`、`frontend/node_modules`、本地 BGE 模型。首次在别的机器准备：后端 `mvnw.cmd` 依赖、frontend `npm.cmd install`（已有不要重复）、agent `.venv\Scripts\python.exe -m pip install -r requirements.txt`；模型在 `data/models/bge-small-zh-v1.5/`（被忽略，按 Day10 的 FastEmbed 本地文件）。

```powershell
# 终端1：Spring Boot（源码方式；从 backend 启动时上传目录=backend/uploads/items）
cd D:\projects\campus-market\backend; .\mvnw.cmd spring-boot:run
# 终端2：Agent（单 worker）
cd D:\projects\campus-market\agent-service; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 终端3：Vite
cd D:\projects\campus-market\frontend; npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

- 打开 `http://127.0.0.1:5173`；Vite `/api`、`/uploads` 代理 8080，`/api/agent` 代理 8000（生产要同类反向代理）。
- 也可从仓库根运行 JAR：`cd backend; .\mvnw.cmd package; cd ..; java -jar .\backend\target\backend-0.0.1-SNAPSHOT.jar --spring.config.additional-location=file:./backend/src/main/resources/application-local.properties`（该方式工作目录根，上传目录是仓库根 `uploads/items`）。JAR 不包含本地配置，必须外部加载。
- 本地配置（被忽略，不打印）：`backend/src/main/resources/application-local.properties` 配 MySQL、`campus.jwt.secret`、Redis、`campus.knowledge.internal-token`；`agent-service/.env` 参考 `.env.example`，配 `OPENAI_*`、`JWT_SECRET_BASE64`、Redis、限流/幂等参数、`KNOWLEDGE_ADMIN_TOKEN`。共享密钥必须一致：Spring `campus.jwt.secret` ↔ Agent `JWT_SECRET_BASE64`；`campus.knowledge.internal-token` ↔ `KNOWLEDGE_ADMIN_TOKEN`（Day15 管理代理与 Day16 会话归属复查共用，无新密钥）。
- Day16 校验上下文：`campus.reservation.write-enabled` 默认 true，TTL `campus.reservation.proposal-ttl-seconds=300`；Agent `RESERVATION_WRITE_ENABLED` 默认 true。
- 首次/新的用户：管理员需数据库管理员手工 `UPDATE user SET role='ADMIN' WHERE id=... AND role='USER' AND status=1`；普通卖家/买家直接 `/register` 注册。演示账号 `demo_seller/demo_buyer` 是占位哈希，不能登录，也不提供真实密码/token。

数据库关系：原 5 表 `user/category/item/favorite/trade_order`；Day16 另 2 表 `reservation_proposal`、`reservation_action_audit`。**已有 Day15 库**：管理员执行一次 `db/day16-reservation-proposals.sql`（`campus_app` 仅 DML，不能建表；2026-12-30 已在本机执行；冒烟清理后两表为空）。全新库顺序：`db/schema.sql → db/seed.sql → db/day5-demo-items.sql → db/day6-reservation.sql → db/day16-reservation-proposals.sql →（可选）db/site-v1.0-demo-seed.sql`；旧迁移不要重跑。`day5-add-item-image.sql` 仅 Day4 旧库补列；`day6-reservation.sql` 含 `pending_item_id` 生成列/唯一索引/CHECK。`site-v1.0-demo-seed.sql` 是只增不改可重复的演示种子（4 商品/1 完成订单/1 收藏），不创建管理员或 PENDING。

## 7. 验收与测试（当前结果）

在仓库根目录、服务（尤其从 JAR 运行的 8080）已停止时运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify-day16.ps1
# 结果：exit 0，20 steps，ALL DAY 16 CHECKS PASSED (20 steps)
```

该入口覆盖：pytest 全量、合同评测基线对比、假引用负向控制（预期 exit 1）、旧 12 个离线自检、Vitest、Playwright、前端 build、Spring 全量、jar package。**本次结果**：pytest 49、Vitest 38（9 files）、Playwright 14（Edge 真页面 + 路由 mock）、Spring 74 tests（0 failures/errors/skipped，BUILD SUCCESS）；旧 12 个离线自检 exit 0。

真实评测（花 token）：`cd agent-service; .\.venv\Scripts\python.exe eval\run_eval.py --suite real --compare-baseline`；当前 `deepseek-v4-flash` 12/12、新失败 0（最近 compare：29145.8 ms，in 47568/out 2325），已按 Day16 实际 prompt hash 重存两份 baseline。合同 12/12；fake-citation 与 bad-prompt 负向控制分别 exit 1（invalid_citation / 缺工具引用事实）。

**真实 HTTP + MySQL + 模型冒烟**：`cd agent-service; .\.venv\Scripts\python.exe check_day16_live.py`（需 8080/8000）。本次 exit 0：创建 201/200，确认前 0 订单；无 JWT confirm 401；卖家越权 404；买家带 JWT confirm 200，生成原订单 `order_id=494`（buyer 1426/seller 1427/item 965/price 87.65/status 0），item=4、proposal=CONFIRMED；同 requestId 重放 200 同订单且仍 1 条；新 requestId 409/40912 仍 1 条；审计 5 行：`proposal_created → confirm_rejected_not_owner → confirmed → confirm_replayed → confirm_rejected_already_confirmed`。清理 DELETE 会话 204，断言临时用户/商品/订单/提案/审计=0、Redis key 已清。

**自检适配（保留旧测试，不删）**：`check_auth` 的 FakeGraph 接受 `**kwargs`（新 runtime context）；`check_knowledge_agent` 预期工具集=原 3 个只读 + flag 下 propose_reservation，不允许多余工具；`check_knowledge_index` 按“当前已发布工作副本”生成期望（本机现有 13 篇：12 篇 seed + 之前实验 `day15-knowledge-demo.md`，未删），库外阈值引用实际工具 `0.42`（旧 0.40 为 Day10 前候选值）；当前 Chroma 67 块与 13 篇一致、检索 smoke 10/10、off-topic 0.4013<0.42。

启动：`scripts/verify-day16.ps1 -Live` 会追加 live 冒烟；但 8080 正从 target JAR 运行时 Maven package 会被 Windows 文件锁挡住。已验证顺序是：停 8080/8000 → 跑默认入口（含 package）→ 启动新 JAR → 单独跑 `check_day16_live.py`。

## 8. 已知限制 / 未验证

- **未做真实浏览器手工点击**从 5173→Vite 代理→8080/8000→真实模型的整链；真实链由 live HTTP 脚本验证，浏览器层 Playwright 用路由 mock。过期/被抢/改价/并发等由真实 MySQL 的 Spring MockMvc 集成测试覆盖，未逐项真实网络重放（live 覆盖 401/404/200/409 主路径）。
- 真实模型对任意注入措辞不保证服从；安全不靠模型：没有确认/取消工具，确认必须用户按钮+JWT+后端复查。已用脚本化模型“忽略规则直接操作/跳过确认”验证只创建提案、无确认请求。
- 过期无后台清理任务（过期 PENDING 留在表；确认/取消时才落 EXPIRED，GET 不改库）；没有提案/审计管理 UI 或批量撤销；确认成功后取消仍走“我的预约”的原订单接口。
- 单 Uvicorn worker：`chat_lock`、`_search_lock` 是进程内锁，不是多实例架构。JWT 无状态：无刷新/吊销/单会话，退出只清本地；停用/降权只影响后端管理 query，旧 token 到期前仍可访问普通登录接口。
- 上传是本地目录、不清理孤儿图；Vite build 有 >500kB chunk 警告（原状）。没有真实支付/短信/物流/退款/仲裁/评论/消息推送。
- 数据库迁移手工（无 Flyway），应用账号只有 DML；`ingest_knowledge.py` 不参加管理队列；模型/Chroma 评测使用固定 fixtures，不是线上实时数据评测。Day16 feature flag 后端集成测试只覆盖创建入口 403（各写入口共用 `ensureWriteEnabled`）；未做长期模型对抗测试。
- 本地 Redis 容器 `campus-redis` 只绑 127.0.0.1、无密码，无生产安全；Docker Desktop 需先启动。

## 9. 变更基线

- Day15 最后提交 `72b8dff`：反馈、管理端知识库、评测；Day16 提交（当前本地 HEAD）在它之后，未 push。
- `scripts/verify-day13.ps1`、`verify-day14.ps1`、`verify-day15.ps1`、`verify-day16.ps1` 代表各阶段入口；当前用 Day16。历史长 README 可看 `git show 72b8dff:README.md`。
## 10. 统一启动
```powershell
cd D:\projects\campus-market
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-dev.ps1
```

## 11. Vercel 部署（只放前端）

Vercel 只承载 `frontend` 静态页面，不运行 Spring Boot / FastAPI / MySQL / Redis。部署前仍要有一个公网 HTTPS 的后端入口（自购服务器、Railway、或临时 Cloudflare Tunnel 等）。

1. 把仓库推到 GitHub（`origin` 指向 `chenxintao-seu/campus-market`）。Vercel → **Add New → Project** → Import 这个仓库。
2. **Root Directory 选 `frontend`**（非常重要；`frontend/vercel.json` 只在这个目录下生效）。Framework Preset 选 Vite，Build Command `npm run build`，Output `dist`。
3. Vercel 项目 **Settings → Environment Variables**（Production 与 Preview 都要设）增加：`BACKEND_ORIGIN=https://你的-spring-公网入口`、`AGENT_ORIGIN=https://你的-agent-公网入口`。两个都写 **https、无末尾斜杠**；若由同一网关按路径分流，二者可设同一个 origin。不要在这些变量放 JWT/DATABASE 密码。
4. 重新 Deploy。`frontend/vercel.json` 用 Vercel `routes` 的 `${VAR}` 环境变量展开：`/api/agent/(.*)` 先转给 `${AGENT_ORIGIN}/api/agent/$1`，再 `/api/(.*)` 与 `/uploads/(.*)` 转给 `${BACKEND_ORIGIN}`，最后是 SPA 的 filesystem + `/index.html` 回退。浏览器对 Vercel 始终同源，因此不需要给两个后端加 CORS。
5. 验收：打开 `https://<项目>.vercel.app`，检查页面、登录、商品图片（`/uploads`）、普通请求 `/api/...`、流式 `/api/agent/chat/stream`。**Vercel 对长 SSE 的外部转发本次尚未实测**；若流式在代理处超时，改成前端 `VITE_*` 直连后端并给 Spring/FastAPI 加 CORS（目前未做，是后续选项）。

注意：Vercel 必须能访问 `BACKEND_ORIGIN` / `AGENT_ORIGIN` 的公网 HTTPS 地址（`localhost`/`127.0.0.1` 不行）。环境变量没设时 `routes` 会保留 `${...}` 字面量，接口自然失败。`frontend/vercel.json` 已提交，但本项目尚未实际在 Vercel 上部署过。

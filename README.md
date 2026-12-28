# 校园二手交易平台（Campus Market）

当前完成到 Day 6：在已有的注册登录、JWT 权限、商品筛选查询、无图/带图发布和所有权校验基础上，新增了收藏、预约、取消、卖家确认成交的完整闭环，以及“我的收藏 / 我的预约 / 我的发布”页面。

## 技术栈

- Java 17（Maven 编译目标 17）
- Spring Boot 3.5.16、Maven Wrapper 3.10.2
- MyBatis-Plus 3.5.19、MySQL 8
- JJWT 0.13.0、spring-security-crypto（BCrypt；未启用完整 Spring Security）
- Vue 3.5、Vite 8、Element Plus 2、Axios 1、Vue Router 4

## 目录

- `backend/`：Spring Boot 后端
- `frontend/`：Vue 3 前端
- `db/schema.sql`：全新建库使用的表结构（已包含 `item.image_url`）
- `db/seed.sql`：Day 2 的基础种子数据
- `db/day5-add-item-image.sql`：Day 4 已有数据库的一次性图片列迁移
- `db/day5-demo-items.sql`：Day 5 的 24 条演示商品
- `db/day6-reservation.sql`：Day 6 的一次性状态机迁移，增加预约占用唯一键和检查约束
- `api/campus-market-items.postman_collection.json`：Day 2 商品接口验收集合（历史版本）

## Day 6 状态约定

### 商品 `item.status`

| 值 | 含义 | 说明 |
| --- | --- | --- |
| 1 | 在售 | 原有含义不变 |
| 2 | 已售出 | 原有含义不变 |
| 3 | 已下架 | 原有含义不变 |
| 4 | 已预约 | 新增；只能由预约事务写入 |

- 买家预约：商品 `1 → 4`，同时创建 `PENDING` 订单。
- 买家取消：订单 `PENDING → CANCELLED`，同一事务内商品 `4 → 1`。
- 卖家确认成交：订单 `PENDING → COMPLETED`，同一事务内商品 `4 → 2`。
- 手动 `PATCH /api/items/{id}/status` 只允许 `1→3`、`3→1`、`1→2`（`1→2` 是原线下标记已售入口，不创建订单）；其他转移返回 HTTP 409、`code=40902`。手动 PATCH 不接受 `status=4`。
- `PUT` 编辑和 `DELETE` 删除只允许商品处于 `1` 或 `3`。已预约 `4` 期间不能编辑、改状态、删除；已售出 `2` 不能重新上架、编辑或删除。

### 订单 `trade_order.status`

| 值 | 含义 | 说明 |
| --- | --- | --- |
| 0 | `PENDING` | 待确认预约；新预约只写 0 |
| 1 | 历史“待交付” | 停用，不参与新流程；只读兼容 |
| 2 | `COMPLETED` | 已完成 |
| 3 | `CANCELLED` | 已取消 |

- 订单金额使用预约时数据库里的 `item.price` 快照，不接收请求体传来的 price、status、sellerId。
- `trade_order.pending_item_id` 是存储生成列：`status=0` 时等于 `item_id`，否则为 `NULL`；唯一索引 `uk_trade_order_pending_item` 保证同一商品最多一条 PENDING。
- 数据库检查约束 `chk_trade_order_not_self` 要求 `buyer_id <> seller_id`。

## 接口速查

### 认证

| 方法 | 路径 | 需要 token | 说明 |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | 否 | 注册，成功返回 HTTP 201 |
| POST | `/api/auth/login` | 否 | 成功返回 `data.token` 和公开用户信息 |
| GET | `/api/user/me` | 是 | `Authorization: Bearer <token>` |

### 分类与商品

| 方法 | 路径 | 需要 token | 说明 |
| --- | --- | --- | --- |
| GET | `/api/categories` | 否 | 启用的分类，按 `sort_order`、`id` 升序 |
| GET | `/api/items` | 否 | 列表、搜索、筛选、排序、分页 |
| GET | `/api/items/{id}` | 否 | 商品详情，含公开卖家信息 `seller: {id, nickname}` |
| GET | `/api/items/mine` | 是 | 我的发布，只返回 JWT 用户未删除的商品 |
| POST | `/api/items/images` | 是 | `multipart/form-data` 的 `file` 字段，上传单张图片 |
| POST | `/api/items` | 是 | 发布；卖家来自 JWT，请求体不含 `sellerId` |
| PUT | `/api/items/{id}` | 是，仅发布者 | 修改分类、标题、描述、价格、图片；不含 `status`；仅在售/已下架允许 |
| PATCH | `/api/items/{id}/status` | 是，仅发布者 | 请求体 `{ "status": 1 }`；仅允许上文列出的三条手动转移 |
| DELETE | `/api/items/{id}` | 是，仅发布者 | 逻辑删除；仅在售/已下架允许 |

`GET /api/items` 支持的查询参数：

- `current` 默认 1，`size` 默认 10、范围 1～100。
- `categoryId`、`status`、`keyword`；`status` 可取 1、2、3、4；`keyword` 同时匹配标题和描述。
- `minPrice`、`maxPrice`：包含边界；不能为负，且 `minPrice <= maxPrice`。
- `sort`：`latest`（默认）、`priceAsc`、`priceDesc`；其他值返回 HTTP 400、`code=40001`。

### 收藏

| 方法 | 路径 | 需要 token | 说明 |
| --- | --- | --- | --- |
| GET | `/api/favorites` | 是 | 我的收藏，返回商品标题、状态、价格、图片和收藏时间 |
| GET | `/api/favorites/{itemId}` | 是 | 当前用户是否收藏，返回 `{ favorited: true/false }` |
| POST | `/api/favorites/{itemId}` | 是 | 收藏；重复点击幂等返回成功，不新增重复行 |
| DELETE | `/api/favorites/{itemId}` | 是 | 取消收藏；重复调用也安全 |

### 预约与订单

| 方法 | 路径 | 需要 token | 说明 |
| --- | --- | --- | --- |
| POST | `/api/orders` | 是 | 请求体 `{ "itemId": 商品id }`；成功 HTTP 201，创建 PENDING 并把商品改为已预约 |
| GET | `/api/orders/mine` | 是 | 返回 `{ buyerOrders: [...], sellerOrders: [...] }`，分别按当前用户作为买家、卖家查询 |
| POST | `/api/orders/{id}/cancel` | 是，仅该订单买家 | 仅 PENDING 可取消；订单 CANCELLED、商品恢复在售 |
| POST | `/api/orders/{id}/confirm` | 是，仅该订单卖家 | 仅 PENDING 可确认；订单 COMPLETED、商品已售出 |

其他接口约定：

- 无 token、token 格式错误、签名错误或过期：HTTP 401、`code=40100`。
- 已登录但不是商品发布者 / 不是该预约的买家或卖家：HTTP 403、`code=40301`；资源不存在或已删除：HTTP 404、`code=40401`。
- 状态冲突（重复预约、非在售预约、重复取消/确认、已预约时编辑/删除等）：HTTP 409、`code=40902`。
- 不能预约自己发布的商品：HTTP 400、`code=40001`。
- `imageUrl` 只能是上传接口返回的 `/uploads/items/<uuid>.jpg|png`，且文件必须存在；编辑时不传表示保留旧图，暂不支持清空图片。
- 上传只接受经过内容识别和解码的真实 JPEG/PNG，单张不超过 5MB；文件名使用 UUID，不使用原始文件名。
- 卖家公开信息只包含 `id`、`nickname`，不返回密码哈希、手机号、登录名等敏感字段。
- 所有“我的”接口都只使用 JWT 中的当前用户，不接受 `userId`、`sellerId`、`buyerId` 参数。

## 本地启动

1. 确认本机 MySQL80 服务正在运行。
2. 选择数据脚本：
   - 全新数据库：依次执行 `db/schema.sql`、`db/seed.sql`、`db/day5-demo-items.sql`，再执行一次 `db/day6-reservation.sql`。全新建库的 `schema.sql` 已有 `image_url`，不要执行 Day 5 图片列的迁移。
   - 已有 Day 5 数据库：先备份 `item`、`trade_order`，再用有 ALTER 权限的管理员账号执行一次 `db/day6-reservation.sql`；应用的日常连接账号只需要 DML 权限。
   - 已有数据不要重跑整份建表或旧种子脚本，也不要在 Day 6 迁移已生效后再次执行它。
3. 在 `backend/src/main/resources/application-local.properties` 配置数据库连接和 JWT。该文件已被忽略，不要提交或发到聊天中。
4. 启动后端：

   ```powershell
   Set-Location D:\projects\campus-market\backend
   .\mvnw.cmd spring-boot:run
   ```

5. 启动前端（首次如没有 `node_modules`，先在该目录执行 `npm install`；之后不要重复安装）：

   ```powershell
   Set-Location D:\projects\campus-market\frontend
   npm run dev
   ```

   打开 `http://localhost:5173/`。

## 测试与构建

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd test

Set-Location D:\projects\campus-market\frontend
npm run build
```

- 后端测试包含真实多线程并发预约、取消/确认竞态与 `@Transactional` 回滚外的提交后清理；实跑数据库会短暂出现测试数据，结束后会删除自己创建的那部分。
- 前端没有自动测试，以 `npm run build` 和浏览器手工验收为准。

## Day 6 页面入口

- `/`：商品列表，状态筛选新增“已预约”。
- `/items/:id`：收藏、预约、取消预约、卖家确认成交；按钮随 JWT 身份和商品状态显示。
- `/me/favorites`：我的收藏。
- `/me/orders`：“我预约的 / 我收到的”两个分组，待确认订单可执行取消或确认。
- `/me/items`：我的发布，已预约/已售出的商品不显示编辑入口。

## 验收注意

- 同一浏览器、同一地址（同源）的多个标签页共享 localStorage 登录状态；要同时演示买家与卖家，请用另一个浏览器/InPrivate 窗口，或分别访问 `http://localhost:5173/` 与 `http://127.0.0.1:5173/`。
- 当前 JWT 是无状态设计，没有实现“同一账号只允许一个有效会话”；退出登录清浏览器本地登录状态，不会在服务端吊销已签发 token。
- 没有 WebSocket；另一个标签页/账号完成预约、取消或确认后，需要刷新页面或重新进入“我的预约”才能看到最新数据。
- 本阶段不做真实支付、管理后台、定时取消、Redis、评论或管理员图表。

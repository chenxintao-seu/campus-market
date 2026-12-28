# CampusTrade 校园二手交易平台

> site-v1.0 交付初稿。范围为注册登录、商品发布与图片、搜索、收藏、预约成交闭环，以及 site-v1.0 新增的最小管理员能力。
> 本地地址：前端 `http://localhost:5173/`，后端 `http://localhost:8080/`。本稿不包含任何真实密码、密码哈希、JWT 或数据库密钥。

## 1. 功能范围

### 账号与鉴权

- 注册、登录、BCrypt 密码哈希；登录后使用 JWT Bearer token。
- `JwtInterceptor` 校验 token，把 `{id, username, role}` 放入请求级 `CurrentUserContext`，请求结束清理。
- 公开读取方法使用 `@PublicEndpoint`；其余 `/api/**` 必须登录。
- 注册固定为 `USER`；管理员角色只能由本机数据库管理员显式授权，不提供前端注册/自助提权入口。

### 分类与商品

- 分类查询、商品公开分页列表、关键词/分类/状态/价格区间筛选、排序、公开详情。
- 无图或单图发布；真实 JPEG/PNG 图片上传，单张不超过 5MB，文件名为 UUID。
- 仅发布者可编辑、删除自己的商品；逻辑删除保留历史订单引用。
- 公开详情只返回卖家的 `id`、`nickname`；接口不返回密码哈希、手机号等敏感字段。

### 收藏

- 收藏、取消收藏、查询是否收藏、我的收藏列表。
- 全部只认 JWT 当前用户；数据库唯一索引配合幂等处理。

### 预约与成交闭环

- 买家只提交 `itemId` 发起预约，订单价格来自数据库价格快照。
- 买家取消自己的待确认预约；卖家确认自己收到的待确认预约。
- 同一商品最多一条 `PENDING`，并发预约/取消/确认不会产生重复占用或相互覆盖。
- “我的预约”同时返回买家订单和卖家订单；“我的收藏”“我的发布”按当前登录用户读取。

### site-v1.0 最小管理员能力

- 管理员入口、`/admin` 最小管理页；普通用户和未登录用户看不到入口，直接访问也进不了管理页。
- 用户只读列表：`GET /api/admin/users`，每条只返回 `id、username、nickname、role、status、createdAt`。
- 商品管理列表：`GET /api/admin/items`，支持分页、状态、关键词筛选；不含已逻辑删除商品。
- 管理员可对未删除商品执行 `1 在售 ↔ 3 已下架`，不能编辑、删除、改价、改卖家或操作订单。
- `4 已预约`、`2 已售出` 只读；存在 `PENDING(0)`、历史待交付 `(1)` 或 `COMPLETED(2)` 订单时，两种上下架方向都拒绝。

本次冻结的商城功能到以上范围为止；不做真实支付、评论、管理图表、Agent、Redis、定时任务等。

## 2. 技术栈

| 层 | 实际使用 |
| --- | --- |
| 后端 | Java 17 编译目标、Spring Boot 3.5.16、Maven Wrapper 3.10.2、Maven 3.10.2 |
| 持久层 | MyBatis-Plus 3.5.19、MySQL 8.0.41（InnoDB、utf8mb4） |
| 安全 | JJWT 0.13.0、spring-security-crypto（BCrypt）；自定义 JWT/管理员拦截器，未引入完整 Spring Security |
| 前端 | Vue 3.5.48、Vite 8.4.6、Element Plus 2.14.10、Axios 1.23.0、Vue Router 4.6.5 |
| 测试/构建 | Spring Boot Test、MockMvc、JUnit 5；后端 Maven；前端 Vite build；无前端自动测试 |

## 3. 架构与目录

```text
Vue 3 浏览器页面
  └─ Axios（/api、/uploads，Vite 代理到 localhost:8080）
       └─ Spring MVC Controller
            ├─ JwtInterceptor：认证、CurrentUserContext
            ├─ AdminInterceptor：/api/admin/** 每次回查数据库中的启用 ADMIN
            └─ Service / Mapper（MyBatis-Plus）
                 └─ MySQL 8：user / category / item / favorite / trade_order
```

```text
D:\projects\campus-market
├─ backend\                          Spring Boot 后端
│  ├─ src\main\java\...\controller   认证、商品、收藏、订单、管理端接口
│  ├─ ...\security                   JwtInterceptor、AdminInterceptor、CurrentUserContext
│  ├─ ...\service                    Item/TradeOrder/AdminAccess/AdminItem 等业务
│  ├─ ...\mapper                     MyBatis-Plus Mapper 与原子 UPDATE
│  ├─ src\main\resources\application.properties
│  ├─ src\main\resources\application-local.properties（本地生成、被忽略，绝不提交）
│  ├─ src\test\java\...              46 个后端测试（含并发与全链路回归）
│  └─ pom.xml                       maven-jar-plugin 排除本地密钥配置进入 JAR
├─ frontend\
│  ├─ src\views\AdminView.vue       用户列表 / 商品管理
│  ├─ src\router\index.js           /admin 路由守卫：进入前重新请求 /api/user/me
│  ├─ src\layouts\AppLayout.vue     管理员入口仅对后端确认的 ADMIN 显示
│  ├─ src\api\user.js               refreshCurrentUser
│  └─ dist\                         构建产物，被 Git 忽略
├─ db\                              SQL 建表、一次性迁移、演示种子
├─ uploads\items\                   本地上传图片，被 Git 忽略
├─ api\                             Day 2 历史 Postman 集合（不代表完整 v1.0 API）
└─ README.md                        本文件
```

### 权限设计

- `JwtInterceptor` 只负责认证；普通接口的当前用户来自已验签 token 的 `id`。
- `/api/admin/**` 额外经过 `AdminInterceptor`：按当前用户 id 查询数据库 `role`、`status`，不采用 token 或 localStorage 中的旧 `role` 作为最终授权依据。
- 账号不存在/停用/未登录：HTTP 401、`code=40100`；已登录但非 ADMIN：HTTP 403、`code=40302`。
- 前端隐藏入口、路由拦截和每次进入 `/admin` 重新请求 `/api/user/me` 只改善使用体验；真正保护在服务端。

## 4. 状态机与业务规则

### 商品 `item.status`

| 值 | 含义 | 说明 |
| --- | --- | --- |
| 1 | 在售 | 管理员和发布者都不能在做“有订单保护”的前提下绕过状态机 |
| 2 | 已售出 | 已成交或原线下标记已售的终态；管理员只读，不能恢复、编辑、删除 |
| 3 | 已下架 | 可由发布者或管理员上下架，仅 `1↔3` |
| 4 | 已预约 | 只能由预约事务写入；管理员和发布者手动接口都只读，不能编辑、删除、改状态 |

### 订单 `trade_order.status`

| 值 | 含义 | 说明 |
| --- | --- | --- |
| 0 | `PENDING` | 待确认；新预约只写 0 |
| 1 | 历史“待交付” | 停用，不参与新流程；只读兼容 |
| 2 | `COMPLETED` | 已完成 |
| 3 | `CANCELLED` | 已取消 |

### 流转规则

- 买家预约：商品 `1→4`，同事务创建 `PENDING` 订单；订单金额快照取自数据库 `item.price`，不接收请求体传来的价格、状态、卖家、买家。
- 买家取消：仅该订单买家，`PENDING→CANCELLED`，同事务商品 `4→1`。
- 卖家确认：仅该订单卖家，`PENDING→COMPLETED`，同事务商品 `4→2`。
- 卖家手动 `PATCH /api/items/{id}/status` 仅允许 `1→3`、`3→1`、`1→2`；其他转移 409/40902，不接受 `status=4`。
- 卖家 `PUT` 编辑和 `DELETE` 逻辑删除只允许商品 `1` 或 `3`；订单和收藏保存在旧数据中，不因逻辑删除物理消失。
- 管理员只能 `1→3`、`3→1`；目标 `2/4` 或其他状态冲突返回 HTTP 409、`code=40902`；已删除商品对管理员返回 404。
- 管理员上下架使用条件 UPDATE：要求期望旧状态一致、未删除，且不存在状态为 `0/1/2` 的关联订单。`CANCELLED(3)` 的历史订单不阻止上下架。
- 管理员下架与买家预约共用同一条商品行锁：实测只能一方成功，另一方 409/40902；不会出现“已下架但仍有 PENDING”或“已预约却被管理员改回在售”。

### 数据库约束

- `trade_order.pending_item_id` 是存储生成列：`status=0` 时为 `item_id`，否则 `NULL`；唯一索引 `uk_trade_order_pending_item` 允许同商品多条历史订单，但最多一条 `PENDING`。
- `chk_trade_order_not_self` 要求 `buyer_id <> seller_id`。
- `favorite` 有 `(user_id,item_id)` 唯一索引；收藏/取消收藏重复调用安全。
- `user.role` 为 `VARCHAR(20)`，现有取值 `USER`、`ADMIN`；`status=1` 启用、`0` 禁用。

## 5. 接口速查

统一响应：`{ "code": 0, "message": "成功", "data": ... }`。分页 `data` 包含 `records、total、current、size、pages`。

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | 公开 | 注册，成功 HTTP 201；注册角色 `USER` |
| POST | `/api/auth/login` | 公开 | 返回 `data.token` 和公开用户信息 |
| GET | `/api/user/me` | 登录 | 当前用户公开信息，从数据库读最新角色 |
| GET | `/api/categories` | 公开 | 启用分类，按 `sort_order、id` 排序 |
| GET | `/api/items` | 公开 | `current、size、categoryId、status(1~4)、keyword、minPrice、maxPrice、sort(latest/priceAsc/priceDesc)` |
| GET | `/api/items/{id}` | 公开 | 公开详情，含 `seller:{id,nickname}` |
| GET | `/api/items/mine` | 登录 | 当前用户未删除的发布 |
| POST | `/api/items/images` | 登录 | `multipart/form-data` 的 `file`，真实 JPEG/PNG≤5MB，返回 `/uploads/items/<uuid>.jpg|png` |
| POST | `/api/items` | 登录 | 发布；卖家来自 token，无图也能发布 |
| PUT | `/api/items/{id}` | 仅发布者 | 仅 `1/3` 可编辑；不传 `imageUrl` 保留旧图 |
| PATCH | `/api/items/{id}/status` | 仅发布者 | 仅 `1→3、3→1、1→2` |
| DELETE | `/api/items/{id}` | 仅发布者 | 仅 `1/3` 可逻辑删除 |
| GET | `/api/favorites`、`/api/favorites/{itemId}` | 登录 | 我的收藏 / 当前用户是否收藏 |
| POST、DELETE | `/api/favorites/{itemId}` | 登录 | 收藏、取消收藏；幂等 |
| POST | `/api/orders` | 登录 | 请求体仅 `{itemId}`；成功 HTTP 201，创建 PENDING，商品改 4 |
| GET | `/api/orders/mine` | 登录 | `{buyerOrders:[...],sellerOrders:[...]}`，只按 token 用户查询 |
| POST | `/api/orders/{id}/cancel` | 仅该订单买家 | PENDING→CANCELLED，同事务商品 4→1 |
| POST | `/api/orders/{id}/confirm` | 仅该订单卖家 | PENDING→COMPLETED，同事务商品 4→2 |
| GET | `/api/admin/users` | **仅管理员** | 用户只读列表；字段白名单 6 项 |
| GET | `/api/admin/items` | **仅管理员** | `current、size(1~100)、status(1~4)、keyword`；仅未删除商品 |
| PATCH | `/api/admin/items/{id}/status` | **仅管理员** | 请求体 `{status:1或3}`；仅 `1↔3`，受订单保护约束 |

- 管理员商品列表每条只返回：`id、title、imageUrl、price、status、categoryId、categoryName、sellerId、sellerNickname、createdAt、updatedAt`。
- 所有“我的”接口不接受 `userId、sellerId、buyerId` 作为身份依据；预约/收藏请求也无法伪造卖家或价格。
- 业务错误：参数/自己预约自己等 400/40001；用户名重复 409/40901；状态冲突 409/40902；资源不存在/已删除 404/40401；无权操作商品或订单 403/40301；需要管理员 403/40302；内部异常 500/50000（不回传堆栈）。

## 6. 数据库与 SQL 脚本

实际 MySQL 库为 `campus_market`，有 5 张业务表：`user、category、item、favorite、trade_order`；没有 Flyway/Liquibase，迁移与种子由下列脚本人工管理。

| 脚本 | 用途 | 执行口径 |
| --- | --- | --- |
| `db/schema.sql` | 全新建库核心表，已含 `item.image_url` | 仅全新空库执行 |
| `db/seed.sql` | 旧演示账号（占位哈希，不可登录）、分类、基础演示商品/订单 | 仅全新库执行一次 |
| `db/day5-add-item-image.sql` | Day 4 已有库补 `image_url` 的迁移 | 仅旧库一次性；全新建库不要执行 |
| `db/day5-demo-items.sql` | Day 5 的 24 条演示商品 | 已执行过不要再重跑 |
| `db/day6-reservation.sql` | Day 6 一次性状态机迁移：生成列、唯一索引、CHECK、状态注释 | 已在当前库执行；不要再执行 |
| `db/site-v1.0-demo-seed.sql` | site-v1.0 **只增不改、可重复**的演示种子 | 可在已有库按需执行；先看第 9 节 |

- 全新空库顺序：`schema.sql → seed.sql → day5-demo-items.sql → day6-reservation.sql →（可选）site-v1.0-demo-seed.sql`。
- 已有 Day 6 数据库：**不要重跑建表或旧种子/旧迁移**；只可按需执行新的 `site-v1.0-demo-seed.sql`。
- 本机已有真实用户和旧数据不会被重置；不要删除或清空表，不要对已有库执行“全新建库顺序”。
- 应用运行账号只需要 DML 权限；执行旧的一次性迁移才需要相应 DDL 权限。
- 上传图片在本地文件目录 `uploads/items/`；不要提交到 Git，也不要清理旧图。

## 7. 本地启动

### 前置

- Windows PowerShell、JDK 17 或更高（本项目编译目标 17；本机测试使用 Java 17，JAR 启动自检使用 Java 21）。
- MySQL 80 服务运行，`campus_market` 已按实际库状态准备好。
- Node.js/npm（本机为 Node 22.15、npm 10.9）；`frontend\node_modules` 已存在时不要重复安装/升级依赖。

### 本地配置

在 `backend/src/main/resources/application-local.properties` 由本机自行填写，文件被根 `.gitignore` 忽略，**不要提交、打印或发到聊天**。至少配置这些键（值不写进本文档）：

```properties
spring.datasource.url=<本地 JDBC 地址>
spring.datasource.username=<本地数据库用户名>
spring.datasource.password=<本地数据库密码>
spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver
campus.jwt.secret=<本地自行生成的密钥>
campus.jwt.expiration-seconds=<本地过期秒数>
```

`application.properties` 启用 `local` profile，并设置上传上限等公共配置；`mybatis-plus.configuration.log-impl` 等本地项可按本机需要填写。不要把真实密码、JWT 密钥或 token 写进 README、Git 或聊天。

### 可选方式 A：源码运行

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd spring-boot:run
```

源码方式会把本地配置复制到 `target/classes`；`mvnw.cmd package` 生成的 JAR 已通过 `maven-jar-plugin` 排除了 `application-local*.properties/yml`，不会打入本地密钥。

### 可选方式 B：打包 JAR 运行（已验证）

先停止占用 8080 的旧后端，然后从仓库根目录启动，打包 JAR 不含本地配置，必须从外部加载：

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd package
Set-Location D:\projects\campus-market
java -jar .\backend\target\backend-0.0.1-SNAPSHOT.jar --spring.config.additional-location=file:./backend/src/main/resources/application-local.properties
```

注意：`campus.upload.image-dir=uploads/items` 相对 JVM 启动时的工作目录解析。以上从仓库根目录启动时对应仓库根 `uploads/items`；如果在 `backend` 目录启动，则对应 `backend/uploads/items`。两种目录不会自动迁移，固定一种启动方式；`uploads/` 不提交 Git。

### 启动前端

首次如没有 `node_modules`，才在 frontend 目录执行一次 `npm.cmd install`；以后不要重复安装。启动：

```powershell
Set-Location D:\projects\campus-market\frontend
npm.cmd run dev
```

打开 `http://localhost:5173/`。Vite 将 `/api`、`/uploads` 代理到 `http://localhost:8080`；如 5173 已被占用，按终端实际地址访问。

## 8. 演示/测试账号

README 只说明用途和授权方式，**不提供真实密码、密码哈希或 token**。

| 账号 | 用途 | 获取/授权方式 |
| --- | --- | --- |
| `demo_seller`、`demo_buyer` | 旧种子里的展示数据归属（例如旧演示商品/订单、site-v1.0 演示种子默认归属） | 占位哈希，不能登录；不要重置它们来演示，真实验收账号自行注册 |
| 普通验收卖家/买家 | 走发布、收藏、预约、取消、确认成交 | 在 `/register` 自行注册两个专用账号；各自在独立浏览器/InPrivate 环境登录；密码由验收人保管，不进仓库/聊天 |
| 管理员验收账号 | 登录后进入 `/admin` 查看用户、商品，下架/恢复商品 | **不是种子创建**。先注册一个专用普通账号，再由本机数据库管理员在数据库中把该账号 `role` 从 `USER` 改为 `ADMIN`；不重置密码、不改其他账号。当前本机开发库已有 1 个经人工授权的管理员，用户名和登录凭据不写入 README/Git |

管理员授权只应由本机验收人明确确认后执行，示例（`<管理员ID>` 替换为注册后查到的真实 id；不要写进公共脚本）：

```sql
UPDATE `user` SET `role` = 'ADMIN'
WHERE `id` = <管理员ID> AND `role` = 'USER' AND `status` = 1;
```

回滚同理，用 `WHERE id=<管理员ID> AND role='ADMIN'` 将 `role` 设回 `USER`。授权后重新登录/刷新 `/api/user/me` 即可；前端入口依据后端确认结果出现，旧 token 的 `role` 不是授权依据。

## 9. site-v1.0 演示种子

文件：`db/site-v1.0-demo-seed.sql`。特性：**只插入缺失行，不 UPDATE/DELETE/ALTER/TRUNCATE，不插入或修改账号，不创建管理员，不创建 PENDING**。依赖旧种子的 `demo_seller`、`demo_buyer` 和四个分类；这些不存在时对应插入跳过/为 0，不会破坏旧数据。

| 首次正常执行新增 | 内容 |
| --- | --- |
| 4 条演示商品 | 2 条 `在售(1)`（概率论复习笔记、充电宝）、1 条 `已下架(3)`（羽毛球手胶）、1 条 `已售出(2)`（台灯） |
| 1 条已完成订单 | `demo_buyer → demo_seller`，归属“已售出”的台灯，状态 `COMPLETED(2)`，价格用插入后的 `item.price` 快照 |
| 1 条收藏 | `demo_buyer` 收藏“在售”的充电宝 |
| 第二次及以后执行 | 不新增任何行；仍是 4 条演示商品、1 条已完成订单、1 条收藏 |

不会改变现有商品/订单/用户/角色，也不会把任何成交商品或已预约商品改回在售。首次执行后用 SQL 汇总可看到：商品按状态 `1=2、2=1、3=1`；已完成订单 1；收藏 1。重复执行结果相同。

在你的数据库和配置确认无误后，若要实际应用（由你本人决定并执行或另行明确授权；不要把密码写到命令行）：

```powershell
Set-Location D:\projects\campus-market
$mysql = 'D:\MySQL\MySQL Server 8.0\bin\mysql.exe'
$seed = Get-Content -Raw -Encoding UTF8 .\db\site-v1.0-demo-seed.sql
& $mysql --protocol=TCP --host=127.0.0.1 --port=3306 -u '<你的数据库用户名>' -p --default-character-set=utf8mb4 --database=campus_market --table "--execute=$seed"
```

当前交付自检只在事务内执行该脚本两次后 `ROLLBACK`，**未直接写入真实库**；真实库中 `【v1.0演示】` 商品当前为 0 条。执行前请先确认所连的是本地验收库。

## 10. 测试与构建

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd test
.\mvnw.cmd package

Set-Location D:\projects\campus-market\frontend
npm.cmd run build
```

2026-12-28 最后自检结果：

- 后端 `mvnw.cmd package`：退出码 0，`BUILD SUCCESS`，**46 个测试，0 failures、0 errors、0 skipped**。含 JWT/权限/字段最小化、商品/图片/收藏、并发预约/取消/确认、管理员商品状态边界、管理员下架 vs 买家预约竞态，以及注册登录→带图发布→搜索→详情→收藏→预约→取消→再次预约→卖家确认→管理员对另一件在售商品下架/恢复的 `FullChainRegressionIntegrationTest`。
- 测试会临时创建 `t6/t7` 等专用测试数据；`@Transactional` 测试自动回滚，并发测试在 `finally` 只删除自己记录的主键；上传测试图只写入 `backend/target/test-uploads`（被忽略）。不会清库、重置真实账号密码或修改旧数据。
- 前端 `npm.cmd run build`：退出码 0，1681 个模块，JS 约 1.22 MB、CSS 约 375 kB；有单个 chunk 超过 500 kB 的非阻塞警告。
- JAR：`backend/target/backend-0.0.1-SNAPSHOT.jar`，用 `jar tf` 只读核对只有 `BOOT-INF/classes/application.properties`，没有 `application-local*.properties/yml`。
- 隔离启动自检：在 18080 启动打包 JAR，公开 `/api/items` 200、`/api/categories` 200、未登录/伪 token 访问 `/api/admin/users` 401；自检后进程已停止，未替换正在运行的 8080/5173 进程。
- 管理员真实账号的最终浏览器验收、JS 单文件构建警告和前端无自动测试属于已记录边界；详见下一节。

## 11. 页面入口

| 路径 | 页面/用途 |
| --- | --- |
| `/` | 商品列表、搜索、分类/状态/价格筛选、排序、分页 |
| `/register`、`/login` | 注册、登录 |
| `/items/new`、`/items/:id/edit` | 发布商品、编辑自己的在售/下架商品 |
| `/items/:id` | 商品详情、收藏、预约、买家取消、卖家确认成交、卖家编辑/下架/删除 |
| `/me` | 我的主页/当前公开资料 |
| `/me/favorites` | 我的收藏 |
| `/me/orders` | 我的预约（我预约的 / 我收到的），待确认可取消/确认 |
| `/me/items` | 我的发布 |
| `/admin` | **仅管理员**：用户只读列表、商品管理、商品在售↔下架、已预约/已售出只读 |

## 12. 已知问题与边界

1. **JWT 无状态**：未实现单会话、服务端登出吊销、刷新 token；退出登录只清浏览器本地状态，旧 token 到期前仍可能有效。账号停用/降权后管理接口下一次请求按数据库拒绝，但已签发 token 本身仍可能访问其他普通登录接口，直到失效。
2. **同源 localStorage 共享**：同一浏览器同一地址的多个标签页共享登录状态；需同时演示买家/卖家时使用另一个浏览器、InPrivate 或 `localhost` / `127.0.0.1` 两个来源。没有 WebSocket，另一身份操作后当前页需刷新。
3. **管理员范围刻意最小**：用户列表只读，不能禁用用户/改角色/重置密码；商品只可 `1↔3`，不管理订单、无审计日志/管理图表。角色变更后导航入口需刷新或重新登录才显示，权限检查仍由后端实时完成。
4. **前端单 chunk 约 1.22 MB**：Vite 提示超过 500 kB；不阻塞构建/功能，今天不做路由懒加载或代码分割优化。
5. **前端没有自动测试**：以后端 46 个自动化测试 + `npm run build` + 验收人浏览器全链路为准；自动化测试不能替代验收人的最终验收。
6. **上传目录依赖启动工作目录**：文件系统本地存储，无对象存储/多实例共享，也未清理被更换/删除商品留下的孤儿图片；`uploads/` 不进 Git。源码运行与 JAR 运行的相对目录差异见第 7 节。
7. **打包 JAR 不包含本地配置**：这是有意的密钥保护；运行时必须通过 `--spring.config.additional-location` 等外部方式提供 `application-local.properties`，缺少配置无法启动是预期行为。
8. **数据库迁移手工执行**：没有 Flyway/Liquibase，旧脚本是一次性的，重跑/清库风险由操作者控制；当前开发库与旧数据不得清空重置。
9. **演示账号不可登录**：`demo_seller`/`demo_buyer` 只是旧数据占位；没有内置默认管理员密码或通用验收密码，不能把真实凭据写入 README/Git。
10. **无真实支付/短信/物流/退款/仲裁**：成交只是校园线下交易意向确认；无定时取消、评论、关注、消息推送、Agent、Redis 等。

## 13. 后续计划（不在 site-v1.0 范围）

- 鉴权与账号：可撤销会话/refresh token、登录限流、管理员审计、用户禁用与角色管理界面。
- 订单/预约：过期自动取消（定时任务）、通知/消息、管理端订单查询与售后仲裁。
- 交易安全：真实支付/担保交易、举报与内容审核、敏感信息脱敏和接口限流。
- 前端：路由懒加载/拆包、组件与端到端自动化测试、响应式/可访问性打磨；引入新的 UI 或图表只在下一版本评估。
- 运维：对象存储/CDN 管理图片、孤儿文件清理、备份恢复演练、Docker/CI/CD 优化与可观测性；不在今天扩展。

## 14. 发布与验收口径

- 计划本地发布标识：`site-v1.0`（由验收人完成最终确认后才提交并打本地 tag；不自动 push）。
- P0 必须现场走通：注册/登录 → 带图发布 → 搜索 → 详情 → 收藏 → 预约 → 取消 → 再次预约 → 卖家确认成交 → 管理员对**另一件仍在售商品**下架/恢复；成交商品保持 `已售出(2)`，旧订单/旧账号不被破坏。
- 管理权限必须实测：未登录 401、普通用户 403/40302、启用管理员 200；非管理员前端看不到入口且直接访问 `/admin` 不进入管理页。
- 后端 `mvnw.cmd package` 与前端 `npm run build` 均成功；构建警告、未做事项和验收结果以最终报告如实记录，未通过项优先修复。


## 15. agent-service（Day 8 独立 Agent 服务）

> 独立于后端/前端的新服务，只读调用 Spring Boot 公开接口；不修改商城业务、数据库结构或前端。

### 15.1 功能

- `GET /health`：健康检查。
- `POST /api/agent/chat`：单轮对话，请求体 `{"message":"..."}`，返回 `{"answer":"...","tool_trace":[...]}`。
- 两个只读工具：`search_items`（搜索商品）、`get_item_detail`（商品详情），通过 HTTP 调用 `/api/items`、`/api/items/{id}`。
- 不开放任何写操作（发布/收藏/预约/管理）；不做会话持久化、登录接入、RAG、流式。

### 15.2 目录

```text
agent-service\
├─ app\
│  ├─ main.py       FastAPI 入口（/health、/api/agent/chat）
│  ├─ config.py     读取 .env
│  ├─ llm.py        OpenAI 兼容 ChatModel
│  ├─ tools.py      两个只读工具
│  └─ agent.py      create_agent 组装 Agent
├─ requirements.txt
├─ .env.example
├─ .gitignore
└─ check_model.py / check_tools.py
```

### 15.3 环境准备

- Python 3.11/3.12；本机用 `py -3.12`（不要用全局 `python`，它可能是 3.10）。
- 首次创建虚拟环境并安装依赖：

```powershell
Set-Location D:\projects\campus-market\agent-service
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

- 若 PyPI 下载慢/失败，改用镜像：`.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/`。

### 15.4 环境变量

复制 `.env.example` 为 `.env` 并填写（`.env` 被忽略，绝不提交）：

```bash
OPENAI_API_KEY=<你的 OpenAI 兼容服务密钥>
OPENAI_BASE_URL=<服务地址，例如 https://api.deepseek.com>
OPENAI_MODEL=<模型名，例如 deepseek-v4-flash>
OPENAI_TIMEOUT=60
BACKEND_BASE_URL=http://localhost:8080
```

### 15.5 启动

先启动后端（工具依赖它）：

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd spring-boot:run
```

再启动 agent-service（另开窗口）：

```powershell
Set-Location D:\projects\campus-market\agent-service
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 15.6 调用示例

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/agent/chat -ContentType 'application/json' -Body '{"message":"hello"}'
```

### 15.7 验收命令

- `.\.venv\Scripts\python.exe check_model.py`：验证模型连通（区分缺变量/鉴权失败/模型名错误/超时/网络失败）。
- `.\.venv\Scripts\python.exe check_tools.py`：验证两个只读工具（含空结果、存在、不存在分支）。

### 15.8 常见错误

| 现象 | 处理 |
| --- | --- |
| 缺 `OPENAI_*` 变量 | 配置 `.env`，并确认在 agent-service 目录启动 |
| 鉴权失败 401/403 | `OPENAI_API_KEY` 错误 |
| 模型名错误 404 | `OPENAI_MODEL` 不对；DeepSeek 旧名 `deepseek-chat`/`deepseek-reasoner` 已停用，用 `deepseek-v4-flash`/`deepseek-v4-pro` |
| 连不上后端 | Spring Boot 未启动，或 `BACKEND_BASE_URL` 不对 |
| `java -jar` 报 `campus.jwt.secret` 解析失败 | JAR 有意排除本地密钥配置，改用 `.\mvnw.cmd spring-boot:run` |

# 校园二手交易平台（Campus Market）

当前完成到 Day 5：在 Day 4 的注册、登录、JWT、`GET /api/user/me` 基础上，补齐了分类、商品筛选搜索与公开详情、带图发布与编辑、上下架/状态变更、商品所有权校验，以及对应的 Vue 3 页面。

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
- `api/campus-market-items.postman_collection.json`：Day 2 商品接口验收集合（历史版本）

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
| POST | `/api/items/images` | 是 | `multipart/form-data` 的 `file` 字段，上传单张图片 |
| POST | `/api/items` | 是 | 发布；卖家来自 JWT，请求体不含 `sellerId` |
| PUT | `/api/items/{id}` | 是，仅发布者 | 修改分类、标题、描述、价格、图片；不含 `status` |
| PATCH | `/api/items/{id}/status` | 是，仅发布者 | 请求体 `{ "status": 1 }`，1 在售、2 已售出、3 已下架 |
| DELETE | `/api/items/{id}` | 是，仅发布者 | 逻辑删除 |

`GET /api/items` 支持的查询参数：

- `current` 默认 1，`size` 默认 10、范围 1～100。
- `categoryId`、`status`、`keyword`；`keyword` 同时匹配标题和描述。
- `minPrice`、`maxPrice`：包含边界；不能为负，且 `minPrice <= maxPrice`。
- `sort`：`latest`（默认）、`priceAsc`、`priceDesc`；其他值返回 HTTP 400、`code=40001`。

其他接口约定：

- 无 token、token 格式错误、签名错误或过期：HTTP 401、`code=40100`。
- 已登录但不是商品发布者：HTTP 403、`code=40301`；商品不存在或已删除：HTTP 404、`code=40401`。
- `imageUrl` 只能是上传接口返回的 `/uploads/items/<uuid>.jpg|png`，且文件必须存在；编辑时不传表示保留旧图，暂不支持清空图片。
- 上传只接受经过内容识别和解码的真实 JPEG/PNG，单张不超过 5MB；文件名使用 UUID，不使用原始文件名。
- 卖家公开信息只包含 `id`、`nickname`，不返回密码哈希、手机号、登录名等敏感字段。

## 本地启动

1. 确认本机 MySQL80 服务正在运行。
2. 选择数据脚本：
   - 全新数据库：依次执行 `db/schema.sql`、`db/seed.sql`、`db/day5-demo-items.sql`。全新建库的 `schema.sql` 已有 `image_url`，不要执行一次性迁移。
   - 已有 Day 4 数据库：先按已确认的方案执行一次 `db/day5-add-item-image.sql`，再按需执行 `db/day5-demo-items.sql`。`day5-demo-items.sql` 有同卖家同标题的防重复条件。
   - 已有数据不要重跑整份建表或旧种子脚本。
3. 在 `backend/src/main/resources/application-local.properties` 配置数据库连接和 JWT。该文件已被忽略，不要提交或发到聊天中。
4. 启动后端：

   ```powershell
   Set-Location D:\projects\campus-market\backend
   .\mvnw.cmd spring-boot:run
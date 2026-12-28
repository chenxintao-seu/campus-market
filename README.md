# 校园二手交易平台（Campus Market）

当前完成到 Day 4：在注册能力之上，完成了登录、JWT 签发与验签、Spring MVC 认证拦截器、ThreadLocal 当前用户、`GET /api/user/me`，以及 Vue 3 前端的注册、登录和路由守卫联动。

## 技术栈

- Java 17（Maven 编译目标 17）
- Spring Boot 3.5.16、Maven Wrapper 3.10.2
- MyBatis-Plus 3.5.19、MySQL 8
- JJWT 0.13.0、spring-security-crypto（BCrypt；未启用完整 Spring Security）
- Vue 3.5、Vite 8、Element Plus 2、Axios 1、Vue Router 4

## 目录

- `backend/`：Spring Boot 后端
- `frontend/`：Vue 3 前端
- `db/schema.sql`：建库、建表、索引和外键（含 `user.role`）
- `db/seed.sql`：本地演示数据（只用于学习）
- `api/campus-market-items.postman_collection.json`：Day 2 商品接口验收集合

## 认证接口

| 方法 | 路径 | 是否需要 token | 说明 |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | 否 | 注册；成功返回 HTTP 201 |
| POST | `/api/auth/login` | 否 | 登录；成功返回 `data.token` 和公开用户信息 |
| GET | `/api/user/me` | 是 | 请求头带 `Authorization: Bearer <token>` |

- 登录失败统一返回 HTTP 401、`code=40101`、`message=用户名或密码错误`。
- 无 token、token 格式错误、签名错误或过期，统一返回 HTTP 401、`code=40100`。
- `/api/auth/login`、`/api/auth/register`、`/api/hello`、`/api/items`、`/api/items/**` 当前不需要 token；其余 `/api/**` 走 JWT 拦截器。
- JWT 只放用户 id（`sub`）、`username`、`role`、`iat`、`exp`，不放密码哈希。

## 本地启动

1. 确认本机 MySQL80 服务正在运行。
2. 首次建库时按顺序执行 `db/schema.sql`、`db/seed.sql`。已有数据库不要重跑整份建表或种子脚本。
3. 在 `backend/src/main/resources/application-local.properties` 配置本地连接和 JWT。该文件已被 `.gitignore` 忽略，不能提交，也不要贴到聊天里：

   ```properties
   spring.datasource.url=jdbc:mysql://localhost:3306/campus_market?useUnicode=true&characterEncoding=UTF-8&serverTimezone=Asia/Shanghai&useSSL=false&allowPublicKeyRetrieval=true
   spring.datasource.username=campus_app
   spring.datasource.password=<本地数据库密码>
   spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver
   campus.jwt.secret=<32 个随机字节的 Base64>
   campus.jwt.expiration-seconds=7200
   ```

4. 启动后端：

   ```powershell
   Set-Location D:\projects\campus-market\backend
   .\mvnw.cmd spring-boot:run
   ```

5. 另开一个 PowerShell 启动前端：

   ```powershell
   Set-Location D:\projects\campus-market\frontend
   npm install
   npm run dev
   ```

   浏览器打开 `http://localhost:5173`。Vite 会把 `/api` 代理到 `http://localhost:8080`。

## 测试

```powershell
Set-Location D:\projects\campus-market\backend
.\mvnw.cmd test
Set-Location D:\projects\campus-market\frontend
npm run build
```

后端当前 15 个 JUnit 测试通过；前端以 Vite 生产构建和浏览器联调作为验收。

## 说明

- `campus_app` 数据库账号只有增删改查权限；`ALTER TABLE` 这类迁移由管理员账号单独执行。
- 退出登录会清除浏览器中的 token 和用户状态；当前没有刷新 token 或服务端 token 黑名单，Day 4 不包含管理员权限系统。

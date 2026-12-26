\# 校园二手交易平台（Campus Market）



当前完成到 Day 2：MySQL 核心表与演示数据、MySQL 基础 SQL 与索引学习、MyBatis-Plus 商品 CRUD 和分页接口。



\## 当前技术栈



\- Java 17（项目编译目标 17）

\- Spring Boot 3.5.16、Maven Wrapper（Maven 3.10.2）

\- Spring Web、Jakarta Validation

\- MyBatis-Plus 3.5.19（`mybatis-plus-spring-boot3-starter` + `mybatis-plus-jsqlparser`）

\- MySQL 8.0.41

\- Postman Collection v2.1（可导入 Apifox）



前端、Redis、登录、订单和收藏业务留到后续计划，尚未实现。



\## 目录



\- `backend/`：Spring Boot 后端

\- `db/schema.sql`：建库、建表、索引和外键

\- `db/seed.sql`：本地演示数据（只用于学习）

\- `db/day2-practice.sql`：Day 2 手写 SQL 练习

\- `api/campus-market-items.postman\_collection.json`：商品接口验收集合



\## 本地启动



1\. 确认 MySQL80 服务正在运行。

2\. 在本地 MySQL 中依次执行 `db/schema.sql`、`db/seed.sql`（用于首次建库；不要重复执行 seed）。

3\. 在 `backend/src/main/resources/application-local.properties` 配置本地连接（该文件已被 .gitignore 忽略，不能提交）：



&#x20;  ```properties

&#x20;  spring.datasource.url=jdbc:mysql://localhost:3306/campus\_market?useUnicode=true\&characterEncoding=UTF-8\&serverTimezone=Asia/Shanghai\&useSSL=false\&allowPublicKeyRetrieval=true

&#x20;  spring.datasource.username=campus\_app

&#x20;  spring.datasource.password=<自己的本地密码>

&#x20;  spring.datasource.driver-class-name=com.mysql.cj.jdbc.Driver

&#x20;  mybatis-plus.configuration.log-impl=org.apache.ibatis.logging.stdout.StdOutImpl

&#x20;  server.error.include-message=always


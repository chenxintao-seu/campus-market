-- Day 6 预约成交状态机：只执行一次；执行前先备份 item、trade_order。
-- 不新建表、不删除数据，也不修改 item 的存量 status 值。
USE `campus_market`;
SET NAMES utf8mb4;

-- 1. 保留 1/2/3 的原含义，新增 4=已预约。TINYINT 原类型不变。
ALTER TABLE `item`
  MODIFY COLUMN `status` TINYINT NOT NULL DEFAULT 1
  COMMENT '1在售，2已售出，3已下架，4已预约';

-- 2. 明确新口径：只使用 0、2、3；1 是停用的历史“待交付”，不参与新流程。
ALTER TABLE `trade_order`
  MODIFY COLUMN `status` TINYINT NOT NULL DEFAULT 0
  COMMENT '0待确认(PENDING)，1历史待交付(停用)，2已完成(COMPLETED)，3已取消(CANCELLED)';

-- 3. 只有 PENDING 的订单产生占用值；唯一索引允许任意多个 NULL，因此同一商品可以
--    留下多条已取消/已完成记录，但最多只能有一条 PENDING。
--    同时从数据库层禁止买家与卖家是同一用户。
ALTER TABLE `trade_order`
  ADD COLUMN `pending_item_id` BIGINT UNSIGNED
    GENERATED ALWAYS AS (CASE WHEN `status` = 0 THEN `item_id` ELSE NULL END) STORED
    COMMENT '待确认预约占用键：status=0时为item_id，否则为NULL'
    AFTER `status`,
  ADD UNIQUE KEY `uk_trade_order_pending_item` (`pending_item_id`),
  ADD CONSTRAINT `chk_trade_order_not_self` CHECK (`buyer_id` <> `seller_id`);

-- 迁移后只读验收。
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA,
       GENERATION_EXPRESSION, COLUMN_COMMENT
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'trade_order'
  AND COLUMN_NAME IN ('status', 'pending_item_id')
ORDER BY ORDINAL_POSITION;

SELECT INDEX_NAME, NON_UNIQUE, COLUMN_NAME
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'trade_order'
  AND INDEX_NAME = 'uk_trade_order_pending_item';

SELECT CONSTRAINT_NAME, CHECK_CLAUSE
FROM information_schema.CHECK_CONSTRAINTS
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND CONSTRAINT_NAME = 'chk_trade_order_not_self';

SELECT COUNT(*) AS item_rows,
       SUM(deleted = 0) AS active_items,
       SUM(deleted = 0 AND status = 1) AS on_sale,
       SUM(deleted = 0 AND status = 2) AS sold,
       SUM(deleted = 0 AND status = 3) AS off_shelf
FROM `item`;

SELECT id, buyer_id, seller_id, item_id, price, status, pending_item_id
FROM `trade_order`
ORDER BY id;

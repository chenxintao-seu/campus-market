-- CampusTrade site-v1.0 演示种子：只增不改，可重复执行。
-- 前置条件：已执行到 Day 6 的库结构，且存在 demo_seller、demo_buyer 和原种子分类。
-- 不会新增/修改账号，不会重置密码，不会创建管理员，不会生成 PENDING 预约。
-- 第一次正常执行新增 4 条演示商品、1 条已完成订单、1 条收藏；重复执行不新增。

USE `campus_market`;
SET NAMES utf8mb4;

SET @demo_seller_id := (
  SELECT `id` FROM `user` WHERE `username` = 'demo_seller' LIMIT 1
);
SET @demo_buyer_id := (
  SELECT `id` FROM `user` WHERE `username` = 'demo_buyer' LIMIT 1
);

START TRANSACTION;

INSERT INTO `item`
  (`seller_id`, `category_id`, `title`, `description`, `price`, `status`, `deleted`, `created_at`, `updated_at`)
SELECT
  @demo_seller_id,
  c.`id`,
  s.`title`,
  s.`description`,
  s.`price`,
  s.`status`,
  0,
  DATE_SUB(NOW(), INTERVAL s.`age_minutes` MINUTE),
  DATE_SUB(NOW(), INTERVAL s.`age_minutes` MINUTE)
FROM (
  SELECT '教材' AS `category_name`,
         '【v1.0演示】概率论期末复习笔记' AS `title`,
         '【v1.0演示】课程重点和例题整理，纸质版，适合期末复习。' AS `description`,
         CAST(15.80 AS DECIMAL(10, 2)) AS `price`, 1 AS `status`, 50 AS `age_minutes`
  UNION ALL
  SELECT '数码', '【v1.0演示】九成新便携充电宝',
         '【v1.0演示】10000mAh，宿舍备用，功能正常。', 59.00, 1, 120
  UNION ALL
  SELECT '运动', '【v1.0演示】羽毛球手胶三件装',
         '【v1.0演示】未拆封，适合入门球拍更换。', 9.90, 3, 240
  UNION ALL
  SELECT '生活用品', '【v1.0演示】二手宿舍护眼台灯（已成交）',
         '【v1.0演示】三档调光正常，此条仅作已完成订单和已售出状态展示。', 28.00, 2, 1440
) AS s
JOIN `category` AS c
  ON c.`name` = s.`category_name` AND c.`status` = 1
WHERE @demo_seller_id IS NOT NULL
  AND (s.`status` <> 2 OR @demo_buyer_id IS NOT NULL)
  AND NOT EXISTS (
    SELECT 1
    FROM `item` AS existing
    WHERE existing.`seller_id` = @demo_seller_id
      AND existing.`title` = s.`title`
  );

INSERT INTO `favorite` (`user_id`, `item_id`, `created_at`)
SELECT
  @demo_buyer_id,
  i.`id`,
  DATE_SUB(NOW(), INTERVAL 10 MINUTE)
FROM `item` AS i
WHERE @demo_buyer_id IS NOT NULL
  AND i.`seller_id` = @demo_seller_id
  AND i.`deleted` = 0
  AND i.`title` = '【v1.0演示】九成新便携充电宝'
  AND NOT EXISTS (
    SELECT 1
    FROM `favorite` AS existing_favorite
    WHERE existing_favorite.`user_id` = @demo_buyer_id
      AND existing_favorite.`item_id` = i.`id`
  )
ORDER BY i.`id`
LIMIT 1;

INSERT INTO `trade_order`
  (`buyer_id`, `seller_id`, `item_id`, `price`, `status`, `created_at`, `updated_at`)
SELECT
  @demo_buyer_id,
  @demo_seller_id,
  i.`id`,
  i.`price`,
  2,
  DATE_SUB(NOW(), INTERVAL 30 MINUTE),
  DATE_SUB(NOW(), INTERVAL 30 MINUTE)
FROM `item` AS i
WHERE @demo_buyer_id IS NOT NULL
  AND i.`seller_id` = @demo_seller_id
  AND i.`deleted` = 0
  AND i.`title` = '【v1.0演示】二手宿舍护眼台灯（已成交）'
  AND i.`status` = 2
  AND NOT EXISTS (
    SELECT 1
    FROM `trade_order` AS existing_order
    WHERE existing_order.`item_id` = i.`id`
      AND existing_order.`status` = 2
  )
ORDER BY i.`id`
LIMIT 1;

COMMIT;

SELECT `status`, COUNT(*) AS `demo_item_rows`
FROM `item`
WHERE `seller_id` = @demo_seller_id
  AND `title` LIKE '【v1.0演示】%'
GROUP BY `status`
ORDER BY `status`;

SELECT COUNT(*) AS `demo_completed_order_rows`
FROM `trade_order` AS o
JOIN `item` AS i ON i.`id` = o.`item_id`
WHERE i.`seller_id` = @demo_seller_id
  AND i.`title` LIKE '【v1.0演示】%'
  AND o.`status` = 2;

SELECT COUNT(*) AS `demo_favorite_rows`
FROM `favorite` AS f
JOIN `item` AS i ON i.`id` = f.`item_id`
WHERE i.`seller_id` = @demo_seller_id
  AND i.`title` LIKE '【v1.0演示】%';


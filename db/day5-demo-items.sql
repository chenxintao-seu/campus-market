-- Day 5 演示商品：只新增 item，不修改任何账号。
-- 建议使用 UTF-8 保存，并用 mysql --default-character-set=utf8mb4 执行。
USE `campus_market`;
SET NAMES utf8mb4;

SET @demo_seller_id := (
  SELECT `id` FROM `user` WHERE `username` = 'demo_seller' LIMIT 1
);
SELECT @demo_seller_id AS demo_seller_id;

START TRANSACTION;

INSERT INTO `item`
  (`seller_id`, `category_id`, `title`, `description`, `price`, `status`, `created_at`, `updated_at`)
SELECT
  @demo_seller_id,
  c.`id`,
  s.`title`,
  s.`description`,
  s.`price`,
  s.`status`,
  DATE_SUB(NOW(), INTERVAL s.`age_hours` HOUR),
  DATE_SUB(NOW(), INTERVAL s.`age_hours` HOUR)
FROM (
  SELECT 1 AS `seq`, 1 AS `category_id`,
         '概率论与数理统计 浙大第四版' AS `title`,
         '浙大版教材，重点章节有少量铅笔笔记，不影响阅读。' AS `description`,
         CAST(21.00 AS DECIMAL(10, 2)) AS `price`, 1 AS `status`, 3 AS `age_hours`
  UNION ALL SELECT 2, 1, '新概念英语第二册（旧版）', '课文和单词表完整，适合自学或补基础。', 12.50, 1, 10
  UNION ALL SELECT 3, 1, '计算机组成原理复习资料', '课程复习讲义和习题整理，装订成册，无缺页。', 9.90, 1, 18
  UNION ALL SELECT 4, 1, '日语初级教材两册', '日语初级教材上下两册，内容完整。', 30.00, 2, 5
  UNION ALL SELECT 5, 1, '考研政治精讲精练', '知识点框架完整，适合第一轮复习。', 25.00, 2, 14
  UNION ALL SELECT 6, 1, '大学物理实验报告册', '空白实验报告册，适合大学物理实验课使用。', 5.00, 3, 22
  UNION ALL SELECT 7, 2, 'iPad 第 9 代 64G WiFi', '日常上网课和追剧，屏幕无划痕，电池健康良好，带原装充电头。', 1350.00, 1, 1
  UNION ALL SELECT 8, 2, '索尼 WH-1000XM4 头戴耳机', '降噪正常，耳罩无破损，附收纳盒。', 680.00, 2, 4
  UNION ALL SELECT 9, 2, '罗技 G304 无线鼠标', '轻量无线鼠标，按键和滚轮正常，附 USB 接收器。', 110.00, 1, 8
  UNION ALL SELECT 10, 2, '华为手环 7', '睡眠和心率监测正常，配黑色硅胶表带。', 85.00, 1, 12
  UNION ALL SELECT 11, 2, '三星 64G 内存卡', '闲置存储卡，读写正常，适合相机或手机扩容。', 25.00, 1, 16
  UNION ALL SELECT 12, 2, '显示器支架 单屏款', '桌面夹持式单屏支架，承重稳定。', 59.00, 3, 24
  UNION ALL SELECT 13, 3, '李宁羽毛球拍 单支', '拍框无磕碰，手胶已换新，适合入门练习。', 95.00, 1, 2
  UNION ALL SELECT 14, 3, 'Keep 瑜伽垫 加厚款', '使用次数不多，已清洁，附收纳绑带。', 35.00, 1, 6
  UNION ALL SELECT 15, 3, '美利达骑行头盔', '尺码 M，内衬可拆洗，没有摔过。', 78.00, 1, 11
  UNION ALL SELECT 16, 3, '阿迪达斯足球 5号', '草地和塑胶场地均可使用，球面有正常使用痕迹。', 60.00, 2, 9
  UNION ALL SELECT 17, 3, '宿舍健身弹力带三件套', '三种阻力，收纳袋齐全，适合宿舍拉伸训练。', 15.00, 1, 17
  UNION ALL SELECT 18, 3, '轮滑鞋 40 码', '刀架和轮子正常，鞋面有磨损。', 120.00, 3, 23
  UNION ALL SELECT 19, 4, '宿舍护眼台灯', '三档色温，夹桌款，插电使用正常。', 32.00, 1, 7
  UNION ALL SELECT 20, 4, '小型加湿器', '宿舍桌面用，水箱无漏水，附电源线。', 28.00, 1, 13
  UNION ALL SELECT 21, 4, '电热水壶 1.5L', '加热正常，有自动断电，内胆已除垢。', 40.00, 2, 15
  UNION ALL SELECT 22, 4, '自动折叠雨伞', '黑胶防晒，开合正常，一把装。', 18.00, 1, 19
  UNION ALL SELECT 23, 4, '桌面收纳架', '塑料多层收纳架，可放书和文具，成色好。', 12.00, 1, 20
  UNION ALL SELECT 24, 4, '陶瓷马克杯套装', '两只装带杯盖，闲置下架。', 20.00, 3, 21
) AS s
JOIN `category` AS c
  ON c.`id` = s.`category_id` AND c.`status` = 1
WHERE @demo_seller_id IS NOT NULL
  AND NOT EXISTS (
    SELECT 1
    FROM `item` AS existing
    WHERE existing.`seller_id` = @demo_seller_id
      AND existing.`title` = s.`title`
  );

SELECT ROW_COUNT() AS inserted_rows;

COMMIT;

SELECT COUNT(*) AS active_total,
       SUM(status = 1) AS on_sale,
       SUM(status = 2) AS sold,
       SUM(status = 3) AS off_shelf
FROM `item`
WHERE `deleted` = 0;

SELECT `category_id`,
       COUNT(*) AS total,
       SUM(`status` = 1) AS on_sale,
       SUM(`status` = 2) AS sold,
       SUM(`status` = 3) AS off_shelf
FROM `item`
WHERE `deleted` = 0
GROUP BY `category_id`
ORDER BY `category_id`;

SELECT MIN(`price`) AS min_price, MAX(`price`) AS max_price
FROM `item`
WHERE `deleted` = 0;
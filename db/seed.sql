-- 仅用于本地学习的演示数据，只运行一次。
-- 这里的 password_hash 只是占位文本，不是可用密码哈希；今天不实现登录。
USE `campus_market`;
SET NAMES utf8mb4;

START TRANSACTION;

INSERT INTO `user` (`username`, `password_hash`, `nickname`, `phone`, `status`) VALUES
  ('demo_seller', 'DEMO_ONLY_NOT_A_REAL_PASSWORD_HASH', '演示卖家', NULL, 1),
  ('demo_buyer',  'DEMO_ONLY_NOT_A_REAL_PASSWORD_HASH', '演示买家', NULL, 1);

SET @seller_id := (SELECT `id` FROM `user` WHERE `username` = 'demo_seller' LIMIT 1);
SET @buyer_id  := (SELECT `id` FROM `user` WHERE `username` = 'demo_buyer' LIMIT 1);

INSERT INTO `category` (`name`, `sort_order`, `status`) VALUES
  ('教材', 10, 1),
  ('数码', 20, 1),
  ('运动', 30, 1),
  ('生活用品', 40, 1);

SET @cat_textbook := (SELECT `id` FROM `category` WHERE `name` = '教材' LIMIT 1);
SET @cat_digital  := (SELECT `id` FROM `category` WHERE `name` = '数码' LIMIT 1);
SET @cat_sports   := (SELECT `id` FROM `category` WHERE `name` = '运动' LIMIT 1);

INSERT INTO `item`
  (`seller_id`, `category_id`, `title`, `description`, `price`, `status`, `deleted`, `created_at`, `updated_at`)
VALUES
  (@seller_id, @cat_textbook, '高等数学 同济第七版 上册', '有少量笔记，不影响阅读', 28.00, 1, 0, NOW() - INTERVAL 1 DAY, NOW() - INTERVAL 1 DAY),
  (@seller_id, @cat_textbook, '大学英语四级真题解析', '只做过两套题', 18.50, 1, 0, NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 2 DAY),
  (@seller_id, @cat_textbook, '线性代数 同济第六版', '封面轻微磨损', 22.00, 1, 0, NOW() - INTERVAL 3 DAY, NOW() - INTERVAL 3 DAY),
  (@seller_id, @cat_textbook, '考研英语词汇书', '已售出，用作订单示例', 35.00, 2, 0, NOW() - INTERVAL 10 DAY, NOW() - INTERVAL 10 DAY),
  (@seller_id, @cat_digital, '罗技 M330 无线鼠标', '功能正常，含接收器', 69.00, 1, 0, NOW() - INTERVAL 4 DAY, NOW() - INTERVAL 4 DAY),
  (@seller_id, @cat_digital, 'Kindle 青春版 8G', '屏幕无划痕，电池正常', 299.00, 1, 0, NOW() - INTERVAL 5 DAY, NOW() - INTERVAL 5 DAY),
  (@seller_id, @cat_digital, '小米蓝牙音箱', '正常使用痕迹', 89.00, 1, 0, NOW() - INTERVAL 6 DAY, NOW() - INTERVAL 6 DAY),
  (@seller_id, @cat_digital, '旧款机械键盘', '已下架，不再出售', 150.00, 3, 0, NOW() - INTERVAL 20 DAY, NOW() - INTERVAL 20 DAY),
  (@seller_id, @cat_sports, '斯伯丁篮球 七成新', '正常使用，已充气', 80.00, 1, 0, NOW() - INTERVAL 7 DAY, NOW() - INTERVAL 7 DAY),
  (@seller_id, @cat_sports, '迪卡侬羽毛球拍一对', '两支装，送羽毛球三个', 55.00, 1, 0, NOW() - INTERVAL 8 DAY, NOW() - INTERVAL 8 DAY);

SET @item_math := (SELECT `id` FROM `item` WHERE `title` = '高等数学 同济第七版 上册' LIMIT 1);
SET @item_mouse := (SELECT `id` FROM `item` WHERE `title` = '罗技 M330 无线鼠标' LIMIT 1);
SET @item_sold := (SELECT `id` FROM `item` WHERE `title` = '考研英语词汇书' LIMIT 1);

INSERT INTO `favorite` (`user_id`, `item_id`) VALUES
  (@buyer_id, @item_math),
  (@buyer_id, @item_mouse);

INSERT INTO `trade_order` (`buyer_id`, `seller_id`, `item_id`, `price`, `status`) VALUES
  (@buyer_id, @seller_id, @item_sold, 35.00, 2);

COMMIT;
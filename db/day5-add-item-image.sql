-- Day 5: 商品单图。只对现有数据库执行一次，不更新旧数据。
ALTER TABLE `item`
  ADD COLUMN `image_url` VARCHAR(255) NULL
  COMMENT '商品主图的相对访问路径'
  AFTER `description`;
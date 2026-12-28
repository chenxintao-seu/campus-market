-- ============================================================
-- campus-market Day 2 核心表结构
-- MySQL 8.0+ / InnoDB / utf8mb4
-- 这是首次建库脚本，不包含任何 DROP 语句。
-- ============================================================

CREATE DATABASE IF NOT EXISTS `campus_market`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

USE `campus_market`;
SET NAMES utf8mb4;

-- ① 用户表
CREATE TABLE `user` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '用户主键',
  `username` VARCHAR(50) NOT NULL COMMENT '登录账号',
  `password_hash` VARCHAR(100) NOT NULL COMMENT '密码哈希，不存明文',
  `nickname` VARCHAR(50) NOT NULL COMMENT '显示昵称',
  `phone` VARCHAR(20) NULL COMMENT '手机号，可选',
  `status` TINYINT NOT NULL DEFAULT 1 COMMENT '1正常，0禁用',
  `role` VARCHAR(20) NOT NULL DEFAULT 'USER' COMMENT '角色：USER=普通用户，ADMIN=管理员',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_username` (`username`),
  UNIQUE KEY `uk_user_phone` (`phone`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户表';

-- ② 商品分类表
CREATE TABLE `category` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '分类主键',
  `name` VARCHAR(50) NOT NULL COMMENT '分类名称',
  `sort_order` INT NOT NULL DEFAULT 0 COMMENT '排序值，越小越靠前',
  `status` TINYINT NOT NULL DEFAULT 1 COMMENT '1启用，0停用',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_category_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='商品分类表';

-- ③ 商品表
CREATE TABLE `item` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '商品主键',
  `seller_id` BIGINT UNSIGNED NOT NULL COMMENT '发布者，关联 user.id',
  `category_id` BIGINT UNSIGNED NOT NULL COMMENT '所属分类，关联 category.id',
  `title` VARCHAR(100) NOT NULL COMMENT '商品标题',
  `description` TEXT NULL COMMENT '商品描述',
  `image_url` VARCHAR(255) NULL COMMENT '商品主图的相对访问路径',
  `price` DECIMAL(10,2) NOT NULL COMMENT '售价，单位元',
  `status` TINYINT NOT NULL DEFAULT 1 COMMENT '1在售，2已售出，3已下架',
  `deleted` TINYINT NOT NULL DEFAULT 0 COMMENT '逻辑删除：0未删除，1已删除',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_item_status_deleted_created` (`status`, `deleted`, `created_at`, `id`),
  KEY `idx_item_category_status_deleted_created` (`category_id`, `status`, `deleted`, `created_at`, `id`),
  KEY `idx_item_seller_deleted_created` (`seller_id`, `deleted`, `created_at`, `id`),
  CONSTRAINT `fk_item_seller`
    FOREIGN KEY (`seller_id`) REFERENCES `user` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_item_category`
    FOREIGN KEY (`category_id`) REFERENCES `category` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='商品表';

-- ④ 收藏表
CREATE TABLE `favorite` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '收藏主键',
  `user_id` BIGINT UNSIGNED NOT NULL COMMENT '收藏人，关联 user.id',
  `item_id` BIGINT UNSIGNED NOT NULL COMMENT '被收藏商品，关联 item.id',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '收藏时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_favorite_user_item` (`user_id`, `item_id`),
  KEY `idx_favorite_item_id` (`item_id`),
  CONSTRAINT `fk_favorite_user`
    FOREIGN KEY (`user_id`) REFERENCES `user` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_favorite_item`
    FOREIGN KEY (`item_id`) REFERENCES `item` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='商品收藏表';

-- ⑤ 交易订单表
CREATE TABLE `trade_order` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '订单主键',
  `buyer_id` BIGINT UNSIGNED NOT NULL COMMENT '买家，关联 user.id',
  `seller_id` BIGINT UNSIGNED NOT NULL COMMENT '卖家，关联 user.id',
  `item_id` BIGINT UNSIGNED NOT NULL COMMENT '商品，关联 item.id',
  `price` DECIMAL(10,2) NOT NULL COMMENT '成交价快照',
  `status` TINYINT NOT NULL DEFAULT 0 COMMENT '0待确认，1待交付，2已完成，3已取消',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_trade_order_buyer_created` (`buyer_id`, `created_at`, `id`),
  KEY `idx_trade_order_seller_created` (`seller_id`, `created_at`, `id`),
  KEY `idx_trade_order_item_created` (`item_id`, `created_at`, `id`),
  CONSTRAINT `fk_trade_order_buyer`
    FOREIGN KEY (`buyer_id`) REFERENCES `user` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_trade_order_seller`
    FOREIGN KEY (`seller_id`) REFERENCES `user` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_trade_order_item`
    FOREIGN KEY (`item_id`) REFERENCES `item` (`id`) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交易订单表';
-- ============================================================
-- Day 16：AI 预约提案 + 确认审计（在 Day 15 数据库上执行一次）
-- MySQL 8.0+ / InnoDB / utf8mb4
-- 只新增表，不改旧表，不删旧数据；不要重复执行历史迁移。
-- ============================================================
USE `campus_market`;
SET NAMES utf8mb4;

-- 模型/工具只能创建这份 PENDING 提案。真正写 trade_order/item 只能在用户
-- 带 JWT 调用确认接口后，由 ReservationProposalService 走原预约业务服务完成。
CREATE TABLE IF NOT EXISTS `reservation_proposal` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `action_id` CHAR(36) NOT NULL COMMENT '不可猜测的提案 id',
  `user_id` BIGINT UNSIGNED NOT NULL COMMENT '提案归属用户',
  `conversation_id` VARCHAR(64) NOT NULL COMMENT '创建提案的会话',
  `item_id` BIGINT UNSIGNED NOT NULL,
  `item_seller_id` BIGINT UNSIGNED NOT NULL COMMENT '创建提案时的卖家快照',
  `item_title` VARCHAR(100) NOT NULL COMMENT '创建提案时的标题快照',
  `item_price` DECIMAL(10,2) NOT NULL COMMENT '创建提案时的价格快照',
  `item_status` TINYINT NOT NULL COMMENT '创建提案时的商品状态快照',
  `item_image_url` VARCHAR(255) NULL,
  `status` VARCHAR(16) NOT NULL DEFAULT 'PENDING'
    COMMENT 'PENDING/CONFIRMED/CANCELLED/EXPIRED/FAILED',
  `failure_code` VARCHAR(64) NULL,
  `failure_message` VARCHAR(255) NULL,
  `create_request_id` VARCHAR(64) NOT NULL COMMENT '工具创建提案的幂等键',
  `resolution_request_id` VARCHAR(64) NULL COMMENT '确认/取消的幂等键',
  `order_id` BIGINT UNSIGNED NULL COMMENT '确认成功后才存在的原预约订单 id',
  `created_at` DATETIME(3) NOT NULL,
  `expires_at` DATETIME(3) NOT NULL,
  `resolved_at` DATETIME(3) NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_reservation_proposal_action_id` (`action_id`),
  UNIQUE KEY `uk_reservation_proposal_create_request` (`user_id`, `create_request_id`),
  UNIQUE KEY `uk_reservation_proposal_resolution_request` (`user_id`, `resolution_request_id`),
  KEY `idx_reservation_proposal_user_conversation` (`user_id`, `conversation_id`, `created_at`),
  KEY `idx_reservation_proposal_status_expiry` (`status`, `expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='Day 16 待确认预约提案（不是订单）';

-- who = actor_user_id，when = occurred_at，action = action_type，
-- target = target_item_id，result = result，request_id 原样保留，order_id 仅成功后填写。
-- 这张表不保存 token/密码/请求头，只追加不更新。
CREATE TABLE IF NOT EXISTS `reservation_action_audit` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `action_id` CHAR(36) NULL,
  `actor_user_id` BIGINT UNSIGNED NOT NULL,
  `occurred_at` DATETIME(3) NOT NULL,
  `action_type` VARCHAR(32) NOT NULL COMMENT 'CREATE_PROPOSAL/CONFIRM_PROPOSAL/CANCEL_PROPOSAL',
  `target_item_id` BIGINT UNSIGNED NULL,
  `result` VARCHAR(64) NOT NULL,
  `request_id` VARCHAR(64) NOT NULL,
  `order_id` BIGINT UNSIGNED NULL,
  PRIMARY KEY (`id`),
  KEY `idx_reservation_audit_action` (`action_id`, `id`),
  KEY `idx_reservation_audit_actor` (`actor_user_id`, `id`),
  KEY `idx_reservation_audit_request` (`actor_user_id`, `request_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='Day 16 预约提案操作审计（只追加）';

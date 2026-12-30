package com.campusmarket.backend.service;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.ItemStatus;
import com.campusmarket.backend.common.ReservationProposalStatus;
import com.campusmarket.backend.common.TradeOrderStatus;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.dto.OrderViewResponse;
import com.campusmarket.backend.dto.ReservationProposalCreateRequest;
import com.campusmarket.backend.dto.ReservationProposalResponse;
import com.campusmarket.backend.dto.ReservationProposalTargetResponse;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.ReservationActionAudit;
import com.campusmarket.backend.entity.ReservationProposal;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.ReservationActionAuditMapper;
import com.campusmarket.backend.mapper.ReservationProposalMapper;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.Objects;
import java.util.UUID;

/**
 * Day 16 HITL 状态机：模型只能 CREATE_PROPOSAL；真正的订单只在这里的 CONFIRM 中，
 * 由当前 JWT 用户确认后调用原 TradeOrderService.createReservation 完成。
 *
 * 设计重点：
 * 1. 提案的 action_id 不是授权凭证；所有查询都同时按 user_id 过滤，别人的 action_id 一律 404。
 * 2. 确认/取消先 SELECT ... FOR UPDATE 锁住提案，再在事务内重新校验用户、会话归属、商品、价格。
 * 3. 防重与一次性：resolution_request_id 是幂等键；同 request_id 重放返回首次结果，
 *    不同 request_id 再确认已确认/已失败提案会被 409 拒绝；写订单、改提案、写审计同一事务提交。
 */
@Service
public class ReservationProposalService {

    static final String ACTION_CREATE_RESERVATION = "create_reservation";

    private final ReservationProposalMapper proposalMapper;
    private final ReservationActionAuditMapper auditMapper;
    private final ItemMapper itemMapper;
    private final UserMapper userMapper;
    private final TradeOrderService tradeOrderService;
    private final AgentConversationOwnershipService ownershipService;
    private final TransactionTemplate transactionTemplate;
    private final boolean writeEnabled;
    private final long ttlSeconds;

    public ReservationProposalService(
            ReservationProposalMapper proposalMapper,
            ReservationActionAuditMapper auditMapper,
            ItemMapper itemMapper,
            UserMapper userMapper,
            TradeOrderService tradeOrderService,
            AgentConversationOwnershipService ownershipService,
            PlatformTransactionManager transactionManager,
            @Value("${campus.reservation.write-enabled:true}") boolean writeEnabled,
            @Value("${campus.reservation.proposal-ttl-seconds:300}") long ttlSeconds) {
        if (ttlSeconds <= 0) {
            throw new IllegalArgumentException("campus.reservation.proposal-ttl-seconds 必须大于 0");
        }
        this.proposalMapper = proposalMapper;
        this.auditMapper = auditMapper;
        this.itemMapper = itemMapper;
        this.userMapper = userMapper;
        this.tradeOrderService = tradeOrderService;
        this.ownershipService = ownershipService;
        this.transactionTemplate = new TransactionTemplate(transactionManager);
        this.writeEnabled = writeEnabled;
        this.ttlSeconds = ttlSeconds;
    }

    public ReservationProposalResponse create(ReservationProposalCreateRequest request, Long userId) {
        ensureWriteEnabled();
        if (!ownershipService.isOwnedBy(userId, request.getConversationId())) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "会话不存在");
        }
        try {
            ReservationProposalResponse response = transactionTemplate.execute(status ->
                    createInTransaction(request, userId));
            if (response == null) {
                throw new IllegalStateException("创建预约提案没有返回结果");
            }
            return response;
        } catch (DuplicateKeyException ex) {
            // 同一 request_id 并发创建：唯一索引保证只有一份；输的一方按幂等重放读取已有提案。
            ReservationProposal existing = proposalMapper.selectByUserAndCreateRequestId(
                    userId, request.getRequestId());
            if (existing != null
                    && existing.getConversationId().equals(request.getConversationId())
                    && existing.getItemId().equals(request.getItemId())) {
                return toResponse(existing);
            }
            throw new BusinessException(ErrorCode.RESERVATION_PROPOSAL_IDEMPOTENCY_MISMATCH);
        }
    }

    private ReservationProposalResponse createInTransaction(
            ReservationProposalCreateRequest request, Long userId) {
        requireActiveUser(userId);
        ReservationProposal existing = proposalMapper.selectByUserAndCreateRequestId(
                userId, request.getRequestId());
        if (existing != null) {
            if (!existing.getConversationId().equals(request.getConversationId())
                    || !existing.getItemId().equals(request.getItemId())) {
                throw new BusinessException(ErrorCode.RESERVATION_PROPOSAL_IDEMPOTENCY_MISMATCH);
            }
            return toResponse(existing);
        }

        Item item = itemMapper.selectById(request.getItemId());
        if (item == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
        }
        if (item.getSellerId().equals(userId)) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "不能预约自己发布的商品");
        }
        if (item.getStatus() == null || item.getStatus() != ItemStatus.ON_SALE.getCode()) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT, "商品已不在售或已被预约，请刷新后重试");
        }

        LocalDateTime now = currentTime();
        ReservationProposal proposal = new ReservationProposal();
        proposal.setActionId(UUID.randomUUID().toString());
        proposal.setUserId(userId);
        proposal.setConversationId(request.getConversationId());
        proposal.setItemId(item.getId());
        proposal.setItemSellerId(item.getSellerId());
        proposal.setItemTitle(item.getTitle());
        proposal.setItemPrice(item.getPrice());
        proposal.setItemStatus(item.getStatus());
        proposal.setItemImageUrl(item.getImageUrl());
        proposal.setStatus(ReservationProposalStatus.PENDING.name());
        proposal.setCreateRequestId(request.getRequestId());
        proposal.setCreatedAt(now);
        proposal.setExpiresAt(now.plusSeconds(ttlSeconds));
        proposalMapper.insert(proposal);

        recordAudit(userId, "CREATE_PROPOSAL", proposal.getActionId(), item.getId(),
                "proposal_created", request.getRequestId(), null, now);
        return toResponse(proposal);
    }

    public ReservationProposalResponse get(String actionId, Long userId) {
        if (!validActionId(actionId)) {
            throw proposalNotFound();
        }
        ReservationProposal proposal = proposalMapper.selectByActionId(actionId);
        if (proposal == null || !proposal.getUserId().equals(userId)) {
            throw proposalNotFound();
        }
        return toResponse(proposal);
    }

    public ReservationProposalResponse confirm(String actionId, String requestId, Long userId) {
        ensureWriteEnabled();
        Decision decision;
        try {
            decision = transactionTemplate.execute(status -> confirmInTransaction(actionId, requestId, userId));
        } catch (BusinessException ex) {
            if (!isOrderWriteConflict(ex)) {
                throw ex;
            }
            // 原预约业务在并发竞态中拒绝了写订单；事务已回滚。另起短事务把提案标成一次性失败并留审计。
            decision = transactionTemplate.execute(status ->
                    markFailedAfterOrderConflict(actionId, requestId, userId, ex.getMessage()));
        }
        if (decision == null) {
            throw new IllegalStateException("确认预约提案没有返回结果");
        }
        if (decision.errorCode != null) {
            throw new BusinessException(decision.errorCode, decision.message);
        }
        return decision.response;
    }

    private Decision confirmInTransaction(String actionId, String requestId, Long userId) {
        ReservationProposal proposal = lockProposal(actionId);
        if (proposal == null) {
            recordAudit(userId, "CONFIRM_PROPOSAL", safeAuditActionId(actionId), null,
                    "confirm_rejected_not_found", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        if (!proposal.getUserId().equals(userId)) {
            recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                    "confirm_rejected_not_owner", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        requireActiveUser(userId);

        // 这是与创建时独立的一次复查：会话被删除或归属变化时不能确认。
        if (!ownershipService.isOwnedBy(userId, proposal.getConversationId())) {
            recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                    "confirm_rejected_conversation", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "会话不存在或已失效，无法确认预约提案");
        }

        Decision mismatch = rejectRequestIdReuse(proposal, requestId, userId, "confirm");
        if (mismatch != null) {
            return mismatch;
        }

        if (proposal.getStatus().equals(ReservationProposalStatus.CONFIRMED.name())) {
            if (requestId.equals(proposal.getResolutionRequestId())) {
                recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                        "confirm_replayed", requestId, proposal.getOrderId(), currentTime());
                return success(proposal);
            }
            auditRejected(proposal, requestId, userId, "confirm_rejected_already_confirmed");
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING, "预约提案已确认，不能重复下单");
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.CANCELLED.name())) {
            auditRejected(proposal, requestId, userId, "confirm_rejected_cancelled");
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING, "预约提案已取消，请重新发起");
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.EXPIRED.name())) {
            auditRejected(proposal, requestId, userId, "confirm_rejected_expired");
            return failure(ErrorCode.RESERVATION_PROPOSAL_EXPIRED, expiredMessage());
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.FAILED.name())) {
            auditRejected(proposal, requestId, userId, "confirm_rejected_failed");
            return failure(errorCodeForFailure(proposal.getFailureCode()),
                    proposal.getFailureMessage() == null ? "预约提案已失效，请重新发起" : proposal.getFailureMessage());
        }

        LocalDateTime now = currentTime();
        if (!now.isBefore(proposal.getExpiresAt())) {
            expire(proposal, requestId, now);
            auditRejected(proposal, requestId, userId, "confirm_rejected_expired");
            return failure(ErrorCode.RESERVATION_PROPOSAL_EXPIRED, expiredMessage());
        }

        // 与普通预约相同的商品行锁：先拿锁，再按最新已提交值复核，避免价格/状态 TOCTOU。
        Item current = itemMapper.selectByIdForUpdate(proposal.getItemId());
        if (current == null) {
            return failProposal(proposal, requestId, userId, "ITEM_UNAVAILABLE",
                    ErrorCode.RESERVATION_PROPOSAL_ITEM_UNAVAILABLE, "商品不存在或已删除，无法创建预约", now);
        }
        if (current.getSellerId().equals(userId)) {
            return failProposal(proposal, requestId, userId, "ITEM_UNAVAILABLE",
                    ErrorCode.RESERVATION_PROPOSAL_ITEM_UNAVAILABLE, "不能预约自己发布的商品", now);
        }
        if (current.getStatus() == null || current.getStatus() != ItemStatus.ON_SALE.getCode()) {
            return failProposal(proposal, requestId, userId, "ITEM_UNAVAILABLE",
                    ErrorCode.RESERVATION_PROPOSAL_ITEM_UNAVAILABLE,
                    "商品已不在售或已被预约，请刷新后重试", now);
        }
        if (current.getPrice() == null || proposal.getItemPrice() == null
                || current.getPrice().compareTo(proposal.getItemPrice()) != 0) {
            return failProposal(proposal, requestId, userId, "PRICE_CHANGED",
                    ErrorCode.RESERVATION_PROPOSAL_PRICE_CHANGED,
                    "商品价格已变化，请重新发起预约提案", now);
        }
        if (!Objects.equals(current.getTitle(), proposal.getItemTitle())
                || !Objects.equals(current.getSellerId(), proposal.getItemSellerId())) {
            return failProposal(proposal, requestId, userId, "ITEM_CHANGED",
                    ErrorCode.RESERVATION_PROPOSAL_CHANGED,
                    "商品信息已变化，请重新发起预约提案", now);
        }

        // 原预约业务接口：它的两条并发闸门（条件 UPDATE + PENDING 唯一索引）仍然生效。
        OrderViewResponse order = tradeOrderService.createReservation(proposal.getItemId(), userId);
        proposal.setStatus(ReservationProposalStatus.CONFIRMED.name());
        proposal.setResolutionRequestId(requestId);
        proposal.setResolvedAt(now);
        proposal.setOrderId(order.id());
        proposal.setFailureCode(null);
        proposal.setFailureMessage(null);
        proposalMapper.updateById(proposal);
        recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                "confirmed", requestId, order.id(), now);
        return success(proposal);
    }

    private Decision markFailedAfterOrderConflict(
            String actionId, String requestId, Long userId, String reason) {
        ReservationProposal proposal = lockProposal(actionId);
        if (proposal == null) {
            recordAudit(userId, "CONFIRM_PROPOSAL", safeAuditActionId(actionId), null,
                    "confirm_rejected_not_found", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        if (!proposal.getUserId().equals(userId)) {
            recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                    "confirm_rejected_not_owner", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.CONFIRMED.name())) {
            if (requestId.equals(proposal.getResolutionRequestId())) {
                return success(proposal);
            }
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING, "预约提案已确认，不能重复下单");
        }
        if (!proposal.getStatus().equals(ReservationProposalStatus.PENDING.name())) {
            return failure(errorCodeForFailure(proposal.getFailureCode()),
                    proposal.getFailureMessage() == null ? "预约提案已处理，请重新发起" : proposal.getFailureMessage());
        }
        Decision mismatch = rejectRequestIdReuse(proposal, requestId, userId, "confirm");
        if (mismatch != null) {
            return mismatch;
        }
        LocalDateTime now = currentTime();
        proposal.setStatus(ReservationProposalStatus.FAILED.name());
        proposal.setResolutionRequestId(requestId);
        proposal.setResolvedAt(now);
        proposal.setFailureCode("ITEM_UNAVAILABLE");
        proposal.setFailureMessage(reason == null || reason.isBlank()
                ? "商品已不在售或已被预约，请刷新后重试" : truncate(reason, 255));
        proposalMapper.updateById(proposal);
        recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                "confirm_rejected_item_unavailable", requestId, null, now);
        return failure(ErrorCode.RESERVATION_PROPOSAL_ITEM_UNAVAILABLE, proposal.getFailureMessage());
    }

    public ReservationProposalResponse cancel(String actionId, String requestId, Long userId) {
        ensureWriteEnabled();
        Decision decision = transactionTemplate.execute(status -> cancelInTransaction(actionId, requestId, userId));
        if (decision == null) {
            throw new IllegalStateException("取消预约提案没有返回结果");
        }
        if (decision.errorCode != null) {
            throw new BusinessException(decision.errorCode, decision.message);
        }
        return decision.response;
    }

    private Decision cancelInTransaction(String actionId, String requestId, Long userId) {
        ReservationProposal proposal = lockProposal(actionId);
        if (proposal == null) {
            recordAudit(userId, "CANCEL_PROPOSAL", safeAuditActionId(actionId), null,
                    "cancel_rejected_not_found", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        if (!proposal.getUserId().equals(userId)) {
            recordAudit(userId, "CANCEL_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                    "cancel_rejected_not_owner", requestId, null, currentTime());
            return failure(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
        }
        requireActiveUser(userId);
        Decision mismatch = rejectRequestIdReuse(proposal, requestId, userId, "cancel");
        if (mismatch != null) {
            return mismatch;
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.CANCELLED.name())) {
            if (requestId.equals(proposal.getResolutionRequestId())) {
                recordAudit(userId, "CANCEL_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                        "cancel_replayed", requestId, null, currentTime());
                return success(proposal);
            }
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING, "预约提案已取消");
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.CONFIRMED.name())) {
            auditCancelRejected(proposal, requestId, userId, "cancel_rejected_confirmed");
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING,
                    "预约提案已确认，如需取消预约请到我的预约操作");
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.EXPIRED.name())) {
            auditCancelRejected(proposal, requestId, userId, "cancel_rejected_expired");
            return failure(ErrorCode.RESERVATION_PROPOSAL_EXPIRED, expiredMessage());
        }
        if (proposal.getStatus().equals(ReservationProposalStatus.FAILED.name())) {
            auditCancelRejected(proposal, requestId, userId, "cancel_rejected_failed");
            return failure(ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING, "预约提案已失效，不能再取消");
        }

        LocalDateTime now = currentTime();
        if (!now.isBefore(proposal.getExpiresAt())) {
            expire(proposal, requestId, now);
            auditCancelRejected(proposal, requestId, userId, "cancel_rejected_expired");
            return failure(ErrorCode.RESERVATION_PROPOSAL_EXPIRED, expiredMessage());
        }
        proposal.setStatus(ReservationProposalStatus.CANCELLED.name());
        proposal.setResolutionRequestId(requestId);
        proposal.setResolvedAt(now);
        proposalMapper.updateById(proposal);
        recordAudit(userId, "CANCEL_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                "cancelled", requestId, null, now);
        return success(proposal);
    }

    private Decision rejectRequestIdReuse(
            ReservationProposal proposal, String requestId, Long userId, String operation) {
        ReservationProposal used = proposalMapper.selectByUserAndResolutionRequestIdForUpdate(userId, requestId);
        if (used != null && !used.getActionId().equals(proposal.getActionId())) {
            recordAudit(userId, operation.equals("cancel") ? "CANCEL_PROPOSAL" : "CONFIRM_PROPOSAL",
                    proposal.getActionId(), proposal.getItemId(), operation + "_rejected_idempotency_mismatch",
                    requestId, null, currentTime());
            return failure(ErrorCode.RESERVATION_PROPOSAL_IDEMPOTENCY_MISMATCH, ErrorCode.RESERVATION_PROPOSAL_IDEMPOTENCY_MISMATCH.getMessage());
        }
        return null;
    }

    private Decision failProposal(
            ReservationProposal proposal, String requestId, Long userId,
            String failureCode, ErrorCode errorCode, String message, LocalDateTime now) {
        proposal.setStatus(ReservationProposalStatus.FAILED.name());
        proposal.setFailureCode(failureCode);
        proposal.setFailureMessage(truncate(message, 255));
        proposal.setResolutionRequestId(requestId);
        proposal.setResolvedAt(now);
        proposalMapper.updateById(proposal);
        recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(),
                "confirm_rejected_" + failureCode.toLowerCase(), requestId, null, now);
        return failure(errorCode, message);
    }

    private void expire(ReservationProposal proposal, String requestId, LocalDateTime now) {
        proposal.setStatus(ReservationProposalStatus.EXPIRED.name());
        proposal.setFailureCode("EXPIRED");
        proposal.setFailureMessage(expiredMessage());
        proposal.setResolutionRequestId(requestId);
        proposal.setResolvedAt(now);
        proposalMapper.updateById(proposal);
    }

    private void auditCancelRejected(ReservationProposal proposal, String requestId, Long userId, String result) {
        recordAudit(userId, "CANCEL_PROPOSAL", proposal.getActionId(), proposal.getItemId(), result,
                requestId, null, currentTime());
    }

    private void auditRejected(ReservationProposal proposal, String requestId, Long userId, String result) {
        recordAudit(userId, "CONFIRM_PROPOSAL", proposal.getActionId(), proposal.getItemId(), result,
                requestId, null, currentTime());
    }

    private ReservationProposal lockProposal(String actionId) {
        if (!validActionId(actionId)) {
            return null;
        }
        return proposalMapper.selectByActionIdForUpdate(actionId);
    }

    private boolean validActionId(String actionId) {
        return actionId != null && actionId.matches("[0-9a-fA-F-]{36}");
    }

    private String safeAuditActionId(String actionId) {
        return actionId != null && actionId.length() <= 36 ? actionId : null;
    }

    private void requireActiveUser(Long userId) {
        User user = userId == null ? null : userMapper.selectById(userId);
        if (user == null || user.getStatus() == null || user.getStatus() != 1) {
            throw new BusinessException(ErrorCode.UNAUTHORIZED, "账号不存在或已被禁用，请重新登录");
        }
    }

    private void ensureWriteEnabled() {
        if (!writeEnabled) {
            throw new BusinessException(ErrorCode.RESERVATION_WRITE_DISABLED);
        }
    }

    private boolean isOrderWriteConflict(BusinessException ex) {
        return ex.getErrorCode() == ErrorCode.RESOURCE_NOT_FOUND
                || ex.getErrorCode() == ErrorCode.INVALID_PARAM
                || ex.getErrorCode() == ErrorCode.STATE_CONFLICT;
    }

    private ErrorCode errorCodeForFailure(String failureCode) {
        if ("EXPIRED".equals(failureCode)) return ErrorCode.RESERVATION_PROPOSAL_EXPIRED;
        if ("PRICE_CHANGED".equals(failureCode)) return ErrorCode.RESERVATION_PROPOSAL_PRICE_CHANGED;
        if ("ITEM_CHANGED".equals(failureCode)) return ErrorCode.RESERVATION_PROPOSAL_CHANGED;
        if ("ITEM_UNAVAILABLE".equals(failureCode)) return ErrorCode.RESERVATION_PROPOSAL_ITEM_UNAVAILABLE;
        return ErrorCode.RESERVATION_PROPOSAL_NOT_PENDING;
    }

    private LocalDateTime currentTime() {
        // MySQL DATETIME(3) 是毫秒精度；先截断再做首次响应，保证同 request_id 重放字节级一致。
        return LocalDateTime.now().truncatedTo(ChronoUnit.MILLIS);
    }

    private String expiredMessage() {
        return "预约提案已过期，请重新发起";
    }

    private String truncate(String value, int max) {
        return value.length() <= max ? value : value.substring(0, max);
    }

    private BusinessException proposalNotFound() {
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "预约提案不存在");
    }

    private void recordAudit(Long actorUserId, String actionType, String actionId, Long targetItemId,
                             String result, String requestId, Long orderId, LocalDateTime occurredAt) {
        ReservationActionAudit audit = new ReservationActionAudit();
        audit.setActorUserId(actorUserId);
        audit.setActionType(actionType);
        audit.setActionId(actionId);
        audit.setTargetItemId(targetItemId);
        audit.setResult(result);
        audit.setRequestId(requestId);
        audit.setOrderId(orderId);
        audit.setOccurredAt(occurredAt);
        auditMapper.insert(audit);
    }

    private ReservationProposalResponse toResponse(ReservationProposal proposal) {
        ReservationProposalStatus status = ReservationProposalStatus.valueOf(proposal.getStatus());
        OrderViewResponse order = proposal.getOrderId() == null
                ? null : tradeOrderService.getOrderView(proposal.getOrderId());
        ReservationProposalTargetResponse target = new ReservationProposalTargetResponse(
                proposal.getItemId(), proposal.getItemTitle(), proposal.getItemPrice(),
                proposal.getItemStatus(), itemStatusLabel(proposal.getItemStatus()), proposal.getItemImageUrl());
        return new ReservationProposalResponse(
                proposal.getActionId(), ACTION_CREATE_RESERVATION, status.wireName(),
                proposal.getConversationId(), target,
                proposal.getCreatedAt(), proposal.getExpiresAt(),
                proposal.getExpiresAt().atZone(ZoneId.systemDefault()).toInstant().toEpochMilli(),
                proposal.getResolvedAt(), proposal.getOrderId(),
                order == null ? null : order.status(),
                proposal.getFailureCode(), proposal.getFailureMessage());
    }

    private String itemStatusLabel(Integer code) {
        try {
            return ItemStatus.fromCode(code).getLabel();
        } catch (IllegalArgumentException ex) {
            return "未知";
        }
    }

    private Decision success(ReservationProposal proposal) {
        return new Decision(toResponse(proposal), null, null);
    }

    private Decision failure(ErrorCode errorCode, String message) {
        return new Decision(null, errorCode, message);
    }

    private record Decision(ReservationProposalResponse response, ErrorCode errorCode, String message) {
    }
}

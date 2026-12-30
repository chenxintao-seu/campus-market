package com.campusmarket.backend.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** 一份待确认提案；它不是 trade_order，只有确认成功才保存 orderId。 */
@TableName("reservation_proposal")
public class ReservationProposal {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String actionId;
    private Long userId;
    private String conversationId;
    private Long itemId;
    private Long itemSellerId;
    private String itemTitle;
    private BigDecimal itemPrice;
    private Integer itemStatus;
    private String itemImageUrl;
    private String status;
    private String failureCode;
    private String failureMessage;
    private String createRequestId;
    private String resolutionRequestId;
    private Long orderId;
    private LocalDateTime createdAt;
    private LocalDateTime expiresAt;
    private LocalDateTime resolvedAt;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getActionId() { return actionId; }
    public void setActionId(String actionId) { this.actionId = actionId; }
    public Long getUserId() { return userId; }
    public void setUserId(Long userId) { this.userId = userId; }
    public String getConversationId() { return conversationId; }
    public void setConversationId(String conversationId) { this.conversationId = conversationId; }
    public Long getItemId() { return itemId; }
    public void setItemId(Long itemId) { this.itemId = itemId; }
    public Long getItemSellerId() { return itemSellerId; }
    public void setItemSellerId(Long itemSellerId) { this.itemSellerId = itemSellerId; }
    public String getItemTitle() { return itemTitle; }
    public void setItemTitle(String itemTitle) { this.itemTitle = itemTitle; }
    public BigDecimal getItemPrice() { return itemPrice; }
    public void setItemPrice(BigDecimal itemPrice) { this.itemPrice = itemPrice; }
    public Integer getItemStatus() { return itemStatus; }
    public void setItemStatus(Integer itemStatus) { this.itemStatus = itemStatus; }
    public String getItemImageUrl() { return itemImageUrl; }
    public void setItemImageUrl(String itemImageUrl) { this.itemImageUrl = itemImageUrl; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
    public String getFailureCode() { return failureCode; }
    public void setFailureCode(String failureCode) { this.failureCode = failureCode; }
    public String getFailureMessage() { return failureMessage; }
    public void setFailureMessage(String failureMessage) { this.failureMessage = failureMessage; }
    public String getCreateRequestId() { return createRequestId; }
    public void setCreateRequestId(String createRequestId) { this.createRequestId = createRequestId; }
    public String getResolutionRequestId() { return resolutionRequestId; }
    public void setResolutionRequestId(String resolutionRequestId) { this.resolutionRequestId = resolutionRequestId; }
    public Long getOrderId() { return orderId; }
    public void setOrderId(Long orderId) { this.orderId = orderId; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime createdAt) { this.createdAt = createdAt; }
    public LocalDateTime getExpiresAt() { return expiresAt; }
    public void setExpiresAt(LocalDateTime expiresAt) { this.expiresAt = expiresAt; }
    public LocalDateTime getResolvedAt() { return resolvedAt; }
    public void setResolvedAt(LocalDateTime resolvedAt) { this.resolvedAt = resolvedAt; }
}

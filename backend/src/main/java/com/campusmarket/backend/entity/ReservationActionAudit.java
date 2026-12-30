package com.campusmarket.backend.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import java.time.LocalDateTime;

/** 只追加的审计记录，不含 token、请求头或备注正文。 */
@TableName("reservation_action_audit")
public class ReservationActionAudit {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String actionId;
    private Long actorUserId;
    private LocalDateTime occurredAt;
    private String actionType;
    private Long targetItemId;
    private String result;
    private String requestId;
    private Long orderId;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public String getActionId() { return actionId; }
    public void setActionId(String actionId) { this.actionId = actionId; }
    public Long getActorUserId() { return actorUserId; }
    public void setActorUserId(Long actorUserId) { this.actorUserId = actorUserId; }
    public LocalDateTime getOccurredAt() { return occurredAt; }
    public void setOccurredAt(LocalDateTime occurredAt) { this.occurredAt = occurredAt; }
    public String getActionType() { return actionType; }
    public void setActionType(String actionType) { this.actionType = actionType; }
    public Long getTargetItemId() { return targetItemId; }
    public void setTargetItemId(Long targetItemId) { this.targetItemId = targetItemId; }
    public String getResult() { return result; }
    public void setResult(String result) { this.result = result; }
    public String getRequestId() { return requestId; }
    public void setRequestId(String requestId) { this.requestId = requestId; }
    public Long getOrderId() { return orderId; }
    public void setOrderId(Long orderId) { this.orderId = orderId; }
}

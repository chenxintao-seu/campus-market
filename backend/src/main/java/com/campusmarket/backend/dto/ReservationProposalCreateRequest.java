package com.campusmarket.backend.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public class ReservationProposalCreateRequest {

    @NotBlank(message = "conversationId 不能为空")
    @Size(max = 64, message = "conversationId 过长")
    private String conversationId;

    @NotNull(message = "itemId 不能为空")
    @Positive(message = "itemId 必须大于 0")
    private Long itemId;

    @NotBlank(message = "requestId 不能为空")
    @Pattern(regexp = "^[A-Za-z0-9_-]{1,64}$", message = "requestId 格式不正确")
    private String requestId;

    public String getConversationId() { return conversationId; }
    public void setConversationId(String conversationId) { this.conversationId = conversationId; }
    public Long getItemId() { return itemId; }
    public void setItemId(Long itemId) { this.itemId = itemId; }
    public String getRequestId() { return requestId; }
    public void setRequestId(String requestId) { this.requestId = requestId; }
}

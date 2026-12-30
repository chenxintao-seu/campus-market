package com.campusmarket.backend.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/** 确认/取消提案都要求调用方提供幂等键 requestId。 */
public class ReservationProposalDecisionRequest {

    @NotBlank(message = "requestId 不能为空")
    @Pattern(regexp = "^[A-Za-z0-9_-]{1,64}$", message = "requestId 格式不正确")
    private String requestId;

    public String getRequestId() { return requestId; }
    public void setRequestId(String requestId) { this.requestId = requestId; }
}

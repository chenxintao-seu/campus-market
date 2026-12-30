package com.campusmarket.backend.dto;

import java.time.LocalDateTime;

public record ReservationProposalResponse(
        String actionId,
        String action,
        String status,
        String conversationId,
        ReservationProposalTargetResponse target,
        LocalDateTime createdAt,
        LocalDateTime expiresAt,
        long expiresAtEpochMs,
        LocalDateTime resolvedAt,
        Long orderId,
        Integer orderStatus,
        String failureCode,
        String failureMessage
) {
}

package com.campusmarket.backend.dto;

import java.math.BigDecimal;
import java.time.LocalDateTime;

public record OrderViewResponse(
        Long id,
        Long itemId,
        String itemTitle,
        String itemImageUrl,
        Integer itemStatus,
        Long buyerId,
        String buyerNickname,
        Long sellerId,
        String sellerNickname,
        BigDecimal price,
        Integer status,
        LocalDateTime createdAt,
        LocalDateTime updatedAt
) {
}

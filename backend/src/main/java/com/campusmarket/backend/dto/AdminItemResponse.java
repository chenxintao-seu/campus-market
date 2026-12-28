package com.campusmarket.backend.dto;

import java.math.BigDecimal;
import java.time.LocalDateTime;

public record AdminItemResponse(
        Long id,
        String title,
        String imageUrl,
        BigDecimal price,
        Integer status,
        Long categoryId,
        String categoryName,
        Long sellerId,
        String sellerNickname,
        LocalDateTime createdAt,
        LocalDateTime updatedAt
) {
}

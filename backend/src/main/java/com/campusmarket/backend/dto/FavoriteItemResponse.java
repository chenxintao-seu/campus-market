package com.campusmarket.backend.dto;

import java.math.BigDecimal;
import java.time.LocalDateTime;

public record FavoriteItemResponse(
        Long itemId,
        Long categoryId,
        Long sellerId,
        String sellerNickname,
        String title,
        String description,
        String imageUrl,
        BigDecimal price,
        Integer status,
        LocalDateTime favoritedAt
) {
}

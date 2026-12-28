package com.campusmarket.backend.dto;

import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.User;

import java.math.BigDecimal;
import java.time.LocalDateTime;

public record ItemDetailResponse(
        Long id,
        Long sellerId,
        SellerInfoResponse seller,
        Long categoryId,
        String title,
        String description,
        BigDecimal price,
        Integer status,
        String imageUrl,
        LocalDateTime createdAt,
        LocalDateTime updatedAt
) {

    public static ItemDetailResponse from(Item item, User sellerUser) {
        SellerInfoResponse publicSeller = sellerUser == null
                ? null
                : new SellerInfoResponse(sellerUser.getId(), sellerUser.getNickname());

        return new ItemDetailResponse(
                item.getId(),
                item.getSellerId(),
                publicSeller,
                item.getCategoryId(),
                item.getTitle(),
                item.getDescription(),
                item.getPrice(),
                item.getStatus(),
                item.getImageUrl(),
                item.getCreatedAt(),
                item.getUpdatedAt()
        );
    }
}
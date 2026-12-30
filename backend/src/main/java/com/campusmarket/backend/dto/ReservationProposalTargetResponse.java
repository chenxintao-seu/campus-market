package com.campusmarket.backend.dto;

import java.math.BigDecimal;

/** 提案创建时的商品快照；确认时仍要以数据库实时值重新校验。 */
public record ReservationProposalTargetResponse(
        Long itemId,
        String title,
        BigDecimal price,
        Integer status,
        String statusLabel,
        String imageUrl
) {
}

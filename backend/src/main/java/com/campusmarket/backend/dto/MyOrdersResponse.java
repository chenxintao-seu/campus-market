package com.campusmarket.backend.dto;

import java.util.List;

public record MyOrdersResponse(
        List<OrderViewResponse> buyerOrders,
        List<OrderViewResponse> sellerOrders
) {
}

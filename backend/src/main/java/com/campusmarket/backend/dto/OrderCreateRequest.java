package com.campusmarket.backend.dto;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

public class OrderCreateRequest {

    @NotNull(message = "itemId 不能为空")
    @Positive(message = "itemId 必须大于 0")
    private Long itemId;

    public Long getItemId() {
        return itemId;
    }

    public void setItemId(Long itemId) {
        this.itemId = itemId;
    }
}

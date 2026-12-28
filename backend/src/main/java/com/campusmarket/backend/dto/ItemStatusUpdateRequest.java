package com.campusmarket.backend.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

public class ItemStatusUpdateRequest {

    @NotNull(message = "status 不能为空")
    @Min(value = 1, message = "status 只能是 1、2、3")
    @Max(value = 3, message = "status 只能是 1、2、3")
    private Integer status;

    public Integer getStatus() {
        return status;
    }

    public void setStatus(Integer status) {
        this.status = status;
    }
}
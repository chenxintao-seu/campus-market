package com.campusmarket.backend.dto;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Digits;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

import java.math.BigDecimal;

public class ItemCreateRequest {

//    @NotNull(message = "sellerId 不能为空")
//    @Positive(message = "sellerId 必须大于 0")
//    private Long sellerId;

    @NotNull(message = "categoryId 不能为空")
    @Positive(message = "categoryId 必须大于 0")
    private Long categoryId;

    @NotBlank(message = "title 不能为空")
    @Size(max = 100, message = "title 最多 100 个字符")
    private String title;

    @Size(max = 255, message = "imageUrl 最多 255 个字符")
    private String imageUrl;

    public String getImageUrl() {
        return imageUrl;
    }

    public void setImageUrl(String imageUrl) {
        this.imageUrl = imageUrl;
    }

    @Size(max = 2000, message = "description 最多 2000 个字符")
    private String description;

    @NotNull(message = "price 不能为空")
    @DecimalMin(value = "0.00", message = "price 不能为负数")
    @Digits(integer = 8, fraction = 2, message = "price 最多 8 位整数和 2 位小数")
    private BigDecimal price;

//    public Long getSellerId() {
//        return sellerId;
//    }
//
//    public void setSellerId(Long sellerId) {
//        this.sellerId = sellerId;
//    }

    public Long getCategoryId() {
        return categoryId;
    }

    public void setCategoryId(Long categoryId) {
        this.categoryId = categoryId;
    }

    public String getTitle() {
        return title;
    }

    public void setTitle(String title) {
        this.title = title;
    }

    public String getDescription() {
        return description;
    }

    public void setDescription(String description) {
        this.description = description;
    }

    public BigDecimal getPrice() {
        return price;
    }

    public void setPrice(BigDecimal price) {
        this.price = price;
    }


}
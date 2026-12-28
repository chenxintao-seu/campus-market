package com.campusmarket.backend.dto;

public class ItemImageUploadResponse {

    private final String imageUrl;

    public ItemImageUploadResponse(String imageUrl) {
        this.imageUrl = imageUrl;
    }

    public String getImageUrl() {
        return imageUrl;
    }
}
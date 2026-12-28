package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.ItemImageUploadResponse;
import com.campusmarket.backend.service.ItemImageStorageService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/items/images")
public class ItemImageController {

    private final ItemImageStorageService imageStorageService;

    public ItemImageController(ItemImageStorageService imageStorageService) {
        this.imageStorageService = imageStorageService;
    }

    @PostMapping
    public Result<ItemImageUploadResponse> upload(@RequestPart("file") MultipartFile file) {
        return Result.success(new ItemImageUploadResponse(imageStorageService.store(file)));
    }
}
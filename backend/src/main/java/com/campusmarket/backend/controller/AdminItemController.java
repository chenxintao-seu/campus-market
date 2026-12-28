package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.AdminItemResponse;
import com.campusmarket.backend.dto.AdminItemStatusUpdateRequest;
import com.campusmarket.backend.service.AdminItemService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/admin/items")
public class AdminItemController {

    private final AdminItemService adminItemService;

    public AdminItemController(AdminItemService adminItemService) {
        this.adminItemService = adminItemService;
    }

    @GetMapping
    public Result<PageResult<AdminItemResponse>> page(
            @RequestParam(name = "current", defaultValue = "1") long current,
            @RequestParam(name = "size", defaultValue = "10") long size,
            @RequestParam(name = "status", required = false) Integer status,
            @RequestParam(name = "keyword", required = false) String keyword) {
        return Result.success(adminItemService.page(current, size, status, keyword));
    }

    @PatchMapping("/{id}/status")
    public Result<AdminItemResponse> updateStatus(
            @PathVariable("id") Long id,
            @Valid @RequestBody AdminItemStatusUpdateRequest request) {
        return Result.success(adminItemService.updateStatus(id, request.getStatus()));
    }
}

package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.CategoryResponse;
import com.campusmarket.backend.security.PublicEndpoint;
import com.campusmarket.backend.service.CategoryService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/categories")
public class CategoryController {

    private final CategoryService categoryService;

    public CategoryController(CategoryService categoryService) {
        this.categoryService = categoryService;
    }

    @PublicEndpoint
    @GetMapping
    public Result<List<CategoryResponse>> list() {
        return Result.success(categoryService.listEnabled());
    }
}
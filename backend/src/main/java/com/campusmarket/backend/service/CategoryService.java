package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.dto.CategoryResponse;
import com.campusmarket.backend.entity.Category;
import com.campusmarket.backend.mapper.CategoryMapper;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class CategoryService {

    private final CategoryMapper categoryMapper;
    private final CategoryCacheService categoryCacheService;

    public CategoryService(CategoryMapper categoryMapper, CategoryCacheService categoryCacheService) {
        this.categoryMapper = categoryMapper;
        this.categoryCacheService = categoryCacheService;
    }

    public List<CategoryResponse> listEnabled() {
        return categoryCacheService.getOrLoad(this::loadEnabledFromDatabase);
    }

    private List<CategoryResponse> loadEnabledFromDatabase() {
        List<Category> categories = categoryMapper.selectList(
                new LambdaQueryWrapper<Category>()
                        .eq(Category::getStatus, 1)
                        .orderByAsc(Category::getSortOrder)
                        .orderByAsc(Category::getId));

        return categories.stream()
                .map(category -> new CategoryResponse(category.getId(), category.getName()))
                .toList();
    }
}

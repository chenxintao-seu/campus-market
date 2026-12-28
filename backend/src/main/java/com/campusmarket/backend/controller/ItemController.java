//项目核心入口

package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.service.ItemService;
import com.campusmarket.backend.dto.ItemStatusUpdateRequest;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.security.PublicEndpoint;
import org.springframework.web.bind.annotation.PatchMapping;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import com.campusmarket.backend.dto.ItemDetailResponse;
import java.math.BigDecimal;
import java.util.List;

@RestController
@RequestMapping("/api/items")
public class ItemController {

    private final ItemService itemService;

    public ItemController(ItemService itemService) {
        this.itemService = itemService;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Result<Item> create(@Valid @RequestBody ItemCreateRequest request) {
        Long sellerId = CurrentUserContext.require().getId();
        return Result.success(itemService.create(request, sellerId));
    }

    @GetMapping("/mine")
    public Result<List<Item>> listMine() {
        Long sellerId = CurrentUserContext.require().getId();
        return Result.success(itemService.listMine(sellerId));
    }

    @PublicEndpoint
    @GetMapping("/{id}")
    public Result<ItemDetailResponse> getDetail(@PathVariable("id") Long id) {
        return Result.success(itemService.getDetailView(id));
    }

    //GET /api/items?current=1&size=3
    @PublicEndpoint
    @GetMapping
    public Result<PageResult<Item>> page(
            //current从?current=1取到字符串"1"Spring转成Java的long 1
            @RequestParam(name = "current", defaultValue = "1") long current,
            @RequestParam(name = "size", defaultValue = "10") long size,
            @RequestParam(name = "categoryId", required = false) Long categoryId,
            @RequestParam(name = "status", required = false) Integer status,
            @RequestParam(name = "keyword", required = false) String keyword,
            @RequestParam(name = "minPrice", required = false) BigDecimal minPrice,
            @RequestParam(name = "maxPrice", required = false) BigDecimal maxPrice,
            @RequestParam(name = "sort", defaultValue = "latest") String sort) {
        return Result.success(itemService.page(
                current, size, categoryId, status, keyword, minPrice, maxPrice, sort));
    }

    @PutMapping("/{id}")
    public Result<Item> update(@PathVariable("id") Long id,
                               @Valid @RequestBody ItemUpdateRequest request) {
        Long operatorId = CurrentUserContext.require().getId();
        return Result.success(itemService.update(id, request, operatorId));
    }

    @PatchMapping("/{id}/status")
    public Result<Item> updateStatus(@PathVariable("id") Long id,
                                     @Valid @RequestBody ItemStatusUpdateRequest request) {
        Long operatorId = CurrentUserContext.require().getId();
        return Result.success(itemService.updateStatus(id, request.getStatus(), operatorId));
    }

    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable("id") Long id) {
        Long operatorId = CurrentUserContext.require().getId();
        itemService.delete(id, operatorId);
        return Result.success(null);
    }
}

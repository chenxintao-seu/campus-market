//项目核心入口

package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.service.ItemService;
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


@RestController
@RequestMapping("/api/items")
public class ItemController {

    private final ItemService itemService;

    public ItemController(ItemService itemService) {
        this.itemService = itemService;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)//成功返回201 Created
    public Result<Item> create(@Valid @RequestBody ItemCreateRequest request) {
        //@RequestBody：把前端发来的JSON用Jackson转成Java对象ItemCreateRequest。
        return Result.success(itemService.create(request));
        //create方法在ItemServiceImpl中实现，返回一个Item对象，Spring Boot会自动把它转成JSON返回给前端。
    }

    @GetMapping("/{id}")
    public Result<Item> getDetail(@PathVariable("id") Long id) {
        return Result.success(itemService.getDetail(id));
    }

    //GET /api/items?current=1&size=3
    @GetMapping
    public Result<PageResult<Item>> page(
            //current从?current=1取到字符串"1"Spring转成Java的long 1
            @RequestParam(name = "current", defaultValue = "1") long current,
            @RequestParam(name = "size", defaultValue = "10") long size,
            @RequestParam(name = "categoryId", required = false) Long categoryId,
            @RequestParam(name = "status", required = false) Integer status,
            @RequestParam(name = "keyword", required = false) String keyword) {
        return Result.success(itemService.page(current, size, categoryId, status, keyword));
    }

    @PutMapping("/{id}")
    public Result<Item> update(@PathVariable("id") Long id,
                       @Valid @RequestBody ItemUpdateRequest request) {
        return Result.success(itemService.update(id, request));
    }

    @DeleteMapping("/{id}")
    public Result<Void> delete(@PathVariable("id") Long id) {
        itemService.delete(id);
        return Result.success(null);
    }
}
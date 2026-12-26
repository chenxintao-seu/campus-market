package com.campusmarket.backend.service;

import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;

public interface ItemService {

    Item create(ItemCreateRequest request);

    Item getDetail(Long id);

    PageResult<Item> page(long current, long size, Long categoryId, Integer status, String keyword);

    Item update(Long id, ItemUpdateRequest request);

    void delete(Long id);
}
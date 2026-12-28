package com.campusmarket.backend.service;

import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemDetailResponse;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;
import java.math.BigDecimal;

public interface ItemService {

    Item create(ItemCreateRequest request, Long sellerId);

    Item getDetail(Long id);

    PageResult<Item> page(long current, long size, Long categoryId, Integer status,
                          String keyword, BigDecimal minPrice, BigDecimal maxPrice, String sort);

    Item update(Long id, ItemUpdateRequest request, Long operatorId);

    Item updateStatus(Long id, Integer status, Long operatorId);

    void delete(Long id, Long operatorId);

    ItemDetailResponse getDetailView(Long id);
}
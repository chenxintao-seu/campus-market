package com.campusmarket.backend.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.service.ItemService;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;

@Service
public class ItemServiceImpl implements ItemService {

    private final ItemMapper itemMapper;

    public ItemServiceImpl(ItemMapper itemMapper) {
        this.itemMapper = itemMapper;
    }

    @Override
    public Item create(ItemCreateRequest request) {
        Item item = new Item();
        item.setSellerId(request.getSellerId());
        //将ItemCreateRequest相关的属性同步给item
        item.setCategoryId(request.getCategoryId());
        item.setTitle(request.getTitle());
        item.setDescription(request.getDescription());
        item.setPrice(request.getPrice());
        item.setStatus(1); // 新增默认在售；deleted 由数据库默认 0
        itemMapper.insert(item);//做了这一步后它才成为数据库的一行
        return getDetail(item.getId());
    }

    @Override
    public Item getDetail(Long id) {
        Item item = itemMapper.selectById(id);
        if (item == null) {
            throw notFound();
        }
        return item;
    }

    @Override
    public PageResult<Item> page(long current, long size, Long categoryId, Integer status, String keyword) {
        if (current < 1) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "current 必须 >= 1");
        }
        if (size < 1 || size > 100) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "size 必须在 1 到 100 之间");
        }
        if (categoryId != null && categoryId < 1) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "categoryId 必须大于 0");
        }
        if (status != null && (status < 1 || status > 3)) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "status 只能是 1、2、3");
        }

        String normalizedKeyword = keyword == null ? null : keyword.trim();
        LambdaQueryWrapper<Item> wrapper = new LambdaQueryWrapper<>();
        wrapper.eq(categoryId != null, Item::getCategoryId, categoryId)
                .eq(status != null, Item::getStatus, status)
                .like(StringUtils.hasText(normalizedKeyword), Item::getTitle, normalizedKeyword)
                .orderByDesc(Item::getCreatedAt)
                .orderByDesc(Item::getId);

        Page<Item> result = itemMapper.selectPage(new Page<>(current, size), wrapper);
        return PageResult.from(result);
    }

    @Override
    public Item update(Long id, ItemUpdateRequest request) {
        if (itemMapper.selectById(id) == null) {
            throw notFound();
        }

        // 只放要修改的字段；createdAt、updatedAt 保持 null，交给数据库维护。
        Item toUpdate = new Item();
        toUpdate.setId(id);
        toUpdate.setCategoryId(request.getCategoryId());
        toUpdate.setTitle(request.getTitle());
        toUpdate.setDescription(request.getDescription());
        toUpdate.setPrice(request.getPrice());
        toUpdate.setStatus(request.getStatus());

        itemMapper.updateById(toUpdate);
        return getDetail(id);
    }

    @Override
    public void delete(Long id) {
        if (itemMapper.selectById(id) == null) {
            throw notFound();
        }
        int rows = itemMapper.deleteById(id);
        if (rows == 0) {
            throw notFound();
        }
    }

    private BusinessException notFound() {
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
    }
}
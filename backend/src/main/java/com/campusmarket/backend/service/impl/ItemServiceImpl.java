package com.campusmarket.backend.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.dto.ItemCreateRequest;
import com.campusmarket.backend.dto.ItemUpdateRequest;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.service.ItemService;
import com.campusmarket.backend.service.ItemImageStorageService;
import com.campusmarket.backend.dto.ItemDetailResponse;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.ItemStatus;
import com.campusmarket.backend.common.exception.BusinessException;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import java.util.Objects;
import java.math.BigDecimal;
import java.util.List;

@Service
public class ItemServiceImpl implements ItemService {

    private final ItemMapper itemMapper;
    private final ItemImageStorageService itemImageStorageService;

    private final UserMapper userMapper;

    public ItemServiceImpl(ItemMapper itemMapper,
                           ItemImageStorageService itemImageStorageService,
                           UserMapper userMapper) {
        this.itemMapper = itemMapper;
        this.itemImageStorageService = itemImageStorageService;
        this.userMapper = userMapper;
    }

    @Override
    public Item create(ItemCreateRequest request, Long sellerId) {
        String imageUrl = request.getImageUrl();
        itemImageStorageService.validateImageUrl(imageUrl);
        //create 在构造 Item 前校验，并设置图片
        Item item = new Item();
        item.setImageUrl(imageUrl);
        item.setSellerId(sellerId);
        item.setCategoryId(request.getCategoryId());
        item.setTitle(request.getTitle());
        item.setDescription(request.getDescription());
        item.setPrice(request.getPrice());
        item.setStatus(ItemStatus.ON_SALE.getCode());
        itemMapper.insert(item);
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
    public PageResult<Item> page(long current, long size, Long categoryId, Integer status,
                                 String keyword, BigDecimal minPrice, BigDecimal maxPrice,
                                 String sort) {
        if (current < 1) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "current 必须 >= 1");
        }
        if (size < 1 || size > 100) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "size 必须在 1 到 100 之间");
        }
        if (categoryId != null && categoryId < 1) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "categoryId 必须大于 0");
        }
        if (status != null && (status < ItemStatus.ON_SALE.getCode()
                || status > ItemStatus.RESERVED.getCode())) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "status 只能是 1、2、3、4");
        }
        if (minPrice != null && minPrice.signum() < 0) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "minPrice 不能为负数");
        }
        if (maxPrice != null && maxPrice.signum() < 0) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "maxPrice 不能为负数");
        }
        if (minPrice != null && maxPrice != null && minPrice.compareTo(maxPrice) > 0) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "minPrice 不能大于 maxPrice");
        }

        String normalizedKeyword = StringUtils.hasText(keyword) ? keyword.trim() : null;
        String normalizedSort = StringUtils.hasText(sort) ? sort.trim() : "latest";

        LambdaQueryWrapper<Item> wrapper = new LambdaQueryWrapper<>();
        wrapper.eq(categoryId != null, Item::getCategoryId, categoryId)
                .eq(status != null, Item::getStatus, status)
                .ge(minPrice != null, Item::getPrice, minPrice)
                .le(maxPrice != null, Item::getPrice, maxPrice)
                .and(normalizedKeyword != null,
                        w -> w.like(Item::getTitle, normalizedKeyword)
                                .or()
                                .like(Item::getDescription, normalizedKeyword));

        switch (normalizedSort) {
            case "latest" -> wrapper.orderByDesc(Item::getCreatedAt)
                    .orderByDesc(Item::getId);
            case "priceAsc" -> wrapper.orderByAsc(Item::getPrice)
                    .orderByDesc(Item::getCreatedAt).orderByDesc(Item::getId);
            case "priceDesc" -> wrapper.orderByDesc(Item::getPrice)
                    .orderByDesc(Item::getCreatedAt).orderByDesc(Item::getId);
            default -> throw new BusinessException(ErrorCode.INVALID_PARAM,
                    "sort 只支持 latest、priceAsc、priceDesc");
        }

        Page<Item> result = itemMapper.selectPage(new Page<>(current, size), wrapper);
        return PageResult.from(result);
    }

    @Override
    public Item update(Long id, ItemUpdateRequest request, Long operatorId) {
        Item current = requireOwnedItem(id, operatorId);
        if (!isEditable(current.getStatus())) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT, "当前商品状态不允许编辑");
        }
        String imageUrl = request.getImageUrl();
        itemImageStorageService.validateImageUrl(imageUrl);

        LambdaUpdateWrapper<Item> update = new LambdaUpdateWrapper<>();
        update.eq(Item::getId, id)
                .eq(Item::getSellerId, operatorId)
                .in(Item::getStatus, ItemStatus.ON_SALE.getCode(), ItemStatus.OFF_SHELF.getCode())
                .set(Item::getCategoryId, request.getCategoryId())
                .set(Item::getTitle, request.getTitle())
                .set(Item::getDescription, request.getDescription())
                .set(Item::getPrice, request.getPrice());
        if (imageUrl != null) {
            update.set(Item::getImageUrl, imageUrl);
        }
        int rows = itemMapper.update(null, update);
        if (rows == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态已变化，无法编辑，请刷新后重试");
        }
        return getDetail(id);
    }

    @Override
    public Item updateStatus(Long id, Integer status, Long operatorId) {
        Item current = requireOwnedItem(id, operatorId);
        if (!isAllowedManualStatusChange(current.getStatus(), status)) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "当前商品状态不允许执行该状态修改，请刷新后重试");
        }

        int rows = itemMapper.updateOwnerStatusIfCurrent(id, operatorId,
                current.getStatus(), status);
        if (rows == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态已变化，请刷新后重试");
        }
        return getDetail(id);
    }

    @Override
    public void delete(Long id, Long operatorId) {
        Item current = requireOwnedItem(id, operatorId);
        if (!isEditable(current.getStatus())) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT, "当前商品状态不允许删除");
        }
        int rows = itemMapper.deleteIfOwnerAndEditable(id, operatorId,
                ItemStatus.ON_SALE.getCode(), ItemStatus.OFF_SHELF.getCode());
        if (rows == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态已变化，无法删除，请刷新后重试");
        }
    }

    private BusinessException notFound() {
        return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
    }

    private boolean isEditable(Integer status) {
        return Objects.equals(status, ItemStatus.ON_SALE.getCode())
                || Objects.equals(status, ItemStatus.OFF_SHELF.getCode());
    }

    private boolean isAllowedManualStatusChange(Integer from, Integer to) {
        if (from == null || to == null) {
            return false;
        }
        boolean fromOnSale = Objects.equals(from, ItemStatus.ON_SALE.getCode());
        boolean fromOffShelf = Objects.equals(from, ItemStatus.OFF_SHELF.getCode());
        return (fromOnSale && (Objects.equals(to, ItemStatus.SOLD.getCode())
                || Objects.equals(to, ItemStatus.OFF_SHELF.getCode())))
                || (fromOffShelf && Objects.equals(to, ItemStatus.ON_SALE.getCode()));
    }

    private Item requireOwnedItem(Long id, Long operatorId) {
        Item item = itemMapper.selectById(id);
        if (item == null) {
            throw notFound();
        }
        if (!Objects.equals(item.getSellerId(), operatorId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN);
        }
        return item;
    }
    @Override
    public ItemDetailResponse getDetailView(Long id) {
        Item item = getDetail(id);
        User seller = userMapper.selectById(item.getSellerId());
        return ItemDetailResponse.from(item, seller);
    }

    @Override
    public List<Item> listMine(Long sellerId) {
        // @TableLogic 会自动追加 deleted = 0；这里只按 JWT 中的卖家 id 查询。
        return itemMapper.selectList(new LambdaQueryWrapper<Item>()
                .eq(Item::getSellerId, sellerId)
                .orderByDesc(Item::getCreatedAt)
                .orderByDesc(Item::getId));
    }
}

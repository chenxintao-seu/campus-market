package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.ItemStatus;
import com.campusmarket.backend.common.PageResult;
import com.campusmarket.backend.common.TradeOrderStatus;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.dto.AdminItemResponse;
import com.campusmarket.backend.entity.Category;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.CategoryMapper;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Collectors;

@Service
public class AdminItemService {

    private final ItemMapper itemMapper;
    private final UserMapper userMapper;
    private final CategoryMapper categoryMapper;

    public AdminItemService(ItemMapper itemMapper,
                            UserMapper userMapper,
                            CategoryMapper categoryMapper) {
        this.itemMapper = itemMapper;
        this.userMapper = userMapper;
        this.categoryMapper = categoryMapper;
    }

    public PageResult<AdminItemResponse> page(long current, long size, Integer status, String keyword) {
        if (current < 1) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "current 必须 >= 1");
        }
        if (size < 1 || size > 100) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "size 必须在 1 到 100 之间");
        }
        if (status != null && (status < 1 || status > 4)) {
            throw new BusinessException(ErrorCode.INVALID_PARAM, "status 只能是 1、2、3、4");
        }

        String normalizedKeyword = StringUtils.hasText(keyword) ? keyword.trim() : null;
        LambdaQueryWrapper<Item> wrapper = new LambdaQueryWrapper<Item>()
                .eq(status != null, Item::getStatus, status)
                .and(normalizedKeyword != null,
                        w -> w.like(Item::getTitle, normalizedKeyword)
                                .or()
                                .like(Item::getDescription, normalizedKeyword))
                .orderByDesc(Item::getCreatedAt)
                .orderByDesc(Item::getId);

        Page<Item> result = itemMapper.selectPage(new Page<>(current, size), wrapper);
        return new PageResult<>(
                toResponses(result.getRecords()),
                result.getTotal(),
                result.getCurrent(),
                result.getSize(),
                result.getPages());
    }

    public AdminItemResponse updateStatus(Long itemId, Integer targetStatus) {
        Item current = itemMapper.selectById(itemId);
        if (current == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
        }
        if (!isAdminTransitionAllowed(current.getStatus(), targetStatus)) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "管理员只能在售与已下架之间操作，已预约和已售出状态只读");
        }

        int rows = itemMapper.updateStatusByAdminIfCurrentAndNoBlockingOrder(
                itemId,
                current.getStatus(),
                targetStatus,
                TradeOrderStatus.PENDING.getCode(),
                TradeOrderStatus.LEGACY_PENDING_DELIVERY.getCode(),
                TradeOrderStatus.COMPLETED.getCode());
        if (rows == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态或关联订单已变化，无法执行管理员上下架，请刷新后重试");
        }

        Item updated = itemMapper.selectById(itemId);
        if (updated == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
        }
        return toResponses(List.of(updated)).get(0);
    }

    private boolean isAdminTransitionAllowed(Integer from, Integer to) {
        if (from == null || to == null) {
            return false;
        }
        boolean onSaleToOffShelf = Objects.equals(from, ItemStatus.ON_SALE.getCode())
                && Objects.equals(to, ItemStatus.OFF_SHELF.getCode());
        boolean offShelfToOnSale = Objects.equals(from, ItemStatus.OFF_SHELF.getCode())
                && Objects.equals(to, ItemStatus.ON_SALE.getCode());
        return onSaleToOffShelf || offShelfToOnSale;
    }

    private List<AdminItemResponse> toResponses(List<Item> items) {
        if (items.isEmpty()) {
            return List.of();
        }

        Set<Long> sellerIds = items.stream().map(Item::getSellerId).collect(Collectors.toSet());
        Set<Long> categoryIds = items.stream().map(Item::getCategoryId).collect(Collectors.toSet());

        Map<Long, String> sellerNicknames = userMapper.selectList(new LambdaQueryWrapper<User>()
                        .select(User::getId, User::getNickname)
                        .in(User::getId, sellerIds))
                .stream()
                .collect(Collectors.toMap(User::getId, User::getNickname));
        Map<Long, String> categoryNames = categoryMapper.selectList(new LambdaQueryWrapper<Category>()
                        .select(Category::getId, Category::getName)
                        .in(Category::getId, categoryIds))
                .stream()
                .collect(Collectors.toMap(Category::getId, Category::getName));

        return items.stream()
                .map(item -> new AdminItemResponse(
                        item.getId(),
                        item.getTitle(),
                        item.getImageUrl(),
                        item.getPrice(),
                        item.getStatus(),
                        item.getCategoryId(),
                        categoryNames.get(item.getCategoryId()),
                        item.getSellerId(),
                        sellerNicknames.get(item.getSellerId()),
                        item.getCreatedAt(),
                        item.getUpdatedAt()))
                .toList();
    }
}

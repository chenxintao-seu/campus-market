package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.ItemStatus;
import com.campusmarket.backend.common.TradeOrderStatus;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.dto.MyOrdersResponse;
import com.campusmarket.backend.dto.OrderViewResponse;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.TradeOrder;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.TradeOrderMapper;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
public class TradeOrderService {

    private final TradeOrderMapper tradeOrderMapper;
    private final ItemMapper itemMapper;
    private final UserMapper userMapper;

    public TradeOrderService(TradeOrderMapper tradeOrderMapper,
                             ItemMapper itemMapper,
                             UserMapper userMapper) {
        this.tradeOrderMapper = tradeOrderMapper;
        this.itemMapper = itemMapper;
        this.userMapper = userMapper;
    }

    public MyOrdersResponse listMine(Long userId) {
        List<TradeOrder> buyerOrders = tradeOrderMapper.selectList(
                new LambdaQueryWrapper<TradeOrder>()
                        .eq(TradeOrder::getBuyerId, userId)
                        .orderByDesc(TradeOrder::getCreatedAt)
                        .orderByDesc(TradeOrder::getId));
        List<TradeOrder> sellerOrders = tradeOrderMapper.selectList(
                new LambdaQueryWrapper<TradeOrder>()
                        .eq(TradeOrder::getSellerId, userId)
                        .orderByDesc(TradeOrder::getCreatedAt)
                        .orderByDesc(TradeOrder::getId));

        return new MyOrdersResponse(buildViews(buyerOrders), buildViews(sellerOrders));
    }

    @Transactional(rollbackFor = Exception.class)
    public OrderViewResponse createReservation(Long itemId, Long buyerId) {
        // 第一道闸门：在一条 UPDATE 中同时判断在售、未删除、非自己的商品，并占用它。
        int updated = itemMapper.reserveIfOnSale(itemId, buyerId,
                ItemStatus.ON_SALE.getCode(), ItemStatus.RESERVED.getCode());
        if (updated == 0) {
            Item current = itemMapper.selectById(itemId);
            if (current == null) {
                throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
            }
            if (buyerId.equals(current.getSellerId())) {
                throw new BusinessException(ErrorCode.INVALID_PARAM, "不能预约自己发布的商品");
            }
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品已不在售或已被预约，请刷新后重试");
        }

        // 此时商品行锁在当前事务手里，价格和卖家都从数据库读取，不用请求体里的任何字段。
        Item item = itemMapper.selectById(itemId);
        TradeOrder order = new TradeOrder();
        order.setBuyerId(buyerId);
        order.setSellerId(item.getSellerId());
        order.setItemId(itemId);
        order.setPrice(item.getPrice());
        order.setStatus(TradeOrderStatus.PENDING.getCode());
        try {
            tradeOrderMapper.insert(order);
        } catch (DuplicateKeyException ex) {
            // 第二道闸门：唯一索引发现已有 PENDING 时，整个事务回滚，商品自动恢复原状态。
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "该商品已有待确认预约，请刷新后重试");
        }

        TradeOrder saved = tradeOrderMapper.selectById(order.getId());
        return buildViews(List.of(saved)).get(0);
    }

    @Transactional(rollbackFor = Exception.class)
    public OrderViewResponse cancelReservation(Long orderId, Long buyerId) {
        TradeOrder order = tradeOrderMapper.selectById(orderId);
        if (order == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "预约不存在");
        }
        if (!buyerId.equals(order.getBuyerId())) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "只能取消自己的预约");
        }

        int updatedOrder = tradeOrderMapper.cancelIfPending(orderId, buyerId,
                TradeOrderStatus.PENDING.getCode(), TradeOrderStatus.CANCELLED.getCode());
        if (updatedOrder == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "预约已处理或状态已变化，请刷新后重试");
        }

        int restored = itemMapper.restoreOnSaleAfterCancel(order.getItemId(),
                ItemStatus.RESERVED.getCode(), ItemStatus.ON_SALE.getCode());
        if (restored == 0) {
            // 订单取消和商品恢复在同一个事务：商品没恢复成功，订单更新也会回滚。
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态已变化，无法恢复在售，请刷新后重试");
        }

        TradeOrder saved = tradeOrderMapper.selectById(orderId);
        return buildViews(List.of(saved)).get(0);
    }

    @Transactional(rollbackFor = Exception.class)
    public OrderViewResponse confirmReservation(Long orderId, Long sellerId) {
        TradeOrder order = tradeOrderMapper.selectById(orderId);
        if (order == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "预约不存在");
        }
        if (!sellerId.equals(order.getSellerId())) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "只能确认自己收到的预约");
        }

        int updatedOrder = tradeOrderMapper.confirmIfPending(orderId, sellerId,
                TradeOrderStatus.PENDING.getCode(), TradeOrderStatus.COMPLETED.getCode());
        if (updatedOrder == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "预约已处理或状态已变化，请刷新后重试");
        }

        int sold = itemMapper.updateOwnerStatusIfCurrent(order.getItemId(), sellerId,
                ItemStatus.RESERVED.getCode(), ItemStatus.SOLD.getCode());
        if (sold == 0) {
            throw new BusinessException(ErrorCode.STATE_CONFLICT,
                    "商品状态已变化，无法确认成交，请刷新后重试");
        }

        TradeOrder saved = tradeOrderMapper.selectById(orderId);
        return buildViews(List.of(saved)).get(0);
    }

    private List<OrderViewResponse> buildViews(List<TradeOrder> orders) {
        if (orders.isEmpty()) {
            return List.of();
        }

        Set<Long> itemIds = orders.stream()
                .map(TradeOrder::getItemId)
                .collect(Collectors.toSet());
        Map<Long, Item> itemById = itemMapper.selectBatchIds(itemIds).stream()
                .collect(Collectors.toMap(Item::getId, Function.identity()));

        Set<Long> userIds = new HashSet<>();
        for (TradeOrder order : orders) {
            userIds.add(order.getBuyerId());
            userIds.add(order.getSellerId());
        }
        Map<Long, String> nicknames = userMapper.selectBatchIds(userIds).stream()
                .collect(Collectors.toMap(User::getId, User::getNickname));

        return orders.stream()
                .map(order -> {
                    Item item = itemById.get(order.getItemId());
                    return new OrderViewResponse(
                            order.getId(), order.getItemId(),
                            item == null ? null : item.getTitle(),
                            item == null ? null : item.getImageUrl(),
                            item == null ? null : item.getStatus(),
                            order.getBuyerId(), nicknames.get(order.getBuyerId()),
                            order.getSellerId(), nicknames.get(order.getSellerId()),
                            order.getPrice(), order.getStatus(),
                            order.getCreatedAt(), order.getUpdatedAt());
                })
                .toList();
    }

    /** Day 16：只读查询一条原预约订单的既有视图，供预约提案响应附带订单状态。 */
    public OrderViewResponse getOrderView(Long orderId) {
        TradeOrder order = orderId == null ? null : tradeOrderMapper.selectById(orderId);
        if (order == null) {
            return null;
        }
        return buildViews(List.of(order)).get(0);
    }
}

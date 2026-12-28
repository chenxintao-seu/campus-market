package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.dto.FavoriteItemResponse;
import com.campusmarket.backend.dto.FavoriteStatusResponse;
import com.campusmarket.backend.entity.Favorite;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.FavoriteMapper;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
public class FavoriteService {

    private final FavoriteMapper favoriteMapper;
    private final ItemMapper itemMapper;
    private final UserMapper userMapper;

    public FavoriteService(FavoriteMapper favoriteMapper,
                           ItemMapper itemMapper,
                           UserMapper userMapper) {
        this.favoriteMapper = favoriteMapper;
        this.itemMapper = itemMapper;
        this.userMapper = userMapper;
    }

    public List<FavoriteItemResponse> listMine(Long userId) {
        List<Favorite> favorites = favoriteMapper.selectList(
                new LambdaQueryWrapper<Favorite>()
                        .eq(Favorite::getUserId, userId)
                        .orderByDesc(Favorite::getCreatedAt)
                        .orderByDesc(Favorite::getId));
        if (favorites.isEmpty()) {
            return List.of();
        }

        Set<Long> itemIds = favorites.stream()
                .map(Favorite::getItemId)
                .collect(Collectors.toSet());
        Map<Long, Item> itemById = itemMapper.selectBatchIds(itemIds).stream()
                .collect(Collectors.toMap(Item::getId, Function.identity()));
        if (itemById.isEmpty()) {
            return List.of();
        }

        Set<Long> sellerIds = itemById.values().stream()
                .map(Item::getSellerId)
                .collect(Collectors.toSet());
        Map<Long, String> sellerNames = userMapper.selectBatchIds(sellerIds).stream()
                .collect(Collectors.toMap(User::getId, User::getNickname));

        return favorites.stream()
                .filter(favorite -> itemById.containsKey(favorite.getItemId()))
                .map(favorite -> {
                    Item item = itemById.get(favorite.getItemId());
                    return new FavoriteItemResponse(
                            item.getId(), item.getCategoryId(), item.getSellerId(),
                            sellerNames.get(item.getSellerId()), item.getTitle(),
                            item.getDescription(), item.getImageUrl(), item.getPrice(),
                            item.getStatus(), favorite.getCreatedAt());
                })
                .toList();
    }

    public FavoriteStatusResponse getStatus(Long itemId, Long userId) {
        Long count = favoriteMapper.selectCount(new LambdaQueryWrapper<Favorite>()
                .eq(Favorite::getUserId, userId)
                .eq(Favorite::getItemId, itemId));
        return new FavoriteStatusResponse(count != null && count > 0);
    }

    public FavoriteStatusResponse addFavorite(Long itemId, Long userId) {
        Item item = itemMapper.selectById(itemId);
        if (item == null) {
            throw new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, "商品不存在或已删除");
        }

        Favorite favorite = new Favorite();
        favorite.setUserId(userId);
        favorite.setItemId(itemId);
        try {
            favoriteMapper.insert(favorite);
        } catch (DuplicateKeyException ignored) {
            // 数据库唯一索引拦住重复收藏；重复点击也返回“已收藏”，不产生重复行。
        }
        return new FavoriteStatusResponse(true);
    }

    public FavoriteStatusResponse removeFavorite(Long itemId, Long userId) {
        // user_id 也来自 JWT，所以既不会删掉别人收藏，也不会把“取消”做成越权入口。
        favoriteMapper.delete(new LambdaQueryWrapper<Favorite>()
                .eq(Favorite::getUserId, userId)
                .eq(Favorite::getItemId, itemId));
        return new FavoriteStatusResponse(false);
    }
}

package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.FavoriteItemResponse;
import com.campusmarket.backend.dto.FavoriteStatusResponse;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.service.FavoriteService;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/favorites")
public class FavoriteController {

    private final FavoriteService favoriteService;

    public FavoriteController(FavoriteService favoriteService) {
        this.favoriteService = favoriteService;
    }

    @GetMapping
    public Result<List<FavoriteItemResponse>> listMine() {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(favoriteService.listMine(userId));
    }

    @GetMapping("/{itemId}")
    public Result<FavoriteStatusResponse> getStatus(@PathVariable("itemId") Long itemId) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(favoriteService.getStatus(itemId, userId));
    }

    @PostMapping("/{itemId}")
    public Result<FavoriteStatusResponse> addFavorite(@PathVariable("itemId") Long itemId) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(favoriteService.addFavorite(itemId, userId));
    }

    @DeleteMapping("/{itemId}")
    public Result<FavoriteStatusResponse> removeFavorite(@PathVariable("itemId") Long itemId) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(favoriteService.removeFavorite(itemId, userId));
    }
}

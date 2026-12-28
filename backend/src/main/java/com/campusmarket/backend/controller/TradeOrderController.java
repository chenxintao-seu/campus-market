package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.MyOrdersResponse;
import com.campusmarket.backend.dto.OrderCreateRequest;
import com.campusmarket.backend.dto.OrderViewResponse;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.service.TradeOrderService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/orders")
public class TradeOrderController {

    private final TradeOrderService tradeOrderService;

    public TradeOrderController(TradeOrderService tradeOrderService) {
        this.tradeOrderService = tradeOrderService;
    }

    @GetMapping("/mine")
    public Result<MyOrdersResponse> mine() {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(tradeOrderService.listMine(userId));
    }

    // 预约只收 itemId；金额、卖家、订单状态全部由后端和数据库决定。
    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Result<OrderViewResponse> createReservation(
            @Valid @RequestBody OrderCreateRequest request) {
        Long buyerId = CurrentUserContext.require().getId();
        return Result.success(tradeOrderService.createReservation(request.getItemId(), buyerId));
    }

    @PostMapping("/{id}/cancel")
    public Result<OrderViewResponse> cancelReservation(@PathVariable("id") Long id) {
        Long buyerId = CurrentUserContext.require().getId();
        return Result.success(tradeOrderService.cancelReservation(id, buyerId));
    }

    @PostMapping("/{id}/confirm")
    public Result<OrderViewResponse> confirmReservation(@PathVariable("id") Long id) {
        Long sellerId = CurrentUserContext.require().getId();
        return Result.success(tradeOrderService.confirmReservation(id, sellerId));
    }
}

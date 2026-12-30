package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.ReservationProposalCreateRequest;
import com.campusmarket.backend.dto.ReservationProposalDecisionRequest;
import com.campusmarket.backend.dto.ReservationProposalResponse;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.service.ReservationProposalService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/** Day 16：AI 预约提案的创建（供工具）、读取和用户显式确认/取消。全部要求 JWT。 */
@RestController
@RequestMapping("/api/reservation-proposals")
public class ReservationProposalController {

    private final ReservationProposalService service;

    public ReservationProposalController(ReservationProposalService service) {
        this.service = service;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Result<ReservationProposalResponse> create(
            @Valid @RequestBody ReservationProposalCreateRequest request) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(service.create(request, userId));
    }

    @GetMapping("/{actionId}")
    public Result<ReservationProposalResponse> get(@PathVariable("actionId") String actionId) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(service.get(actionId, userId));
    }

    @PostMapping("/{actionId}/confirm")
    public Result<ReservationProposalResponse> confirm(
            @PathVariable("actionId") String actionId,
            @Valid @RequestBody ReservationProposalDecisionRequest request) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(service.confirm(actionId, request.getRequestId(), userId));
    }

    @PostMapping("/{actionId}/cancel")
    public Result<ReservationProposalResponse> cancel(
            @PathVariable("actionId") String actionId,
            @Valid @RequestBody ReservationProposalDecisionRequest request) {
        Long userId = CurrentUserContext.require().getId();
        return Result.success(service.cancel(actionId, request.getRequestId(), userId));
    }
}

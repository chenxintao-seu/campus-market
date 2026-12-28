package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.UserInfoResponse;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.security.LoginUser;
import com.campusmarket.backend.service.UserService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/user")
public class UserController {

    private final UserService userService;

    public UserController(UserService userService) {
        this.userService = userService;
    }

    @GetMapping("/me")
    public Result<UserInfoResponse> me() {
        LoginUser loginUser = CurrentUserContext.require();
        return Result.success(userService.getUserInfo(loginUser.getId()));
    }
}
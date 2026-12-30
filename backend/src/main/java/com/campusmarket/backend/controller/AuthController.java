package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.RegisterRequest;
import com.campusmarket.backend.dto.RegisterResponse;
import com.campusmarket.backend.service.UserService;
import com.campusmarket.backend.service.LoginRateLimitService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import com.campusmarket.backend.dto.LoginRequest;
import com.campusmarket.backend.dto.LoginResponse;


@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final UserService userService;
    private final LoginRateLimitService loginRateLimitService;

    public AuthController(UserService userService, LoginRateLimitService loginRateLimitService) {
        this.userService = userService;
        this.loginRateLimitService = loginRateLimitService;
    }

    @PostMapping("/register")
    @ResponseStatus(HttpStatus.CREATED)
    public Result<RegisterResponse> register(@Valid @RequestBody RegisterRequest request) {
        RegisterResponse response = userService.register(request);
        return Result.success("注册成功", response);
    }

    //@PostMapping("/login")配合类上的 @RequestMapping("/api/auth")，就是POST /api/auth/login
    @PostMapping("/login")
    public Result<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        loginRateLimitService.checkAndIncrement(request.getUsername());
        return Result.success("登录成功", userService.login(request));
    }
}

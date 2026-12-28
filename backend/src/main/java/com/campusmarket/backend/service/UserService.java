package com.campusmarket.backend.service;

import com.campusmarket.backend.dto.LoginRequest;
import com.campusmarket.backend.dto.LoginResponse;
import com.campusmarket.backend.dto.RegisterRequest;
import com.campusmarket.backend.dto.RegisterResponse;
import com.campusmarket.backend.dto.UserInfoResponse;

public interface UserService {

    RegisterResponse register(RegisterRequest request);

    LoginResponse login(LoginRequest request);
    UserInfoResponse getUserInfo(Long userId);
}
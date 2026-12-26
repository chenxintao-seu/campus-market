package com.campusmarket.backend.service;

import com.campusmarket.backend.dto.RegisterRequest;
import com.campusmarket.backend.dto.RegisterResponse;

public interface UserService {

    RegisterResponse register(RegisterRequest request);
}
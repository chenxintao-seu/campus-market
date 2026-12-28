package com.campusmarket.backend.dto;

import java.time.LocalDateTime;

public record AdminUserResponse(
        Long id,
        String username,
        String nickname,
        String role,
        Integer status,
        LocalDateTime createdAt
) {
}

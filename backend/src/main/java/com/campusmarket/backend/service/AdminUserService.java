package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.dto.AdminUserResponse;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class AdminUserService {

    private final UserMapper userMapper;

    public AdminUserService(UserMapper userMapper) {
        this.userMapper = userMapper;
    }

    public List<AdminUserResponse> listUsers() {
        // 数据库只查白名单列；响应 DTO 也没有 passwordHash、phone 等字段。
        List<User> users = userMapper.selectList(new LambdaQueryWrapper<User>()
                .select(User::getId, User::getUsername, User::getNickname,
                        User::getRole, User::getStatus, User::getCreatedAt)
                .orderByAsc(User::getId));
        return users.stream()
                .map(user -> new AdminUserResponse(
                        user.getId(),
                        user.getUsername(),
                        user.getNickname(),
                        user.getRole(),
                        user.getStatus(),
                        user.getCreatedAt()))
                .toList();
    }
}

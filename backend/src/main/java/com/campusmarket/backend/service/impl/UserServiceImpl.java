package com.campusmarket.backend.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.dto.RegisterRequest;
import com.campusmarket.backend.dto.RegisterResponse;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import com.campusmarket.backend.service.UserService;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

@Service
public class UserServiceImpl implements UserService {

    private final UserMapper userMapper;
    private final PasswordEncoder passwordEncoder;

    public UserServiceImpl(UserMapper userMapper, PasswordEncoder passwordEncoder) {
        this.userMapper = userMapper;
        this.passwordEncoder = passwordEncoder;
    }

    @Override
    public RegisterResponse register(RegisterRequest request) {
        String username = request.getUsername();

        Long existingCount = userMapper.selectCount(
                new LambdaQueryWrapper<User>().eq(User::getUsername, username)
        );
        if (existingCount > 0) {
            throw new BusinessException(ErrorCode.USERNAME_ALREADY_EXISTS);
        }

        User user = new User();
        user.setUsername(username);
        user.setPasswordHash(passwordEncoder.encode(request.getPassword()));
        user.setNickname(request.getNickname());
        user.setStatus(1);

        try {
            userMapper.insert(user);
        } catch (DuplicateKeyException ex) {
            // 并发注册时，两个请求可能同时通过上面的预查；
            // 数据库唯一索引最终拦住其中一个，这里转换成同样的业务错误。
            throw new BusinessException(ErrorCode.USERNAME_ALREADY_EXISTS);
        }

        return new RegisterResponse(user.getId(), user.getUsername(), user.getNickname());
    }
}
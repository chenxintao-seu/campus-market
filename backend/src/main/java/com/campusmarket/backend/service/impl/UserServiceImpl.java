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
import com.campusmarket.backend.dto.LoginRequest;
import com.campusmarket.backend.dto.LoginResponse;
import com.campusmarket.backend.dto.UserInfoResponse;
import com.campusmarket.backend.service.JwtService;

@Service
public class UserServiceImpl implements UserService {

    private final UserMapper userMapper;
    private final PasswordEncoder passwordEncoder;
    private final JwtService jwtService;

    public UserServiceImpl(UserMapper userMapper,
                           PasswordEncoder passwordEncoder,
                           JwtService jwtService) {
        this.userMapper = userMapper;
        this.passwordEncoder = passwordEncoder;
        this.jwtService = jwtService;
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
        user.setRole("USER");

        try {
            userMapper.insert(user);
        } catch (DuplicateKeyException ex) {
            // 并发注册时，两个请求可能同时通过上面的预查；
            // 数据库唯一索引最终拦住其中一个，这里转换成同样的业务错误。
            throw new BusinessException(ErrorCode.USERNAME_ALREADY_EXISTS);
        }

        return new RegisterResponse(user.getId(), user.getUsername(), user.getNickname());
    }
    @Override
    public LoginResponse login(LoginRequest request) {
        User user = userMapper.selectOne(
                new LambdaQueryWrapper<User>().eq(User::getUsername, request.getUsername())
        );

        // user 为 null 时，|| 会短路，不会进 matches；三种失败统一走同一个错误
        if (user == null
                || !passwordEncoder.matches(request.getPassword(), user.getPasswordHash())
                || !Integer.valueOf(1).equals(user.getStatus())) {
            throw new BusinessException(ErrorCode.INVALID_CREDENTIALS);
        }

        String token = jwtService.generateToken(user);
        UserInfoResponse publicUser = new UserInfoResponse(
                user.getId(), user.getUsername(), user.getNickname(), user.getRole()
        );
        return new LoginResponse(token, publicUser);
    }

    //按当前登录用户的 id 查数据库，取得最新的 nickname 和 role
    @Override
    public UserInfoResponse getUserInfo(Long userId) {
        User user = userMapper.selectById(userId);

        if (user == null || !Integer.valueOf(1).equals(user.getStatus())) {
            throw new BusinessException(ErrorCode.UNAUTHORIZED);
        }

        return new UserInfoResponse(
                user.getId(), user.getUsername(), user.getNickname(), user.getRole()
        );
    }
}
package com.campusmarket.backend.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import com.campusmarket.backend.security.CurrentUserContext;
import org.springframework.stereotype.Service;

@Service
public class AdminAccessService {

    private static final String ADMIN_ROLE = "ADMIN";
    private static final int ACTIVE_STATUS = 1;

    private final UserMapper userMapper;

    public AdminAccessService(UserMapper userMapper) {
        this.userMapper = userMapper;
    }

    public void requireAdmin() {
        Long userId = CurrentUserContext.require().getId();
        // 只取鉴权需要的列，不读取密码哈希或手机号。
        User current = userMapper.selectOne(new LambdaQueryWrapper<User>()
                .select(User::getId, User::getRole, User::getStatus)
                .eq(User::getId, userId));

        // 账号被删除或停用后，之前签发的 token 不能继续访问管理接口。
        if (current == null || !Integer.valueOf(ACTIVE_STATUS).equals(current.getStatus())) {
            throw new BusinessException(ErrorCode.UNAUTHORIZED);
        }
        // 不采用 token 里的 role；提升或撤销管理员后，下一次请求立即按数据库角色判断。
        if (!ADMIN_ROLE.equals(current.getRole())) {
            throw new BusinessException(ErrorCode.ADMIN_REQUIRED);
        }
    }
}

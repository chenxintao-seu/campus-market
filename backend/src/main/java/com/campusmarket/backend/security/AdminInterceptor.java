package com.campusmarket.backend.security;

import com.campusmarket.backend.service.AdminAccessService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

@Component
public class AdminInterceptor implements HandlerInterceptor {

    private final AdminAccessService adminAccessService;

    public AdminInterceptor(AdminAccessService adminAccessService) {
        this.adminAccessService = adminAccessService;
    }

    @Override
    public boolean preHandle(HttpServletRequest request,
                             HttpServletResponse response,
                             Object handler) {
        // JwtInterceptor 先完成身份认证并设置 CurrentUserContext，这里再查库做管理员授权。
        adminAccessService.requireAdmin();
        return true;
    }
}

package com.campusmarket.backend.config;

import jakarta.annotation.PostConstruct;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

import java.time.Duration;

/**
 * 登录限流配置：阈值和窗口来自 application.properties；故障策略本轮按已确认的 fail-open 实现。
 */
@Component
@ConfigurationProperties(prefix = "campus.rate-limit.login")
public class LoginRateLimitProperties {

    private long maxRequests;
    private Duration window;

    public long getMaxRequests() {
        return maxRequests;
    }

    public void setMaxRequests(long maxRequests) {
        this.maxRequests = maxRequests;
    }

    public Duration getWindow() {
        return window;
    }

    public void setWindow(Duration window) {
        this.window = window;
    }

    @PostConstruct
    void validate() {
        if (maxRequests <= 0) {
            throw new IllegalArgumentException("campus.rate-limit.login.max-requests 必须大于 0");
        }
        if (window == null || window.toSeconds() < 1) {
            throw new IllegalArgumentException("campus.rate-limit.login.window 至少为 1 秒");
        }
    }
}

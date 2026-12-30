package com.campusmarket.backend.service;

import com.campusmarket.backend.common.exception.RateLimitExceededException;
import com.campusmarket.backend.config.LoginRateLimitProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.text.Normalizer;
import java.util.HexFormat;
import java.util.Locale;

/**
 * 登录按用户名限流：Key 里只放规范化用户名的 SHA-256，不存原始用户名。
 */
@Service
public class LoginRateLimitService {

    private static final Logger log = LoggerFactory.getLogger(LoginRateLimitService.class);
    private static final String KEY_PREFIX = "campus:ratelimit:login:username:";

    private final RedisFixedWindowRateLimiter rateLimiter;
    private final LoginRateLimitProperties properties;

    public LoginRateLimitService(RedisFixedWindowRateLimiter rateLimiter,
                                 LoginRateLimitProperties properties) {
        this.rateLimiter = rateLimiter;
        this.properties = properties;
    }

    public void checkAndIncrement(String username) {
        String key = keyForUsername(username);
        RedisFixedWindowRateLimiter.RateLimitDecision decision;
        try {
            decision = rateLimiter.tryAcquire(key, properties.getMaxRequests(), properties.getWindow());
        } catch (DataAccessException ex) {
            // 已确认的策略：登录 fail-open；只记异常类型，不记录用户名、密码或连接配置。
            log.warn("login-ratelimit UNAVAILABLE action=fail-open error={}", ex.getClass().getSimpleName());
            return;
        }
        if (!decision.allowed()) {
            throw new RateLimitExceededException(decision.retryAfterSeconds());
        }
    }

    String keyForUsername(String username) {
        String normalized = Normalizer.normalize(username == null ? "" : username.strip(), Normalizer.Form.NFKC)
                .toLowerCase(Locale.ROOT);
        byte[] digest;
        try {
            digest = MessageDigest.getInstance("SHA-256")
                    .digest(normalized.getBytes(StandardCharsets.UTF_8));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
        return KEY_PREFIX + HexFormat.of().formatHex(digest);
    }
}

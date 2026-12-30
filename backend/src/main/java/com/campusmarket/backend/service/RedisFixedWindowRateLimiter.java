package com.campusmarket.backend.service;

import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;

/**
 * Redis 固定窗口计数：INCR、设置 TTL、读取 TTL 都由同一段 Lua 原子完成。
 */
@Service
public class RedisFixedWindowRateLimiter {

    private static final DefaultRedisScript<List> FIXED_WINDOW_SCRIPT = new DefaultRedisScript<>(
            """
                    local count = redis.call('INCR', KEYS[1])
                    if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
                    local ttl = redis.call('TTL', KEYS[1])
                    if ttl < 0 then
                        redis.call('EXPIRE', KEYS[1], ARGV[1])
                        ttl = tonumber(ARGV[1])
                    end
                    return {count, ttl}
                    """,
            List.class);

    private final StringRedisTemplate redis;

    public RedisFixedWindowRateLimiter(StringRedisTemplate redis) {
        this.redis = redis;
    }

    public RateLimitDecision tryAcquire(String key, long maxRequests, Duration window) {
        if (maxRequests <= 0) {
            throw new IllegalArgumentException("maxRequests 必须大于 0");
        }
        long windowSeconds = window.toSeconds();
        if (windowSeconds < 1) {
            throw new IllegalArgumentException("window 至少为 1 秒");
        }

        List<?> values = redis.execute(FIXED_WINDOW_SCRIPT, List.of(key), Long.toString(windowSeconds));
        if (values == null || values.size() < 2
                || !(values.get(0) instanceof Number) || !(values.get(1) instanceof Number)) {
            throw new IllegalStateException("Redis 限流脚本返回格式不符合预期");
        }

        long count = ((Number) values.get(0)).longValue();
        long ttlSeconds = ((Number) values.get(1)).longValue();
        return new RateLimitDecision(count <= maxRequests, Math.max(1L, ttlSeconds));
    }

    public record RateLimitDecision(boolean allowed, long retryAfterSeconds) {
    }
}

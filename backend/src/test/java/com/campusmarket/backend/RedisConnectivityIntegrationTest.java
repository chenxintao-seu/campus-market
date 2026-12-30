package com.campusmarket.backend;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.RedisCallback;
import org.springframework.data.redis.core.StringRedisTemplate;

import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 验证 Spring Boot 能连接本机 Redis，并完成带 TTL 的写入、读取和删除。
 * 只使用随机测试 Key；不使用 FLUSHDB/FLUSHALL，也不触碰任何业务数据。
 */
@SpringBootTest
class RedisConnectivityIntegrationTest {

    private static final String TEST_KEY_PREFIX = "campus:test:redis-connectivity:";

    @Autowired
    private StringRedisTemplate redis;

    @Test
    void pingReturnsPong() {
        String reply = redis.execute((RedisCallback<String>) connection -> connection.ping());
        assertEquals("PONG", reply);
    }

    @Test
    void temporaryKeyRoundTripsAndIsDeleted() {
        String key = TEST_KEY_PREFIX + UUID.randomUUID();
        String value = "probe-" + UUID.randomUUID();
        try {
            redis.opsForValue().set(key, value, Duration.ofSeconds(30));

            assertEquals(value, redis.opsForValue().get(key));
            Long ttlSeconds = redis.getExpire(key, TimeUnit.SECONDS);
            assertNotNull(ttlSeconds);
            assertTrue(ttlSeconds > 0 && ttlSeconds <= 30,
                    "probe key should have a short positive TTL");

            assertTrue(Boolean.TRUE.equals(redis.delete(key)), "probe key should be deleted");
            assertFalse(Boolean.TRUE.equals(redis.hasKey(key)), "probe key should not remain");
        } finally {
            redis.delete(key);
        }
    }
}

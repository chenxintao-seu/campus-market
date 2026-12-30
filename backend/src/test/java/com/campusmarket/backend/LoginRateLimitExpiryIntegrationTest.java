package com.campusmarket.backend;

import com.campusmarket.backend.config.LoginRateLimitProperties;
import com.campusmarket.backend.security.CurrentUserContext;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

@SpringBootTest(properties = {
        "campus.rate-limit.login.max-requests=2",
        "campus.rate-limit.login.window=3s"
})
@AutoConfigureMockMvc
@Transactional
class LoginRateLimitExpiryIntegrationTest {

    private static final String PASSWORD = "D12Test#2026";
    private static final String WRONG_PASSWORD = "WrongD12#2026";
    private static final String LOGIN_KEYS_PATTERN = "campus:ratelimit:login:username:*";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private StringRedisTemplate redis;

    @Autowired
    private LoginRateLimitProperties properties;

    private Set<String> keysBefore;

    @BeforeEach
    void rememberExistingLoginKeys() {
        keysBefore = new HashSet<>(currentLoginKeys());
    }

    @AfterEach
    void cleanKeysCreatedByThisTest() {
        Set<String> newKeys = currentLoginKeys();
        newKeys.removeAll(keysBefore);
        if (!newKeys.isEmpty()) {
            redis.delete(newKeys);
        }
        CurrentUserContext.clear();
    }

    @Test
    void configuredThresholdAppliesThenWindowExpiryAllowsLoginAgain() throws Exception {
        assertEquals(2, properties.getMaxRequests());
        assertEquals(Duration.ofSeconds(3), properties.getWindow());

        String username = newUsername();
        register(username);

        assertEquals(401, login(username, WRONG_PASSWORD).getResponse().getStatus());
        assertEquals(401, login(username, WRONG_PASSWORD).getResponse().getStatus());
        MvcResult blocked = login(username, PASSWORD);
        assertEquals(429, blocked.getResponse().getStatus());
        long retryAfter = Long.parseLong(blocked.getResponse().getHeader(HttpHeaders.RETRY_AFTER));
        assertTrue(retryAfter >= 1 && retryAfter <= 3, "Retry-After 应来自 3 秒窗口");

        Set<String> newKeys = currentLoginKeys();
        newKeys.removeAll(keysBefore);
        assertEquals(1, newKeys.size());
        String key = newKeys.iterator().next();
        Long ttlMillis = redis.getExpire(key, TimeUnit.MILLISECONDS);
        assertNotNull(ttlMillis);
        assertTrue(ttlMillis > 0 && ttlMillis <= 3000);

        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(7);
        while (Boolean.TRUE.equals(redis.hasKey(key)) && System.nanoTime() < deadline) {
            Thread.sleep(50);
        }
        assertFalse(Boolean.TRUE.equals(redis.hasKey(key)), "限流 Key 应随窗口 TTL 到期自动消失");

        MvcResult afterExpiry = login(username, PASSWORD);
        JsonNode root = objectMapper.readTree(afterExpiry.getResponse().getContentAsByteArray());
        assertEquals(200, afterExpiry.getResponse().getStatus());
        assertEquals(0, root.path("code").asInt());
        assertFalse(root.at("/data/token").asText().isBlank());
        assertTrue(Boolean.TRUE.equals(redis.hasKey(key)), "窗口过期后的首次请求应重新建立计数 Key");
        Long resetTtl = redis.getExpire(key, TimeUnit.MILLISECONDS);
        assertNotNull(resetTtl);
        assertTrue(resetTtl > 0 && resetTtl <= 3000);
    }

    private String newUsername() {
        return "d12e_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }

    private void register(String username) throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", PASSWORD,
                "nickname", "Day12 Tester"
        ));
        MvcResult result = mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andReturn();
        assertEquals(201, result.getResponse().getStatus());
    }

    private MvcResult login(String username, String password) throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", password
        ));
        return mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andReturn();
    }

    private Set<String> currentLoginKeys() {
        Set<String> keys = redis.keys(LOGIN_KEYS_PATTERN);
        return keys == null ? new HashSet<>() : new HashSet<>(keys);
    }
}

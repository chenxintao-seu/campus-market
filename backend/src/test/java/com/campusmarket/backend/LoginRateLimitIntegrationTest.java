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
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class LoginRateLimitIntegrationTest {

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
    void sixthAttemptForSameUsernameGets429WithRetryAfter() throws Exception {
        assertEquals(5, properties.getMaxRequests());
        assertEquals(Duration.ofSeconds(60), properties.getWindow());

        String username = newUsername();
        register(username);

        for (int attempt = 1; attempt <= 5; attempt++) {
            MvcResult result = login(username, WRONG_PASSWORD);
            assertEquals(401, result.getResponse().getStatus());
            assertEquals(40101, readJson(result).path("code").asInt());
        }

        // 第 6 次即使密码正确也应先被限流挡住，不进入 userService.login。
        MvcResult blocked = login(username, PASSWORD);
        assertEquals(429, blocked.getResponse().getStatus());
        JsonNode body = readJson(blocked);
        assertEquals(42901, body.path("code").asInt());
        assertEquals("登录尝试过于频繁，请稍后重试", body.path("message").asText());
        assertTrue(body.path("data").isNull());
        assertFalse(blocked.getResponse().getContentAsString().contains("token"));

        String retryAfterHeader = blocked.getResponse().getHeader(HttpHeaders.RETRY_AFTER);
        assertNotNull(retryAfterHeader);
        long retryAfter = Long.parseLong(retryAfterHeader);
        assertTrue(retryAfter >= 1 && retryAfter <= 60, "Retry-After 应为窗口内的正整数秒");

        Set<String> newKeys = currentLoginKeys();
        newKeys.removeAll(keysBefore);
        assertEquals(1, newKeys.size(), "同一用户名应只产生一个限流 Key");
        String key = newKeys.iterator().next();
        assertFalse(key.toLowerCase(Locale.ROOT).contains(username.toLowerCase(Locale.ROOT)),
                "Key 中不应放原始用户名");
        Long ttlSeconds = redis.getExpire(key, TimeUnit.SECONDS);
        assertNotNull(ttlSeconds);
        assertTrue(ttlSeconds > 0 && ttlSeconds <= 60, "限流 Key 必须有 TTL");
    }

    @Test
    void anotherUsernameHasAnIndependentCounter() throws Exception {
        String blockedUsername = newUsername();
        String otherUsername = newUsername();
        register(blockedUsername);
        register(otherUsername);

        for (int attempt = 0; attempt < 5; attempt++) {
            assertEquals(401, login(blockedUsername, WRONG_PASSWORD).getResponse().getStatus());
        }
        assertEquals(429, login(blockedUsername, PASSWORD).getResponse().getStatus());
        assertEquals(401, login(otherUsername, WRONG_PASSWORD).getResponse().getStatus(),
                "按用户名限流不应连坐另一个用户名");
    }

    @Test
    void caseAndWhitespaceVariantsShareOneNormalizedCounter() throws Exception {
        String username = "D12Mix_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        register(username);

        List<String> variants = List.of(
                username.toLowerCase(Locale.ROOT),
                username.toUpperCase(Locale.ROOT),
                "  " + username + "  ",
                "\t" + username.toLowerCase(Locale.ROOT) + "\n",
                username
        );
        for (String variant : variants) {
            assertEquals(401, login(variant, WRONG_PASSWORD).getResponse().getStatus());
        }

        assertEquals(429, login(username, PASSWORD).getResponse().getStatus(),
                "大小写/首尾空白变体应共用同一个规范化用户名的计数");
    }

    private String newUsername() {
        return "d12u_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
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

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private Set<String> currentLoginKeys() {
        Set<String> keys = redis.keys(LOGIN_KEYS_PATTERN);
        return keys == null ? new HashSet<>() : new HashSet<>(keys);
    }
}

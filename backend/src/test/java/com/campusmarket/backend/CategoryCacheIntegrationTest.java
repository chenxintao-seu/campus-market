package com.campusmarket.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.time.Duration;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {
        "campus.cache.categories.key=campus:test:category-cache:hit-miss",
        "campus.cache.categories.ttl=5m"
})
@AutoConfigureMockMvc
@ExtendWith(OutputCaptureExtension.class)
class CategoryCacheIntegrationTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private StringRedisTemplate redis;

    @Autowired
    private ObjectMapper objectMapper;

    @Value("${campus.cache.categories.key}")
    private String cacheKey;

    @BeforeEach
    @AfterEach
    void clearTestCacheKey() {
        redis.delete(cacheKey);
    }

    @Test
    void firstCallMissesThenSecondCallHitsWithTtl(CapturedOutput output) throws Exception {
        assertFalse(Boolean.TRUE.equals(redis.hasKey(cacheKey)));

        JsonNode first = getCategoriesData();
        assertTrue(first.isArray() && first.size() > 0, "数据库应有分类，cache miss 才能回填");

        String cachedJson = redis.opsForValue().get(cacheKey);
        assertNotNull(cachedJson, "第一次 miss 后应把分类写回 Redis");
        assertEquals(first, objectMapper.readTree(cachedJson));

        Long ttlSeconds = redis.getExpire(cacheKey, TimeUnit.SECONDS);
        assertNotNull(ttlSeconds);
        assertTrue(ttlSeconds > 0 && ttlSeconds <= 300, "缓存 Key 必须有不超过配置窗口的正 TTL");

        String logsAfterFirst = output.getOut();
        assertTrue(logsAfterFirst.contains("category-cache MISS key=" + cacheKey));
        assertTrue(logsAfterFirst.contains("category-cache FILL key=" + cacheKey));

        JsonNode second = getCategoriesData();
        assertEquals(first, second);
        assertTrue(output.getOut().contains("category-cache HIT key=" + cacheKey));
    }

    @Test
    void cacheHitReturnsRedisValueWithoutReadingMysql(CapturedOutput output) throws Exception {
        redis.opsForValue().set(cacheKey,
                "[{\"id\":987654321,\"name\":\"cache-hit-sentinel\"}]",
                Duration.ofSeconds(30));

        JsonNode data = getCategoriesData();
        assertEquals(1, data.size());
        assertEquals(987654321L, data.get(0).path("id").asLong());
        assertEquals("cache-hit-sentinel", data.get(0).path("name").asText());
        assertTrue(output.getOut().contains("category-cache HIT key=" + cacheKey));
        assertFalse(output.getOut().contains("category-cache MISS key=" + cacheKey));
    }

    @Test
    void malformedCachedJsonIsTreatedAsMissAndRepaired(CapturedOutput output) throws Exception {
        redis.opsForValue().set(cacheKey, "{not-json", Duration.ofSeconds(30));

        JsonNode data = getCategoriesData();
        assertTrue(data.isArray() && data.size() > 0);
        String repaired = redis.opsForValue().get(cacheKey);
        assertNotNull(repaired);
        assertEquals(data, objectMapper.readTree(repaired));
        assertTrue(output.getOut().contains("category-cache INVALID_PAYLOAD key=" + cacheKey));
    }

    @Test
    void cachedJsonNullIsTreatedAsInvalidAndReloadsFromMysql(CapturedOutput output) throws Exception {
        redis.opsForValue().set(cacheKey, "null", Duration.ofSeconds(30));

        JsonNode data = getCategoriesData();
        assertTrue(data.isArray() && data.size() > 0);
        assertTrue(output.getOut().contains("category-cache INVALID_PAYLOAD key=" + cacheKey));
    }

    @Test
    void cachedEmptyArrayIsAValidHitNotAMiss(CapturedOutput output) throws Exception {
        redis.opsForValue().set(cacheKey, "[]", Duration.ofSeconds(30));

        JsonNode data = getCategoriesData();
        assertTrue(data.isArray() && data.isEmpty());
        assertTrue(output.getOut().contains("category-cache HIT key=" + cacheKey));
        assertFalse(output.getOut().contains("category-cache MISS key=" + cacheKey));
    }

    private JsonNode getCategoriesData() throws Exception {
        MvcResult result = mockMvc.perform(get("/api/categories"))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode root = objectMapper.readTree(result.getResponse().getContentAsByteArray());
        assertEquals(0, root.path("code").asInt());
        return root.path("data");
    }
}

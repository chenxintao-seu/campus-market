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

import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {
        "campus.cache.categories.key=campus:test:category-cache:ttl",
        "campus.cache.categories.ttl=2s"
})
@AutoConfigureMockMvc
@ExtendWith(OutputCaptureExtension.class)
class CategoryCacheTtlIntegrationTest {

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
    void shortTtlExpiresThenNextRequestMissesAndReloads(CapturedOutput output) throws Exception {
        JsonNode first = getCategoriesData();
        assertTrue(Boolean.TRUE.equals(redis.hasKey(cacheKey)), "第一次请求应回填 Key");

        Long ttlMillis = redis.getExpire(cacheKey, TimeUnit.MILLISECONDS);
        assertNotNull(ttlMillis);
        assertTrue(ttlMillis > 0 && ttlMillis <= 2000, "测试用短 TTL 应为 2 秒");

        int missesAfterFirst = occurrences(output.getOut(), "category-cache MISS key=" + cacheKey);
        assertEquals(1, missesAfterFirst);

        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(6);
        while (Boolean.TRUE.equals(redis.hasKey(cacheKey)) && System.nanoTime() < deadline) {
            Thread.sleep(50);
        }
        assertFalse(Boolean.TRUE.equals(redis.hasKey(cacheKey)), "Key 应随 TTL 到期自动消失");

        JsonNode afterExpiry = getCategoriesData();
        assertEquals(first, afterExpiry);
        assertTrue(occurrences(output.getOut(), "category-cache MISS key=" + cacheKey) > missesAfterFirst,
                "TTL 到期后应重新 miss 并回查 MySQL");
        assertTrue(Boolean.TRUE.equals(redis.hasKey(cacheKey)), "重新 miss 后应再次回填 Key");
        Long renewedTtl = redis.getExpire(cacheKey, TimeUnit.MILLISECONDS);
        assertNotNull(renewedTtl);
        assertTrue(renewedTtl > 0 && renewedTtl <= 2000);
    }

    private JsonNode getCategoriesData() throws Exception {
        MvcResult result = mockMvc.perform(get("/api/categories"))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode root = objectMapper.readTree(result.getResponse().getContentAsByteArray());
        assertEquals(0, root.path("code").asInt());
        return root.path("data");
    }

    private static int occurrences(String text, String needle) {
        int count = 0;
        int from = 0;
        while ((from = text.indexOf(needle, from)) >= 0) {
            count++;
            from += needle.length();
        }
        return count;
    }
}

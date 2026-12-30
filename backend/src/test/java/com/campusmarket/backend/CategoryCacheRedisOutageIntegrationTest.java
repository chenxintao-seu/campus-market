package com.campusmarket.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.io.IOException;
import java.net.ServerSocket;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest(properties = {
        "campus.cache.categories.key=campus:test:category-cache:outage",
        "campus.cache.categories.ttl=2m",
        "spring.data.redis.timeout=300ms",
        "spring.data.redis.connect-timeout=300ms"
})
@AutoConfigureMockMvc
@ExtendWith(OutputCaptureExtension.class)
class CategoryCacheRedisOutageIntegrationTest {

    private static final int CLOSED_PORT = findClosedPort();

    @DynamicPropertySource
    static void pointRedisToAnUnusedPort(DynamicPropertyRegistry registry) {
        registry.add("spring.data.redis.port", () -> CLOSED_PORT);
    }

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Value("${campus.cache.categories.key}")
    private String cacheKey;

    @Test
    void redisUnavailableFallsBackToMysqlAndStillReturns200(CapturedOutput output) throws Exception {
        MvcResult result = mockMvc.perform(get("/api/categories"))
                .andExpect(status().isOk())
                .andReturn();

        JsonNode root = objectMapper.readTree(result.getResponse().getContentAsByteArray());
        assertEquals(0, root.path("code").asInt());
        JsonNode data = root.path("data");
        assertTrue(data.isArray() && data.size() > 0, "应回退到 MySQL 拿到分类");
        assertTrue(output.getOut().contains("category-cache UNAVAILABLE key=" + cacheKey));
        assertTrue(output.getOut().contains("action=fallback-mysql"));
    }

    private static int findClosedPort() {
        try (ServerSocket socket = new ServerSocket(0)) {
            return socket.getLocalPort();
        } catch (IOException ex) {
            throw new ExceptionInInitializerError(ex);
        }
    }
}

package com.campusmarket.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.net.ServerSocket;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

@SpringBootTest(properties = {
        "spring.data.redis.timeout=300ms",
        "spring.data.redis.connect-timeout=300ms"
})
@AutoConfigureMockMvc
@Transactional
@ExtendWith(OutputCaptureExtension.class)
class LoginRateLimitRedisOutageIntegrationTest {

    private static final String PASSWORD = "D12Test#2026";
    private static final int CLOSED_PORT = findClosedPort();

    @DynamicPropertySource
    static void pointRedisToAnUnusedPort(DynamicPropertyRegistry registry) {
        registry.add("spring.data.redis.port", () -> CLOSED_PORT);
    }

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void redisOutageUsesFailOpenAndLoginStillSucceeds(CapturedOutput output) throws Exception {
        String username = "d12o_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        String registerBody = objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", PASSWORD,
                "nickname", "Day12 Tester"
        ));
        MvcResult registered = mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerBody))
                .andReturn();
        assertEquals(201, registered.getResponse().getStatus());

        String loginBody = objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", PASSWORD
        ));
        MvcResult result = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginBody))
                .andReturn();

        JsonNode root = objectMapper.readTree(result.getResponse().getContentAsByteArray());
        assertEquals(200, result.getResponse().getStatus(), "已确认登录 fail-open：Redis 故障也应能登录");
        assertEquals(0, root.path("code").asInt());
        assertFalse(root.at("/data/token").asText().isBlank());
        assertTrue(output.getOut().contains("login-ratelimit UNAVAILABLE action=fail-open"),
                "应记录限流存储不可用并声明 fail-open");
    }

    private static int findClosedPort() {
        try (ServerSocket socket = new ServerSocket(0)) {
            return socket.getLocalPort();
        } catch (IOException ex) {
            throw new ExceptionInInitializerError(ex);
        }
    }
}

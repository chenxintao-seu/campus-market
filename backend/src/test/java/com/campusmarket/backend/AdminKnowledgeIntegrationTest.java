package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import com.campusmarket.backend.security.CurrentUserContext;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class AdminKnowledgeIntegrationTest {

    private static final String PASSWORD = "Day15AdminTest#2026";
    private static final String INTERNAL_TOKEN = "spring-integration-the-only-internal-token";
    private static final AtomicReference<String> LAST_PATH = new AtomicReference<>();
    private static final AtomicReference<String> LAST_TOKEN = new AtomicReference<>();
    private static final AtomicReference<String> LAST_AUTHORIZATION = new AtomicReference<>();
    private static final AtomicReference<Integer> FORCED_STATUS = new AtomicReference<>();
    private static final AtomicReference<String> FORCED_BODY = new AtomicReference<>("{}");
    private static final HttpServer UPSTREAM = startUpstream();

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private UserMapper userMapper;

    private static HttpServer startUpstream() {
        try {
            HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            server.createContext("/internal/admin/knowledge", exchange -> {
                try {
                    exchange.getRequestBody().readAllBytes();
                    LAST_PATH.set(exchange.getRequestURI().getPath());
                    LAST_TOKEN.set(exchange.getRequestHeaders().getFirst("X-Agent-Internal-Token"));
                    LAST_AUTHORIZATION.set(exchange.getRequestHeaders().getFirst(HttpHeaders.AUTHORIZATION));
                    if (!INTERNAL_TOKEN.equals(LAST_TOKEN.get())) {
                        respond(exchange, 403, "{\"detail\":\"内部管理接口凭据无效\"}");
                        return;
                    }
                    Integer forced = FORCED_STATUS.get();
                    if (forced != null) {
                        respond(exchange, forced, FORCED_BODY.get());
                        return;
                    }
                    String path = exchange.getRequestURI().getPath();
                    String method = exchange.getRequestMethod();
                    if ("GET".equals(method) && path.endsWith("/documents") && !path.contains("/documents/")) {
                        respond(exchange, 200, "{\"documents\":[],\"doc_count\":12,\"pending_count\":0,\"index\":{},\"latest_task\":null}");
                    } else if ("POST".equals(method) && path.endsWith("/rebuilds")) {
                        respond(exchange, 202, "{\"task_id\":\"kbt_test\",\"status\":\"pending\"}");
                    } else if ("POST".equals(method) && path.endsWith("/documents")) {
                        respond(exchange, 201, "{\"doc_id\":\"kb-test\",\"pending\":true}");
                    } else if ("GET".equals(method) && path.endsWith("/documents/kb-test")) {
                        respond(exchange, 200, "{\"doc_id\":\"kb-test\",\"content\":\"---\\n---\"}");
                    } else if ("GET".equals(method) && path.endsWith("/rebuilds/kbt_test")) {
                        respond(exchange, 200, "{\"task_id\":\"kbt_test\",\"status\":\"done\"}");
                    } else {
                        respond(exchange, 404, "{\"detail\":\"stub route missing\"}");
                    }
                } catch (Exception ignored) {
                    respond(exchange, 500, "{\"detail\":\"stub error\"}");
                }
            });
            server.start();
            return server;
        } catch (IOException exception) {
            throw new IllegalStateException(exception);
        }
    }

    private static void respond(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }

    @DynamicPropertySource
    static void upstreamProperties(DynamicPropertyRegistry registry) {
        registry.add("campus.knowledge.admin-base-url",
                () -> "http://127.0.0.1:" + UPSTREAM.getAddress().getPort());
        registry.add("campus.knowledge.internal-token", () -> INTERNAL_TOKEN);
    }

    @AfterEach
    void clearThreadLocalAndStub() {
        CurrentUserContext.clear();
        FORCED_STATUS.set(null);
        FORCED_BODY.set("{}");
        LAST_PATH.set(null);
        LAST_TOKEN.set(null);
        LAST_AUTHORIZATION.set(null);
    }

    @AfterAll
    static void stopStub() {
        UPSTREAM.stop(0);
    }

    @Test
    void anonymousAndRegularUsersCannotReachKnowledgeProxy() throws Exception {
        mockMvc.perform(get("/api/admin/knowledge/documents"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        assertNull(LAST_PATH.get());

        Session user = registerAndLogin("t15u_");
        mockMvc.perform(get("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40302))
                .andExpect(jsonPath("$.message").value("需要管理员权限"));
        assertNull(LAST_PATH.get());
    }

    @Test
    void adminProxySendsInternalServiceCredentialButNeverBrowserJwt() throws Exception {
        Session admin = registerAndLogin("t15a_");
        updateRole(admin.id(), "ADMIN");

        MvcResult result = mockMvc.perform(get("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.doc_count").value(12))
                .andReturn();

        assertEquals(INTERNAL_TOKEN, LAST_TOKEN.get());
        assertNull(LAST_AUTHORIZATION.get());
        assertEquals("/internal/admin/knowledge/documents", LAST_PATH.get());
        String raw = result.getResponse().getContentAsString(StandardCharsets.UTF_8);
        assertFalse(raw.contains(INTERNAL_TOKEN));
        assertFalse(raw.toLowerCase().contains("authorization"));

        mockMvc.perform(post("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "filename", "15-adapter-test.md", "content", "---\ndemo_only: true\n---\n## x\ny"))))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.data.pending").value(true));

        mockMvc.perform(post("/api/admin/knowledge/rebuilds")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token()))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.data.status").value("pending"));
        mockMvc.perform(get("/api/admin/knowledge/rebuilds/kbt_test")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("done"));
    }

    @Test
    void roleChangeIsCheckedInDatabaseAndUpstreamErrorsKeepMeaningfulStatus() throws Exception {
        Session user = registerAndLogin("t15r_");
        updateRole(user.id(), "ADMIN");
        mockMvc.perform(get("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isOk());
        updateRole(user.id(), "USER");
        mockMvc.perform(get("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isForbidden());

        updateRole(user.id(), "ADMIN");
        FORCED_STATUS.set(422);
        FORCED_BODY.set("{\"detail\":\"doc_id 缺失\"}");
        mockMvc.perform(post("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("filename", "15-bad.md", "content", "x"))))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.code").value(42202))
                .andExpect(jsonPath("$.message").value("doc_id 缺失"));

        FORCED_STATUS.set(409);
        FORCED_BODY.set("{\"detail\":\"已有知识库重建任务正在进行\"}");
        mockMvc.perform(post("/api/admin/knowledge/rebuilds")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));

        FORCED_STATUS.set(500);
        FORCED_BODY.set("{\"detail\":\"internal secret stacktrace\"}");
        MvcResult unavailable = mockMvc.perform(get("/api/admin/knowledge/documents")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.code").value(50301))
                .andReturn();
        assertFalse(unavailable.getResponse().getContentAsString(StandardCharsets.UTF_8).contains("stacktrace"));
    }

    private Session registerAndLogin(String prefix) throws Exception {
        String username = prefix + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", "知识库管理员测试"));
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerJson))
                .andExpect(status().isCreated());
        String loginJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
        MvcResult login = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode body = objectMapper.readTree(login.getResponse().getContentAsByteArray());
        String token = body.at("/data/token").asText();
        User saved = userMapper.selectOne(new LambdaQueryWrapper<User>().eq(User::getUsername, username));
        assertNotNull(saved);
        return new Session(token, saved.getId(), username);
    }

    private void updateRole(long userId, String role) {
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, userId)
                .set(User::getRole, role));
    }

    private record Session(String token, long id, String username) {
    }
}

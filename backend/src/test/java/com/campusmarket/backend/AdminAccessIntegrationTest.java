package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.UserMapper;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.service.JwtService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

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
class AdminAccessIntegrationTest {

    private static final String PASSWORD = "Day7Test#2026";
    private static final String NICKNAME = "管理员测试用户";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private UserMapper userMapper;

    @Autowired
    private JwtService jwtService;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void anonymousAndRegularUserAreRejected() throws Exception {
        MvcResult anonymous = mockMvc.perform(get("/api/admin/users"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100))
                .andExpect(jsonPath("$.data").isEmpty())
                .andReturn();
        assertEquals(ErrorCode.UNAUTHORIZED.getMessage(), readJson(anonymous).path("message").asText());
        assertNull(CurrentUserContext.get());

        Session user = registerAndLogin("t7u_");
        assertEquals("USER", jwtService.parseToken(user.token()).getRole());

        MvcResult forbidden = mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40302))
                .andExpect(jsonPath("$.message").value("需要管理员权限"))
                .andExpect(jsonPath("$.data").isEmpty())
                .andReturn();

        // 普通用户响应不能夹带任何用户列表或敏感字段。
        assertTrue(readJson(forbidden).path("data").isNull());
        assertFalse(forbidden.getResponse().getContentAsString(StandardCharsets.UTF_8).contains("password"));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void roleIsCheckedAgainstDatabaseOnEveryRequest() throws Exception {
        Session user = registerAndLogin("t7r_");
        String oldUserToken = user.token();
        assertEquals("USER", jwtService.parseToken(oldUserToken).getRole());

        // 提升角色但不重新登录：旧 token 仍写 USER，数据库已是 ADMIN，应允许访问。
        updateRole(user.id(), "ADMIN");
        mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + oldUserToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0));
        assertNull(CurrentUserContext.get());

        // 再登录取得携带 ADMIN 的 token，然后撤销数据库角色：旧 token 不能继续管理。
        String adminToken = login(user.username());
        assertEquals("ADMIN", jwtService.parseToken(adminToken).getRole());
        updateRole(user.id(), "USER");
        mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + adminToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40302));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void disabledOrMissingAccountIsTreatedAsUnauthenticated() throws Exception {
        Session user = registerAndLogin("t7d_");
        updateRole(user.id(), "ADMIN");
        disable(user.id());

        mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100))
                .andExpect(jsonPath("$.data").isEmpty());
        assertNull(CurrentUserContext.get());

        User ghost = new User();
        ghost.setId(Long.MAX_VALUE);
        ghost.setUsername("t7_ghost_admin");
        ghost.setRole("ADMIN");
        String ghostToken = jwtService.generateToken(ghost);
        mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + ghostToken))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void adminReceivesOnlyAllowlistedUserFields() throws Exception {
        Session admin = registerAndLogin("t7a_");
        Session listed = registerAndLogin("t7l_");
        updateRole(admin.id(), "ADMIN");
        String adminToken = login(admin.username());

        MvcResult result = mockMvc.perform(get("/api/admin/users")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + adminToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();

        JsonNode data = readJson(result).path("data");
        assertTrue(data.isArray());
        int expectedCount = userMapper.selectCount(new LambdaQueryWrapper<User>()).intValue();
        assertEquals(expectedCount, data.size());

        Set<String> allowedFields = Set.of("id", "username", "nickname", "role", "status", "createdAt");
        JsonNode listedRow = null;
        for (JsonNode row : data) {
            Set<String> actualFields = new HashSet<>();
            row.fieldNames().forEachRemaining(actualFields::add);
            assertEquals(allowedFields, actualFields);
            if (listed.username().equals(row.path("username").asText())) {
                listedRow = row;
            }
        }

        assertNotNull(listedRow);
        assertEquals(listed.id(), listedRow.path("id").asLong());
        assertEquals(NICKNAME, listedRow.path("nickname").asText());
        assertEquals("USER", listedRow.path("role").asText());
        assertEquals(1, listedRow.path("status").asInt());
        assertFalse(listedRow.path("createdAt").isMissingNode());
        assertFalse(listedRow.path("createdAt").isNull());

        String raw = result.getResponse().getContentAsString(StandardCharsets.UTF_8);
        assertFalse(raw.toLowerCase().contains("password"));
        assertFalse(raw.toLowerCase().contains("phone"));
        assertFalse(raw.toLowerCase().contains("updatedat"));
        assertNull(CurrentUserContext.get());
    }

    private Session registerAndLogin(String prefix) throws Exception {
        String username = prefix + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", NICKNAME));
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerJson))
                .andExpect(status().isCreated());

        String token = login(username);
        User saved = userMapper.selectOne(new LambdaQueryWrapper<User>().eq(User::getUsername, username));
        assertNotNull(saved);
        return new Session(token, saved.getId(), username);
    }

    private String login(String username) throws Exception {
        String loginJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
        MvcResult login = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson))
                .andExpect(status().isOk())
                .andReturn();
        return readJson(login).at("/data/token").asText();
    }

    private void updateRole(long userId, String role) {
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, userId)
                .set(User::getRole, role));
    }

    private void disable(long userId) {
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, userId)
                .set(User::getStatus, 0));
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private record Session(String token, long id, String username) {
    }
}

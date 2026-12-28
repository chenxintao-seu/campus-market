package com.campusmarket.backend;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.security.CurrentUserContext;
import com.campusmarket.backend.service.JwtService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class AuthFlowIntegrationTest {

    private static final String PASSWORD = "Day4Test#2026";
    private static final String NICKNAME = "Day4 Tester";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private JwtService jwtService;

    @Value("${campus.jwt.secret}")
    private String base64Secret;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void validTokenReadsMeAndThreadLocalIsClearedAfterRequest() throws Exception {
        String username = newUsername();
        JsonNode registered = register(username);
        long userId = registered.at("/data/id").asLong();
        assertTrue(userId > 0);

        JsonNode login = readJson(mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson(username, PASSWORD)))
                .andExpect(status().isOk())
                .andReturn());
        assertEquals(0, login.path("code").asInt());
        String token = login.at("/data/token").asText();
        assertFalse(token.isBlank());

        JsonNode me = readJson(mockMvc.perform(get("/api/user/me")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                .andExpect(status().isOk())
                .andReturn());
        assertEquals(0, me.path("code").asInt());
        JsonNode data = me.path("data");
        assertEquals(userId, data.path("id").asLong());
        assertEquals(username, data.path("username").asText());
        assertEquals(NICKNAME, data.path("nickname").asText());
        assertEquals("USER", data.path("role").asText());
        assertTrue(data.path("passwordHash").isMissingNode());
        assertTrue(data.path("password_hash").isMissingNode());

        // /me 成功说明 ThreadLocal 在请求中被设置过；请求返回后应已被 afterCompletion 清理。
        assertNull(CurrentUserContext.get());
    }

    @Test
    void wrongPasswordAndUnknownUsernameReturnTheSameError() throws Exception {
        String username = newUsername();
        register(username);

        JsonNode wrongPassword = readJson(mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson(username, "WrongPass#2026")))
                .andExpect(status().isUnauthorized())
                .andReturn());

        JsonNode unknownUser = readJson(mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson(newUsername(), "WrongPass#2026")))
                .andExpect(status().isUnauthorized())
                .andReturn());

        assertEquals(wrongPassword, unknownUser);
        assertEquals(40101, wrongPassword.path("code").asInt());
        assertEquals(ErrorCode.INVALID_CREDENTIALS.getMessage(), wrongPassword.path("message").asText());
        assertTrue(wrongPassword.path("data").isNull());
    }

    @Test
    void invalidBearerTokensReturnUnified401AndLeaveNoThreadLocal() throws Exception {
        User tokenUser = tokenUser(7L, "token_test");
        String valid = jwtService.generateToken(tokenUser);

        String[] headers = {
                null,
                "Token " + valid,
                "Bearer not-a-jwt",
                "Bearer " + valid + "x",
                "Bearer "
        };

        for (String header : headers) {
            var request = get("/api/user/me");
            if (header != null) {
                request.header(HttpHeaders.AUTHORIZATION, header);
            }

            MvcResult result = mockMvc.perform(request)
                    .andExpect(status().isUnauthorized())
                    .andReturn();

            assertUnauthorizedEnvelope(readJson(result));
            assertNull(CurrentUserContext.get());
        }
    }

    @Test
    void expiredTokenReturns401AndThreadLocalIsClearedAfterControllerException() throws Exception {
        User expiredUser = tokenUser(7L, "expired_test");
        String expiredToken = new JwtService(base64Secret, -60).generateToken(expiredUser);

        MvcResult expired = mockMvc.perform(get("/api/user/me")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + expiredToken))
                .andExpect(status().isUnauthorized())
                .andReturn();
        assertUnauthorizedEnvelope(readJson(expired));
        assertNull(CurrentUserContext.get());

        // 签名有效但数据库无此人：拦截器会先 set，随后 controller 抛 40100。
        // 即使业务处理抛异常，afterCompletion 也必须把 ThreadLocal 清掉。
        User ghost = tokenUser(Long.MAX_VALUE, "ghost_user");
        String ghostToken = jwtService.generateToken(ghost);

        MvcResult ghostResult = mockMvc.perform(get("/api/user/me")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + ghostToken))
                .andExpect(status().isUnauthorized())
                .andReturn();
        assertUnauthorizedEnvelope(readJson(ghostResult));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void publicPathsStillWorkWithoutToken() throws Exception {
        mockMvc.perform(get("/api/hello")).andExpect(status().isOk());
        mockMvc.perform(get("/api/items")).andExpect(status().isOk());
    }

    private String newUsername() {
        return "t4_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }

    private JsonNode register(String username) throws Exception {
        String body = objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", PASSWORD,
                "nickname", NICKNAME
        ));
        MvcResult result = mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated())
                .andReturn();
        JsonNode json = readJson(result);
        assertEquals(0, json.path("code").asInt());
        return json;
    }

    private String loginJson(String username, String password) throws Exception {
        return objectMapper.writeValueAsString(Map.of(
                "username", username,
                "password", password
        ));
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private User tokenUser(long id, String username) {
        User user = new User();
        user.setId(id);
        user.setUsername(username);
        user.setRole("USER");
        return user;
    }

    private void assertUnauthorizedEnvelope(JsonNode body) {
        assertEquals(40100, body.path("code").asInt());
        assertEquals(ErrorCode.UNAUTHORIZED.getMessage(), body.path("message").asText());
        assertTrue(body.path("data").isNull());
    }
}

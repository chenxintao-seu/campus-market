package com.campusmarket.backend.service;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.security.LoginUser;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Map;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

class JwtServiceTest {

    // 仅此单元测试使用的固定密钥，与本地真实配置无关。
    private static final String TEST_SECRET = Base64.getEncoder()
            .encodeToString("day4-test-only-jwt-secret-material-do-not-use".getBytes(StandardCharsets.UTF_8));

    private final JwtService jwtService = new JwtService(TEST_SECRET, 3600);

    @Test
    void generateThenParseKeepsIdentityAndContainsOnlyNeededClaims() throws Exception {
        String token = jwtService.generateToken(sampleUser());
        assertNotNull(token);

        LoginUser loginUser = jwtService.parseToken(token);
        assertEquals(42L, loginUser.getId().longValue());
        assertEquals("jwt_test", loginUser.getUsername());
        assertEquals("USER", loginUser.getRole());

        String[] parts = token.split("[.]");
        assertEquals(3, parts.length);

        byte[] payloadBytes = Base64.getUrlDecoder().decode(parts[1]);
        Map<String, Object> payload = new ObjectMapper()
                .readValue(payloadBytes, new TypeReference<Map<String, Object>>() { });
        assertEquals(Set.of("sub", "username", "role", "iat", "exp"), payload.keySet());
        assertFalse(payload.containsKey("passwordHash"));
        assertEquals("42", payload.get("sub"));
    }

    @Test
    void expiredTokenIsRejectedAsUnauthorized() {
        String expired = new JwtService(TEST_SECRET, -60).generateToken(sampleUser());

        BusinessException ex = assertThrows(BusinessException.class,
                () -> jwtService.parseToken(expired));

        assertEquals(ErrorCode.UNAUTHORIZED, ex.getErrorCode());
    }

    @Test
    void tamperedAndMalformedTokensAreRejectedAsUnauthorized() {
        String valid = jwtService.generateToken(sampleUser());

        BusinessException tampered = assertThrows(BusinessException.class,
                () -> jwtService.parseToken(valid + "x"));
        assertEquals(ErrorCode.UNAUTHORIZED, tampered.getErrorCode());

        BusinessException malformed = assertThrows(BusinessException.class,
                () -> jwtService.parseToken("not-a-jwt"));
        assertEquals(ErrorCode.UNAUTHORIZED, malformed.getErrorCode());
    }

    private User sampleUser() {
        User user = new User();
        user.setId(42L);
        user.setUsername("jwt_test");
        user.setRole("USER");
        return user;
    }
}

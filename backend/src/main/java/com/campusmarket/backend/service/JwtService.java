package com.campusmarket.backend.service;

import com.campusmarket.backend.entity.User;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.io.Decoders;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.security.LoginUser;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;


import javax.crypto.SecretKey;
import java.time.Instant;
import java.util.Date;

@Service
public class JwtService {

    private final SecretKey signingKey;
    private final long expirationSeconds;

    public JwtService(
            @Value("${campus.jwt.secret}") String base64Secret,
            @Value("${campus.jwt.expiration-seconds}") long expirationSeconds) {
        this.signingKey = Keys.hmacShaKeyFor(Decoders.BASE64.decode(base64Secret));
        this.expirationSeconds = expirationSeconds;
    }


    public String generateToken(User user) {
        Instant now = Instant.now();

        return Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("username", user.getUsername())
                .claim("role", user.getRole())
                .issuedAt(Date.from(now))
                .expiration(Date.from(now.plusSeconds(expirationSeconds)))
                .signWith(signingKey)
                .compact();
    }
    public LoginUser parseToken(String token) {
        try {//verifyWith(signingKey) 使用同一把本地密钥验证签名，
            // 同时自动检查 exp；篡改、乱码、过期、缺字段都会统一变成 UNAUTHORIZED
            Claims claims = Jwts.parser()
                    .verifyWith(signingKey)
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();

            String subject = claims.getSubject();
            String username = claims.get("username", String.class);
            String role = claims.get("role", String.class);

            if (subject == null || subject.isBlank()
                    || username == null || username.isBlank()
                    || role == null || role.isBlank()) {
                throw new IllegalArgumentException("JWT missing required claims");
            }

            Long userId = Long.valueOf(subject);
            return new LoginUser(userId, username, role);
        } catch (JwtException | IllegalArgumentException ex) {
            // 不记录完整 token；对客户端统一返回 40100
            throw new BusinessException(ErrorCode.UNAUTHORIZED);
        }
    }
}
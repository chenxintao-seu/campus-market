package com.campusmarket.backend.config;

import org.junit.jupiter.api.Test;
import org.springframework.security.crypto.password.PasswordEncoder;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PasswordEncoderConfigTest {

    @Test
    void bcryptHashIsSaltedAndMatches() {
        PasswordEncoder encoder = new PasswordEncoderConfig().passwordEncoder();
        String raw = "Day3Demo#2026";

        String hash1 = encoder.encode(raw);
        String hash2 = encoder.encode(raw);

        assertNotEquals(raw, hash1);
        assertEquals(60, hash1.length());
        assertTrue(hash1.startsWith("$2a$"));
        assertNotEquals(hash1, hash2);
        assertTrue(encoder.matches(raw, hash1));
        assertFalse(encoder.matches("WrongPass#2026", hash1));
    }
}
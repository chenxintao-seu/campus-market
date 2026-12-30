package com.campusmarket.backend;

import com.campusmarket.backend.service.AgentConversationOwnershipService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 不加 @Transactional：两个线程必须各自提交，才能验证 SELECT FOR UPDATE 与唯一幂等键。 */
@SpringBootTest
@AutoConfigureMockMvc
class ReservationProposalConcurrencyIntegrationTest {

    private static final String PASSWORD = "Day16Concurrent#2026";

    @Autowired private MockMvc mockMvc;
    @Autowired private ObjectMapper objectMapper;
    @Autowired private JdbcTemplate jdbcTemplate;

    @MockitoBean
    private AgentConversationOwnershipService ownershipService;

    @BeforeEach
    void stubOwnership() {
        when(ownershipService.isOwnedBy(anyLong(), anyString())).thenReturn(true);
    }

    @Test
    @Timeout(30)
    void concurrentConfirmWithTwoRequestIdsCreatesExactlyOneOrder() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        List<Long> userIds = new ArrayList<>();
        Long itemId = null;
        String actionId = null;
        try {
            Actor seller = registerAndLogin("d16ps_", "并发提案卖家");
            Actor buyer = registerAndLogin("d16pb_", "并发提案买家");
            userIds.add(seller.id); userIds.add(buyer.id);
            itemId = createItem(seller.token, "并发确认 " + shortId(), new BigDecimal("63.00"));
            actionId = createProposal(buyer.token, "concurrent-" + shortId(), itemId);

            CountDownLatch ready = new CountDownLatch(2);
            CountDownLatch start = new CountDownLatch(1);
            final String action = actionId;
            Future<MvcResult> first = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return confirm(action, "concurrent-confirm-a-" + shortId(), buyer.token);
            });
            Future<MvcResult> second = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return confirm(action, "concurrent-confirm-b-" + shortId(), buyer.token);
            });
            assertTrue(ready.await(10, TimeUnit.SECONDS));
            start.countDown();
            MvcResult resultA = first.get(20, TimeUnit.SECONDS);
            MvcResult resultB = second.get(20, TimeUnit.SECONDS);
            int statusA = resultA.getResponse().getStatus();
            int statusB = resultB.getResponse().getStatus();
            assertEquals(1, (statusA == 200 ? 1 : 0) + (statusB == 200 ? 1 : 0));
            assertEquals(1, (statusA == 409 ? 1 : 0) + (statusB == 409 ? 1 : 0));
            assertEquals(40912, readJson(statusA == 409 ? resultA : resultB).path("code").asInt());
            assertEquals(1L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
            assertEquals(4, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
            assertEquals("CONFIRMED", jdbcTemplate.queryForObject(
                    "SELECT status FROM reservation_proposal WHERE action_id = ?", String.class, actionId));
            assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirmed'", actionId));
        } finally {
            pool.shutdownNow();
            try { pool.awaitTermination(10, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            cleanup(actionId, itemId, userIds);
        }
    }

    @Test
    @Timeout(30)
    void concurrentConfirmWithSameRequestIdBothGetTheSameOrder() throws Exception {
        ExecutorService pool = Executors.newFixedThreadPool(2);
        List<Long> userIds = new ArrayList<>();
        Long itemId = null;
        String actionId = null;
        try {
            Actor seller = registerAndLogin("d16qs_", "同键并发卖家");
            Actor buyer = registerAndLogin("d16qb_", "同键并发买家");
            userIds.add(seller.id); userIds.add(buyer.id);
            itemId = createItem(seller.token, "同键并发 " + shortId(), new BigDecimal("73.00"));
            actionId = createProposal(buyer.token, "samekey-" + shortId(), itemId);
            final String action = actionId;
            final String requestId = "same-confirm-" + shortId();
            CountDownLatch ready = new CountDownLatch(2);
            CountDownLatch start = new CountDownLatch(1);
            Future<MvcResult> first = pool.submit(() -> {
                ready.countDown(); assertTrue(start.await(10, TimeUnit.SECONDS));
                return confirm(action, requestId, buyer.token);
            });
            Future<MvcResult> second = pool.submit(() -> {
                ready.countDown(); assertTrue(start.await(10, TimeUnit.SECONDS));
                return confirm(action, requestId, buyer.token);
            });
            assertTrue(ready.await(10, TimeUnit.SECONDS));
            start.countDown();
            MvcResult resultA = first.get(20, TimeUnit.SECONDS);
            MvcResult resultB = second.get(20, TimeUnit.SECONDS);
            assertEquals(200, resultA.getResponse().getStatus());
            assertEquals(200, resultB.getResponse().getStatus());
            JsonNode dataA = readJson(resultA).path("data");
            JsonNode dataB = readJson(resultB).path("data");
            assertEquals("confirmed", dataA.path("status").asText());
            assertEquals(dataA.path("orderId").asLong(), dataB.path("orderId").asLong());
            assertEquals(1L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
            assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirmed'", actionId));
        } finally {
            pool.shutdownNow();
            try { pool.awaitTermination(10, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            cleanup(actionId, itemId, userIds);
        }
    }

    private void cleanup(String actionId, Long itemId, List<Long> userIds) {
        if (actionId != null) {
            jdbcTemplate.update("DELETE FROM reservation_action_audit WHERE action_id = ?", actionId);
            jdbcTemplate.update("DELETE FROM reservation_proposal WHERE action_id = ?", actionId);
        }
        for (Long userId : userIds) {
            jdbcTemplate.update("DELETE FROM reservation_action_audit WHERE actor_user_id = ?", userId);
            jdbcTemplate.update("DELETE FROM reservation_proposal WHERE user_id = ?", userId);
        }
        if (itemId != null) {
            jdbcTemplate.update("DELETE FROM trade_order WHERE item_id = ?", itemId);
            jdbcTemplate.update("DELETE FROM item WHERE id = ?", itemId);
        }
        for (Long userId : userIds) jdbcTemplate.update("DELETE FROM user WHERE id = ?", userId);
    }

    private MvcResult confirm(String actionId, String requestId, String token) throws Exception {
        return mockMvc.perform(post("/api/reservation-proposals/{id}/confirm", actionId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("requestId", requestId))))
                .andReturn();
    }

    private String createProposal(String token, String conversationId, long itemId) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("conversationId", conversationId); body.put("itemId", itemId);
        body.put("requestId", "concurrent-create-" + shortId());
        MvcResult result = mockMvc.perform(post("/api/reservation-proposals")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated()).andReturn();
        return readJson(result).path("data").path("actionId").asText();
    }

    private Actor registerAndLogin(String prefix, String nickname) throws Exception {
        String username = prefix + shortId();
        mockMvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "username", username, "password", PASSWORD, "nickname", nickname))))
                .andExpect(status().isCreated());
        MvcResult login = mockMvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("username", username, "password", PASSWORD))))
                .andExpect(status().isOk()).andReturn();
        JsonNode data = readJson(login).path("data");
        return new Actor(data.path("user").path("id").asLong(), data.path("token").asText());
    }

    private long createItem(String token, String title, BigDecimal price) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1); body.put("title", title); body.put("description", "Day 16 并发提案测试");
        body.put("price", price);
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated()).andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private long count(String sql, Object... args) {
        Number value = jdbcTemplate.queryForObject(sql, Number.class, args);
        return value == null ? 0L : value.longValue();
    }

    private String shortId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }

    private record Actor(long id, String token) {
    }
}

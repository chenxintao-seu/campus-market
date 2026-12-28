package com.campusmarket.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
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
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// 注意：这个类故意不加 @Transactional。两个线程里的请求会各自提交事务，
// 测试结束后再用 JdbcTemplate 精确删除本次创建的用户、商品和订单。
@SpringBootTest
@AutoConfigureMockMvc
class ReservationConcurrencyIntegrationTest {

    private static final String PASSWORD = "Day6Test#2026";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Test
    @Timeout(30)
    void twoBuyersConcurrentlyReserveOnlyOneWins() throws Exception {
        List<Long> userIds = new ArrayList<>();
        Long itemId = null;
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            JsonNode seller = registerAndLogin("t6cs_", "并发预约卖家");
            userIds.add(seller.path("user").path("id").asLong());
            JsonNode buyerA = registerAndLogin("t6c1_", "并发买家甲");
            userIds.add(buyerA.path("user").path("id").asLong());
            JsonNode buyerB = registerAndLogin("t6c2_", "并发买家乙");
            userIds.add(buyerB.path("user").path("id").asLong());
            String sellerToken = seller.path("token").asText();
            String tokenA = buyerA.path("token").asText();
            String tokenB = buyerB.path("token").asText();
            itemId = createItem(sellerToken, "真实并发预约 " + shortId(), new BigDecimal("66.60"));
            String requestBody = objectMapper.writeValueAsString(Map.of("itemId", itemId));

            CountDownLatch ready = new CountDownLatch(2);
            CountDownLatch start = new CountDownLatch(1);
            Future<MvcResult> first = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(post("/api/orders")
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(requestBody))
                        .andReturn();
            });
            Future<MvcResult> second = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(post("/api/orders")
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(requestBody))
                        .andReturn();
            });

            assertTrue(ready.await(10, TimeUnit.SECONDS));
            start.countDown();
            MvcResult resultA = first.get(20, TimeUnit.SECONDS);
            MvcResult resultB = second.get(20, TimeUnit.SECONDS);
            int statusA = resultA.getResponse().getStatus();
            int statusB = resultB.getResponse().getStatus();
            assertEquals(1, (statusA == 201 ? 1 : 0) + (statusB == 201 ? 1 : 0));
            assertEquals(1, (statusA == 409 ? 1 : 0) + (statusB == 409 ? 1 : 0));

            JsonNode failed = readJson(statusA == 409 ? resultA : resultB);
            assertEquals(40902, failed.path("code").asInt());
            assertTrue(failed.path("message").asText().contains("预约"));

            Long pendingCount = jdbcTemplate.queryForObject(
                    "SELECT COUNT(*) FROM trade_order WHERE item_id = ? AND status = 0",
                    Long.class, itemId);
            assertEquals(1L, pendingCount.longValue());
            Integer storedItemStatus = jdbcTemplate.queryForObject(
                    "SELECT status FROM item WHERE id = ?", Integer.class, itemId);
            assertEquals(4, storedItemStatus.intValue());
            BigDecimal priceSnapshot = jdbcTemplate.queryForObject(
                    "SELECT price FROM trade_order WHERE item_id = ? AND status = 0",
                    BigDecimal.class, itemId);
            assertEquals(0, new BigDecimal("66.60").compareTo(priceSnapshot));
        } finally {
            pool.shutdownNow();
            try {
                pool.awaitTermination(10, TimeUnit.SECONDS);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            }
            if (itemId != null) {
                jdbcTemplate.update("DELETE FROM trade_order WHERE item_id = ?", itemId);
                jdbcTemplate.update("DELETE FROM item WHERE id = ?", itemId);
            }
            for (Long userId : userIds) {
                jdbcTemplate.update("DELETE FROM user WHERE id = ?", userId);
            }
        }

        assertNotNull(itemId);
        Long ordersLeft = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM trade_order WHERE item_id = ?", Long.class, itemId);
        assertEquals(0L, ordersLeft.longValue());
    }

    @Test
    @Timeout(30)
    void concurrentCancelAndConfirmOnlyOneWinsAndLeavesMatchedStates() throws Exception {
        List<Long> userIds = new ArrayList<>();
        Long itemId = null;
        Long orderId = null;
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            JsonNode seller = registerAndLogin("t6ds_", "竞态确认卖家");
            userIds.add(seller.path("user").path("id").asLong());
            JsonNode buyer = registerAndLogin("t6db_", "竞态确认买家");
            userIds.add(buyer.path("user").path("id").asLong());
            String sellerToken = seller.path("token").asText();
            String buyerToken = buyer.path("token").asText();
            itemId = createItem(sellerToken, "取消与确认竞态 " + shortId(), new BigDecimal("71.20"));
            String body = objectMapper.writeValueAsString(Map.of("itemId", itemId));
            MvcResult reserved = mockMvc.perform(post("/api/orders")
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken)
                            .contentType(MediaType.APPLICATION_JSON).content(body))
                    .andExpect(status().isCreated()).andReturn();
            final long createdOrderId = readJson(reserved).at("/data/id").asLong();
            orderId = createdOrderId;

            CountDownLatch ready = new CountDownLatch(2);
            CountDownLatch start = new CountDownLatch(1);
            Future<MvcResult> cancelFuture = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(post("/api/orders/{id}/cancel", createdOrderId)
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                        .andReturn();
            });
            Future<MvcResult> confirmFuture = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(post("/api/orders/{id}/confirm", createdOrderId)
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                        .andReturn();
            });
            assertTrue(ready.await(10, TimeUnit.SECONDS));
            start.countDown();
            MvcResult cancelResult = cancelFuture.get(20, TimeUnit.SECONDS);
            MvcResult confirmResult = confirmFuture.get(20, TimeUnit.SECONDS);
            int cancelStatus = cancelResult.getResponse().getStatus();
            int confirmStatus = confirmResult.getResponse().getStatus();
            assertEquals(1, (cancelStatus == 200 ? 1 : 0) + (confirmStatus == 200 ? 1 : 0));
            assertEquals(1, (cancelStatus == 409 ? 1 : 0) + (confirmStatus == 409 ? 1 : 0));
            JsonNode conflict = readJson(cancelStatus == 409 ? cancelResult : confirmResult);
            assertEquals(40902, conflict.path("code").asInt());

            Map<String, Object> state = jdbcTemplate.queryForMap(
                    "SELECT t.status AS order_status, i.status AS item_status " +
                            "FROM trade_order t JOIN item i ON i.id = t.item_id WHERE t.id = ?",
                    createdOrderId);
            int storedOrderStatus = ((Number) state.get("order_status")).intValue();
            int storedItemStatus = ((Number) state.get("item_status")).intValue();
            assertTrue((storedOrderStatus == 2 && storedItemStatus == 2)
                    || (storedOrderStatus == 3 && storedItemStatus == 1));
        } finally {
            pool.shutdownNow();
            try {
                pool.awaitTermination(10, TimeUnit.SECONDS);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            }
            if (orderId != null) {
                jdbcTemplate.update("DELETE FROM trade_order WHERE id = ?", orderId);
            }
            if (itemId != null) {
                jdbcTemplate.update("DELETE FROM item WHERE id = ?", itemId);
            }
            for (Long userId : userIds) {
                jdbcTemplate.update("DELETE FROM user WHERE id = ?", userId);
            }
        }

        assertNotNull(orderId);
        Long ordersLeft = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM trade_order WHERE id = ?", Long.class, orderId);
        assertEquals(0L, ordersLeft.longValue());
    }

    private JsonNode registerAndLogin(String prefix, String nickname) throws Exception {
        String username = prefix + shortId();
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", nickname));
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON).content(registerJson))
                .andExpect(status().isCreated());

        String loginJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
        MvcResult login = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON).content(loginJson))
                .andExpect(status().isOk())
                .andReturn();
        return readJson(login).path("data");
    }

    private long createItem(String token, String title, BigDecimal price) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 6 真实多线程并发测试");
        body.put("price", price);
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private String shortId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }
}

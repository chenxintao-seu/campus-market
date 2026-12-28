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
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

// 故意不加 @Transactional：两个线程的请求必须各自提交，才能真实验证并发竞争。
// 只清理本测试创建并记录的 user、item、trade_order 主键，不触碰其他数据。
@SpringBootTest
@AutoConfigureMockMvc
class AdminOffShelfConcurrencyIntegrationTest {

    private static final String PASSWORD = "Day7RaceTest#2026";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Test
    @Timeout(30)
    void adminOffShelfAndBuyerReservationCannotBothWin() throws Exception {
        List<Long> userIds = new ArrayList<>();
        Long itemId = null;
        ExecutorService pool = Executors.newFixedThreadPool(2);
        try {
            JsonNode admin = registerAndLogin("t7ca_", "竞态下架管理员");
            userIds.add(admin.path("user").path("id").asLong());
            jdbcTemplate.update("UPDATE `user` SET role = 'ADMIN' WHERE id = ?",
                    admin.path("user").path("id").asLong());

            JsonNode seller = registerAndLogin("t7cs_", "竞态下架卖家");
            userIds.add(seller.path("user").path("id").asLong());
            JsonNode buyer = registerAndLogin("t7cb_", "竞态下架买家");
            userIds.add(buyer.path("user").path("id").asLong());

            String adminToken = login(admin.path("user").path("username").asText());
            String sellerToken = seller.path("token").asText();
            String buyerToken = buyer.path("token").asText();
            itemId = createItem(sellerToken, "管理员下架与预约竞态 " + shortId(), new BigDecimal("77.70"));

            final long racedItemId = itemId;
            String orderBody = objectMapper.writeValueAsString(Map.of("itemId", racedItemId));
            String statusBody = objectMapper.writeValueAsString(Map.of("status", 3));
            CountDownLatch ready = new CountDownLatch(2);
            CountDownLatch start = new CountDownLatch(1);

            Future<MvcResult> buyerFuture = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(post("/api/orders")
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(orderBody))
                        .andReturn();
            });
            Future<MvcResult> adminFuture = pool.submit(() -> {
                ready.countDown();
                assertTrue(start.await(10, TimeUnit.SECONDS));
                return mockMvc.perform(patch("/api/admin/items/{id}/status", racedItemId)
                                .header(HttpHeaders.AUTHORIZATION, "Bearer " + adminToken)
                                .contentType(MediaType.APPLICATION_JSON)
                                .content(statusBody))
                        .andReturn();
            });

            assertTrue(ready.await(10, TimeUnit.SECONDS));
            start.countDown();
            MvcResult buyerResult = buyerFuture.get(20, TimeUnit.SECONDS);
            MvcResult adminResult = adminFuture.get(20, TimeUnit.SECONDS);
            int buyerStatus = buyerResult.getResponse().getStatus();
            int adminStatus = adminResult.getResponse().getStatus();

            assertEquals(1, (buyerStatus == 201 ? 1 : 0) + (adminStatus == 200 ? 1 : 0));
            assertEquals(1, (buyerStatus == 409 ? 1 : 0) + (adminStatus == 409 ? 1 : 0));
            JsonNode failed = readJson(buyerStatus == 409 ? buyerResult : adminResult);
            assertEquals(40902, failed.path("code").asInt());

            Integer storedItemStatus = jdbcTemplate.queryForObject(
                    "SELECT status FROM item WHERE id = ?", Integer.class, racedItemId);
            Long orderCount = jdbcTemplate.queryForObject(
                    "SELECT COUNT(*) FROM trade_order WHERE item_id = ?", Long.class, racedItemId);
            Long pendingCount = jdbcTemplate.queryForObject(
                    "SELECT COUNT(*) FROM trade_order WHERE item_id = ? AND status = 0",
                    Long.class, racedItemId);

            if (adminStatus == 200) {
                assertEquals(3, storedItemStatus.intValue());
                assertEquals(0L, orderCount.longValue());
                assertEquals(0L, pendingCount.longValue());
            } else {
                assertEquals(4, storedItemStatus.intValue());
                assertEquals(1L, orderCount.longValue());
                assertEquals(1L, pendingCount.longValue());
                BigDecimal priceSnapshot = jdbcTemplate.queryForObject(
                        "SELECT price FROM trade_order WHERE item_id = ? AND status = 0",
                        BigDecimal.class, racedItemId);
                assertEquals(0, new BigDecimal("77.70").compareTo(priceSnapshot));
            }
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
        assertEquals(0L, jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM item WHERE id = ?", Long.class, itemId).longValue());
    }

    private JsonNode registerAndLogin(String prefix, String nickname) throws Exception {
        String username = prefix + shortId();
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", nickname));
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerJson))
                .andExpect(status().isCreated());
        return readJson(mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson(username)))
                .andExpect(status().isOk())
                .andReturn()).path("data");
    }

    private String login(String username) throws Exception {
        return readJson(mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson(username)))
                .andExpect(status().isOk())
                .andReturn()).at("/data/token").asText();
    }

    private String loginJson(String username) throws Exception {
        return objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
    }

    private long createItem(String token, String title, BigDecimal price) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 7 管理员下架与预约真实并发");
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

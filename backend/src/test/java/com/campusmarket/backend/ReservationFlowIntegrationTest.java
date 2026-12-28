package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.ItemStatus;
import com.campusmarket.backend.common.TradeOrderStatus;
import com.campusmarket.backend.entity.TradeOrder;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.TradeOrderMapper;
import com.campusmarket.backend.security.CurrentUserContext;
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
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ReservationFlowIntegrationTest {

    private static final String PASSWORD = "Day6Test#2026";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private ItemMapper itemMapper;

    @Autowired
    private TradeOrderMapper tradeOrderMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void reserveUsesDatabasePriceAndRejectsInvalidTargets() throws Exception {
        JsonNode seller = registerAndLogin("t6rs_", "预约卖家");
        JsonNode buyer = registerAndLogin("t6rb_", "预约买家");
        JsonNode other = registerAndLogin("t6ro_", "另一位买家");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();
        String otherToken = other.path("token").asText();
        long sellerId = seller.path("user").path("id").asLong();
        long buyerId = buyer.path("user").path("id").asLong();
        long otherId = other.path("user").path("id").asLong();
        long itemId = createItem(sellerToken, "预约价格快照 " + shortId(), new BigDecimal("76.50"));

        // 伪造 price、status、sellerId、buyerId，后端一个也不能信。
        Map<String, Object> forged = new LinkedHashMap<>();
        forged.put("itemId", itemId);
        forged.put("price", new BigDecimal("0.01"));
        forged.put("status", 2);
        forged.put("sellerId", otherId);
        forged.put("buyerId", otherId);
        MvcResult created = mockMvc.perform(post("/api/orders")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(forged)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();
        JsonNode createdData = readJson(created).path("data");
        long orderId = createdData.path("id").asLong();
        assertEquals(TradeOrderStatus.PENDING.getCode(), createdData.path("status").asInt());
        assertEquals(ItemStatus.RESERVED.getCode(), createdData.path("itemStatus").asInt());
        assertEquals(buyerId, createdData.path("buyerId").asLong());
        assertEquals(sellerId, createdData.path("sellerId").asLong());
        assertEquals(0, new BigDecimal("76.50").compareTo(createdData.path("price").decimalValue()));

        TradeOrder saved = tradeOrderMapper.selectById(orderId);
        assertNotNull(saved);
        assertEquals(buyerId, saved.getBuyerId().longValue());
        assertEquals(sellerId, saved.getSellerId().longValue());
        assertEquals(itemId, saved.getItemId().longValue());
        assertEquals(0, saved.getStatus().intValue());
        assertEquals(0, new BigDecimal("76.50").compareTo(saved.getPrice()));
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertPendingCount(itemId, 1);

        // 同一个人再次提交、另一个人再来，都只能得到冲突，不能新增 PENDING。
        mockMvc.perform(reserveRequest(buyerToken, itemId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(reserveRequest(otherToken, itemId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertPendingCount(itemId, 1);
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("itemId", itemId))))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        // 不能预约自己的商品。
        long ownItemId = createItem(sellerToken, "不能自约 " + shortId(), new BigDecimal("12.00"));
        mockMvc.perform(reserveRequest(sellerToken, ownItemId))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001))
                .andExpect(jsonPath("$.message").value("不能预约自己发布的商品"));
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(ownItemId).getStatus().intValue());

        // 不在售：先让卖家把它下架，预约返回 409/40902。
        mockMvc.perform(patch("/api/items/{id}/status", ownItemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isOk());
        mockMvc.perform(reserveRequest(buyerToken, ownItemId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertEquals(ItemStatus.OFF_SHELF.getCode(), itemMapper.selectById(ownItemId).getStatus().intValue());

        // 已逻辑删除的商品当作不存在。
        long deletedItemId = createItem(sellerToken, "预约已删除 " + shortId(), new BigDecimal("15.00"));
        mockMvc.perform(delete("/api/items/{id}", deletedItemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isOk());
        mockMvc.perform(reserveRequest(buyerToken, deletedItemId))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
    }

    @Test
    void buyerCanCancelOwnPendingAndTheItemCanBeReservedAgain() throws Exception {
        JsonNode seller = registerAndLogin("t6cs_", "取消卖家");
        JsonNode buyerA = registerAndLogin("t6ca_", "取消买家甲");
        JsonNode buyerB = registerAndLogin("t6cb_", "取消买家乙");
        String sellerToken = seller.path("token").asText();
        String tokenA = buyerA.path("token").asText();
        String tokenB = buyerB.path("token").asText();
        long itemId = createItem(sellerToken, "取消后重新预约 " + shortId(), new BigDecimal("43.20"));

        long orderA = reserveAndGetId(tokenA, itemId);
        assertNotNull(tradeOrderMapper.selectById(orderA));

        // 其他买家、卖家本人、未登录都不能取消这个买家的预约。
        mockMvc.perform(post("/api/orders/{id}/cancel", orderA)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));
        mockMvc.perform(post("/api/orders/{id}/cancel", orderA)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));
        mockMvc.perform(post("/api/orders/{id}/cancel", orderA))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        assertEquals(TradeOrderStatus.PENDING.getCode(),
                tradeOrderMapper.selectById(orderA).getStatus().intValue());
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        JsonNode cancelled = readJson(mockMvc.perform(post("/api/orders/{id}/cancel", orderA)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn()).path("data");
        assertEquals(TradeOrderStatus.CANCELLED.getCode(), cancelled.path("status").asInt());
        assertEquals(ItemStatus.ON_SALE.getCode(), cancelled.path("itemStatus").asInt());
        assertEquals(0, new BigDecimal("43.20").compareTo(cancelled.path("price").decimalValue()));
        assertEquals(TradeOrderStatus.CANCELLED.getCode(),
                tradeOrderMapper.selectById(orderA).getStatus().intValue());
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertPendingCount(itemId, 0);

        // 同一订单再次取消必须失败，不能把状态或其他人的新预约改掉。
        mockMvc.perform(post("/api/orders/{id}/cancel", orderA)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        // 换成另一个买家重新预约，应当得到一条全新的 PENDING 订单。
        long orderB = reserveAndGetId(tokenB, itemId);
        assertNotEquals(orderA, orderB);
        assertEquals(TradeOrderStatus.PENDING.getCode(),
                tradeOrderMapper.selectById(orderB).getStatus().intValue());
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertPendingCount(itemId, 1);

        // 旧的 CANCELLED 订单不能再次取消，也不能影响 B 现在占用的商品。
        mockMvc.perform(post("/api/orders/{id}/cancel", orderA)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertEquals(TradeOrderStatus.PENDING.getCode(),
                tradeOrderMapper.selectById(orderB).getStatus().intValue());

        // B 取消后，A 又能重新预约，说明取消后的商品确实恢复了在售。
        mockMvc.perform(post("/api/orders/{id}/cancel", orderB)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk());
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        long orderA2 = reserveAndGetId(tokenA, itemId);
        assertNotEquals(orderA, orderA2);
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertPendingCount(itemId, 1);
    }

    private MockHttpServletRequestBuilder reserveRequest(String token, long itemId) throws Exception {
        return post("/api/orders")
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("itemId", itemId)));
    }

    private long reserveAndGetId(String token, long itemId) throws Exception {
        MvcResult result = mockMvc.perform(reserveRequest(token, itemId))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private void assertPendingCount(long itemId, long expected) {
        Long count = tradeOrderMapper.selectCount(new LambdaQueryWrapper<TradeOrder>()
                .eq(TradeOrder::getItemId, itemId)
                .eq(TradeOrder::getStatus, TradeOrderStatus.PENDING.getCode()));
        assertEquals(expected, count.longValue());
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
        body.put("description", "Day 6 预约与取消事务测试");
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

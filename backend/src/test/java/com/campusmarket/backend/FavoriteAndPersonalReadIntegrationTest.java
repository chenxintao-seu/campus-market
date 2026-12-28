package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.campusmarket.backend.common.TradeOrderStatus;
import com.campusmarket.backend.entity.Favorite;
import com.campusmarket.backend.entity.TradeOrder;
import com.campusmarket.backend.mapper.FavoriteMapper;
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
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class FavoriteAndPersonalReadIntegrationTest {

    private static final String PASSWORD = "Day6Test#2026";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private FavoriteMapper favoriteMapper;

    @Autowired
    private TradeOrderMapper tradeOrderMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void favoriteIsIdempotentAndOnlyReadsOrChangesCurrentUser() throws Exception {
        JsonNode seller = registerAndLogin("t6fs_", "收藏卖家");
        JsonNode buyerA = registerAndLogin("t6fa_", "收藏买家甲");
        JsonNode buyerB = registerAndLogin("t6fb_", "收藏买家乙");
        String sellerToken = seller.path("token").asText();
        String tokenA = buyerA.path("token").asText();
        String tokenB = buyerB.path("token").asText();
        long buyerAId = buyerA.path("user").path("id").asLong();
        long buyerBId = buyerB.path("user").path("id").asLong();
        String title = "收藏测试 " + shortId();
        long itemId = createItem(sellerToken, title);

        mockMvc.perform(get("/api/favorites"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        mockMvc.perform(post("/api/favorites/{itemId}", itemId))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        mockMvc.perform(get("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(false));

        // 额外伪造 userId 参数也没用：Service 只使用 JWT 中的用户 id。
        String bearerA = "Bearer " + tokenA;
        for (int i = 0; i < 2; i++) {
            mockMvc.perform(post("/api/favorites/{itemId}", itemId)
                            .param("userId", String.valueOf(buyerBId))
                            .header(HttpHeaders.AUTHORIZATION, bearerA))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.favorited").value(true));
        }
        Long countA = favoriteMapper.selectCount(new LambdaQueryWrapper<Favorite>()
                .eq(Favorite::getUserId, buyerAId)
                .eq(Favorite::getItemId, itemId));
        assertEquals(1L, countA.longValue());

        JsonNode favoritesA = readJson(mockMvc.perform(get("/api/favorites")
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn()).path("data");
        assertEquals(1, favoritesA.size());
        assertEquals(itemId, favoritesA.get(0).path("itemId").asLong());
        assertEquals(title, favoritesA.get(0).path("title").asText());
        assertEquals("收藏卖家", favoritesA.get(0).path("sellerNickname").asText());
        assertEquals(0, new BigDecimal("76.50").compareTo(
                favoritesA.get(0).path("price").decimalValue()));
        assertFalse(favoritesA.get(0).path("favoritedAt").isNull());

        JsonNode favoritesB = readJson(mockMvc.perform(get("/api/favorites")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(0, favoritesB.size());

        // B 调同一个删除路径，只可能删 B 自己的收藏，不能删掉 A 的。
        mockMvc.perform(delete("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(false));
        mockMvc.perform(get("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(true));
        assertEquals(1L, favoriteMapper.selectCount(new LambdaQueryWrapper<Favorite>()
                .eq(Favorite::getUserId, buyerAId)
                .eq(Favorite::getItemId, itemId)).longValue());

        mockMvc.perform(delete("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(false));
        mockMvc.perform(delete("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(false));
        mockMvc.perform(get("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(false));

        mockMvc.perform(post("/api/favorites/{itemId}", 999999999999L)
                        .header(HttpHeaders.AUTHORIZATION, bearerA))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
    }

    @Test
    void myItemsComeFromJwtAndHideLogicallyDeletedItems() throws Exception {
        JsonNode sellerA = registerAndLogin("t6ia_", "发布卖家甲");
        JsonNode sellerB = registerAndLogin("t6ib_", "发布卖家乙");
        String tokenA = sellerA.path("token").asText();
        String tokenB = sellerB.path("token").asText();
        long sellerBId = sellerB.path("user").path("id").asLong();
        String keptTitle = "我的发布保留 " + shortId();
        long keptItemId = createItem(tokenA, keptTitle);
        long deletedItemId = createItem(tokenA, "我的发布删除 " + shortId());
        long otherItemId = createItem(tokenB, "别人的发布 " + shortId());

        mockMvc.perform(delete("/api/items/{id}", deletedItemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isOk());

        JsonNode dataA = readJson(mockMvc.perform(get("/api/items/mine")
                        .param("sellerId", String.valueOf(sellerBId))
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenA))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(1, dataA.size());
        assertEquals(keptItemId, dataA.get(0).path("id").asLong());
        assertEquals(keptTitle, dataA.get(0).path("title").asText());
        for (JsonNode record : dataA) {
            assertTrue(record.path("id").asLong() != deletedItemId);
            assertTrue(record.path("id").asLong() != otherItemId);
        }

        JsonNode dataB = readJson(mockMvc.perform(get("/api/items/mine")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + tokenB))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(1, dataB.size());
        assertEquals(otherItemId, dataB.get(0).path("id").asLong());

        mockMvc.perform(get("/api/items/mine"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
    }

    @Test
    void myOrdersSeparateBuyerAndSellerViewsWithoutAcceptingUserIdParams() throws Exception {
        JsonNode seller = registerAndLogin("t6os_", "订单卖家");
        JsonNode buyer = registerAndLogin("t6ob_", "订单买家");
        JsonNode stranger = registerAndLogin("t6ox_", "订单路人");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();
        String strangerToken = stranger.path("token").asText();
        long sellerId = seller.path("user").path("id").asLong();
        long buyerId = buyer.path("user").path("id").asLong();
        long strangerId = stranger.path("user").path("id").asLong();
        String title = "订单读取测试 " + shortId();
        long itemId = createItem(sellerToken, title);

        TradeOrder order = new TradeOrder();
        order.setBuyerId(buyerId);
        order.setSellerId(sellerId);
        order.setItemId(itemId);
        order.setPrice(new BigDecimal("76.50"));
        order.setStatus(TradeOrderStatus.PENDING.getCode());
        tradeOrderMapper.insert(order);
        assertNotNull(order.getId());

        JsonNode buyerData = readJson(mockMvc.perform(get("/api/orders/mine")
                        .param("buyerId", String.valueOf(strangerId))
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(1, buyerData.path("buyerOrders").size());
        assertEquals(0, buyerData.path("sellerOrders").size());
        JsonNode buyerView = buyerData.path("buyerOrders").get(0);
        assertEquals(order.getId().longValue(), buyerView.path("id").asLong());
        assertEquals(itemId, buyerView.path("itemId").asLong());
        assertEquals(title, buyerView.path("itemTitle").asText());
        assertEquals(1, buyerView.path("itemStatus").asInt());
        assertEquals(buyerId, buyerView.path("buyerId").asLong());
        assertEquals("订单买家", buyerView.path("buyerNickname").asText());
        assertEquals(sellerId, buyerView.path("sellerId").asLong());
        assertEquals("订单卖家", buyerView.path("sellerNickname").asText());
        assertEquals(TradeOrderStatus.PENDING.getCode(), buyerView.path("status").asInt());
        assertEquals(0, new BigDecimal("76.50").compareTo(
                buyerView.path("price").decimalValue()));

        JsonNode sellerData = readJson(mockMvc.perform(get("/api/orders/mine")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(0, sellerData.path("buyerOrders").size());
        assertEquals(1, sellerData.path("sellerOrders").size());
        assertEquals(order.getId().longValue(),
                sellerData.path("sellerOrders").get(0).path("id").asLong());

        JsonNode strangerData = readJson(mockMvc.perform(get("/api/orders/mine")
                        .param("buyerId", String.valueOf(buyerId))
                        .param("sellerId", String.valueOf(sellerId))
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + strangerToken))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(0, strangerData.path("buyerOrders").size());
        assertEquals(0, strangerData.path("sellerOrders").size());

        mockMvc.perform(get("/api/orders/mine"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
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

    private long createItem(String token, String title) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 6 收藏与我的接口测试");
        body.put("price", new BigDecimal("76.50"));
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

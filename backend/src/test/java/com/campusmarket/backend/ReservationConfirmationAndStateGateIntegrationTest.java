package com.campusmarket.backend;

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
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ReservationConfirmationAndStateGateIntegrationTest {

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
    void sellerConfirmsOwnPendingAndNoReplayIsAllowed() throws Exception {
        JsonNode seller = registerAndLogin("t6ss_", "确认卖家");
        JsonNode buyer = registerAndLogin("t6sb_", "确认买家");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();
        long itemId = createItem(sellerToken, "卖家确认成交 " + shortId(), new BigDecimal("58.80"));
        long orderId = reserveAndGetId(buyerToken, itemId);

        mockMvc.perform(confirmRequest(buyerToken, orderId))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));
        assertEquals(TradeOrderStatus.PENDING.getCode(),
                tradeOrderMapper.selectById(orderId).getStatus().intValue());
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        JsonNode confirmed = readJson(mockMvc.perform(confirmRequest(sellerToken, orderId))
                        .andExpect(status().isOk())
                        .andExpect(jsonPath("$.code").value(0))
                        .andReturn()).path("data");
        assertEquals(TradeOrderStatus.COMPLETED.getCode(), confirmed.path("status").asInt());
        assertEquals(ItemStatus.SOLD.getCode(), confirmed.path("itemStatus").asInt());
        assertEquals(0, new BigDecimal("58.80").compareTo(confirmed.path("price").decimalValue()));
        assertEquals(TradeOrderStatus.COMPLETED.getCode(),
                tradeOrderMapper.selectById(orderId).getStatus().intValue());
        assertEquals(ItemStatus.SOLD.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        // 成交之后不能重复确认，也不能再取消。
        mockMvc.perform(confirmRequest(sellerToken, orderId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(post("/api/orders/{id}/cancel", orderId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertEquals(TradeOrderStatus.COMPLETED.getCode(),
                tradeOrderMapper.selectById(orderId).getStatus().intValue());
        assertEquals(ItemStatus.SOLD.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        // 买家先取消的预约，卖家也不能再确认。
        long secondItemId = createItem(sellerToken, "取消后不能确认 " + shortId(), new BigDecimal("21.00"));
        long cancelledOrderId = reserveAndGetId(buyerToken, secondItemId);
        mockMvc.perform(post("/api/orders/{id}/cancel", cancelledOrderId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isOk());
        mockMvc.perform(confirmRequest(sellerToken, cancelledOrderId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        assertEquals(TradeOrderStatus.CANCELLED.getCode(),
                tradeOrderMapper.selectById(cancelledOrderId).getStatus().intValue());
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(secondItemId).getStatus().intValue());

        mockMvc.perform(confirmRequest(sellerToken, 999999999999L))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
    }

    @Test
    void fullTwoUserLifecycleWorksThroughRealApis() throws Exception {
        JsonNode seller = registerAndLogin("t6ls_", "闭环卖家");
        JsonNode buyer = registerAndLogin("t6lb_", "闭环买家");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();
        String title = "完整预约闭环 " + shortId();
        long itemId = createItem(sellerToken, title, new BigDecimal("52.00"));

        mockMvc.perform(post("/api/favorites/{itemId}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.favorited").value(true));

        long firstOrder = reserveAndGetId(buyerToken, itemId);
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        mockMvc.perform(post("/api/orders/{id}/cancel", firstOrder)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isOk());
        assertEquals(ItemStatus.ON_SALE.getCode(), itemMapper.selectById(itemId).getStatus().intValue());

        long secondOrder = reserveAndGetId(buyerToken, itemId);
        assertNotEquals(firstOrder, secondOrder);
        JsonNode completed = readJson(mockMvc.perform(confirmRequest(sellerToken, secondOrder))
                        .andExpect(status().isOk())
                        .andReturn()).path("data");
        assertEquals(TradeOrderStatus.COMPLETED.getCode(), completed.path("status").asInt());
        assertEquals(ItemStatus.SOLD.getCode(), completed.path("itemStatus").asInt());

        JsonNode detail = readJson(mockMvc.perform(get("/api/items/{id}", itemId))
                        .andExpect(status().isOk())
                        .andReturn()).path("data");
        assertEquals(ItemStatus.SOLD.getCode(), detail.path("status").asInt());

        // 买家订单页同时能看到已取消和已完成两条订单；卖家也看到同一商品的两条记录。
        JsonNode buyerMine = readJson(mockMvc.perform(get("/api/orders/mine")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(2, buyerMine.path("buyerOrders").size());
        Set<Integer> buyerStatuses = new HashSet<>();
        for (JsonNode order : buyerMine.path("buyerOrders")) {
            buyerStatuses.add(order.path("status").asInt());
        }
        assertEquals(Set.of(TradeOrderStatus.CANCELLED.getCode(),
                TradeOrderStatus.COMPLETED.getCode()), buyerStatuses);
        assertEquals(0, buyerMine.path("sellerOrders").size());
        JsonNode sellerMine = readJson(mockMvc.perform(get("/api/orders/mine")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(2, sellerMine.path("sellerOrders").size());
        assertEquals(0, sellerMine.path("buyerOrders").size());

        mockMvc.perform(confirmRequest(sellerToken, secondOrder))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(post("/api/orders/{id}/cancel", secondOrder)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
    }

    @Test
    void reservedItemRejectsEditManualStatusAndDeleteButIsStillReadable() throws Exception {
        JsonNode seller = registerAndLogin("t6gs_", "门禁卖家");
        JsonNode buyer = registerAndLogin("t6gb_", "门禁买家");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();
        String title = "预约中只读 " + shortId();
        long itemId = createItem(sellerToken, title, new BigDecimal("58.00"));
        long orderId = reserveAndGetId(buyerToken, itemId);

        mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(4));
        JsonNode reservedPage = readJson(mockMvc.perform(get("/api/items")
                        .param("status", "4").param("keyword", title))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        assertEquals(1, reservedPage.path("total").asInt());
        assertEquals(itemId, reservedPage.path("records").get(0).path("id").asLong());
        assertEquals(ItemStatus.RESERVED.getCode(), reservedPage.path("records").get(0).path("status").asInt());
        mockMvc.perform(get("/api/items").param("status", "5"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        for (int target : new int[]{3, 1, 2}) {
            mockMvc.perform(patch("/api/items/{id}/status", itemId)
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(objectMapper.writeValueAsString(Map.of("status", target))))
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
        }
        // 手动 PATCH 永远不接受 4，再次验证 400 校验而不是业务 409。
        mockMvc.perform(patch("/api/items/{id}/status", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":4}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        Map<String, Object> edit = new LinkedHashMap<>();
        edit.put("categoryId", 1);
        edit.put("title", "被篡改的标题");
        edit.put("description", "被篡改的描述");
        edit.put("price", new BigDecimal("1.00"));
        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(edit)))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(delete("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));

        JsonNode unchanged = readJson(mockMvc.perform(get("/api/items/{id}", itemId))
                        .andExpect(status().isOk())
                        .andReturn()).path("data");
        assertEquals(title, unchanged.path("title").asText());
        assertEquals(0, new BigDecimal("58.00").compareTo(unchanged.path("price").decimalValue()));
        assertEquals(ItemStatus.RESERVED.getCode(), unchanged.path("status").asInt());
        assertEquals(ItemStatus.RESERVED.getCode(), itemMapper.selectById(itemId).getStatus().intValue());
        assertEquals(TradeOrderStatus.PENDING.getCode(),
                tradeOrderMapper.selectById(orderId).getStatus().intValue());
    }

    @Test
    void manualStatusChangesFollowTheWhitelistAndAllowedEditsStillWork() throws Exception {
        JsonNode seller = registerAndLogin("t6ws_", "白名单卖家");
        JsonNode buyer = registerAndLogin("t6wb_", "白名单买家");
        String sellerToken = seller.path("token").asText();
        String buyerToken = buyer.path("token").asText();

        long soldManuallyId = createItem(sellerToken, "手动状态白名单 " + shortId(), new BigDecimal("31.00"));
        // 相同状态重复 PATCH 不在白名单内。
        mockMvc.perform(patch("/api/items/{id}/status", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":1}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(patch("/api/items/{id}/status", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(3));
        mockMvc.perform(patch("/api/items/{id}/status", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":1}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(1));
        mockMvc.perform(patch("/api/items/{id}/status", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":2}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(2));

        for (int target : new int[]{1, 2, 3}) {
            mockMvc.perform(patch("/api/items/{id}/status", soldManuallyId)
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(objectMapper.writeValueAsString(Map.of("status", target))))
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
        }
        // 已售出后不能编辑、删除，也不能重新上架。
        mockMvc.perform(put("/api/items/{id}", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(itemBody("已售不能改", new BigDecimal("1.00")))))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(delete("/api/items/{id}", soldManuallyId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));

        // 下架态允许编辑，但 3→2 不合法；下架态也可以删除。
        long offShelfId = createItem(sellerToken, "下架态检查 " + shortId(), new BigDecimal("22.00"));
        mockMvc.perform(patch("/api/items/{id}/status", offShelfId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isOk());
        mockMvc.perform(put("/api/items/{id}", offShelfId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(itemBody("下架后已编辑", new BigDecimal("23.50")))))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.title").value("下架后已编辑"))
                .andExpect(jsonPath("$.data.status").value(3));
        mockMvc.perform(patch("/api/items/{id}/status", offShelfId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":2}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40902));
        mockMvc.perform(delete("/api/items/{id}", offShelfId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/items/{id}", offShelfId))
                .andExpect(status().isNotFound());
    }

    private MockHttpServletRequestBuilder reserveRequest(String token, long itemId) throws Exception {
        return post("/api/orders")
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("itemId", itemId)));
    }

    private MockHttpServletRequestBuilder confirmRequest(String token, long orderId) {
        return post("/api/orders/{id}/confirm", orderId)
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token);
    }

    private long reserveAndGetId(String token, long itemId) throws Exception {
        MvcResult result = mockMvc.perform(reserveRequest(token, itemId))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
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
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(itemBody(title, price))))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private Map<String, Object> itemBody(String title, BigDecimal price) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 6 确认成交与状态门禁测试");
        body.put("price", price);
        return body;
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private String shortId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }
}

package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.TradeOrder;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.ItemMapper;
import com.campusmarket.backend.mapper.TradeOrderMapper;
import com.campusmarket.backend.mapper.UserMapper;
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
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class AdminItemManagementIntegrationTest {

    private static final String PASSWORD = "Day7AdminTest#2026";
    private static final Set<String> ITEM_RESPONSE_FIELDS = Set.of(
            "id", "title", "imageUrl", "price", "status",
            "categoryId", "categoryName", "sellerId", "sellerNickname",
            "createdAt", "updatedAt");

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Autowired
    private UserMapper userMapper;

    @Autowired
    private ItemMapper itemMapper;

    @Autowired
    private TradeOrderMapper tradeOrderMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void adminItemEndpointsAreProtectedByAdminGate() throws Exception {
        mockMvc.perform(get("/api/admin/items"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        assertNull(CurrentUserContext.get());

        Session user = registerAndLogin("t7iu_", "商品越权测试用户");
        long itemId = createItem(user.token(), "普通用户不能管理 " + shortId(), new BigDecimal("12.00"));

        mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + user.token()))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40302))
                .andExpect(jsonPath("$.data").isEmpty());
        assertNull(CurrentUserContext.get());

        adminPatchStatus(user.token(), itemId, 3)
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40302))
                .andExpect(jsonPath("$.data").isEmpty());
        assertEquals(1, itemMapper.selectById(itemId).getStatus().intValue());
        assertNull(CurrentUserContext.get());
    }

    @Test
    void adminListsOnlyNonDeletedItemsWithFiltersPaginationAndAllowlistedFields() throws Exception {
        Session admin = registerAdmin("t7ia_");
        Session seller = registerAndLogin("t7is_", "管理端列表卖家");
        Session buyer = registerAndLogin("t7ib_", "管理端列表买家");
        String marker = "adm-list-" + shortId();

        long onSaleId = createItem(seller.token(), marker + " 在售", new BigDecimal("11.10"));
        long offShelfId = createItem(seller.token(), marker + " 下架", new BigDecimal("12.20"));
        sellerPatch(seller.token(), offShelfId, 3).andExpect(status().isOk());
        long reservedId = createItem(seller.token(), marker + " 预约", new BigDecimal("13.30"));
        reserve(buyer.token(), reservedId).andExpect(status().isCreated());
        long soldId = createItem(seller.token(), marker + " 售出", new BigDecimal("14.40"));
        sellerPatch(seller.token(), soldId, 2).andExpect(status().isOk());
        long deletedId = createItem(seller.token(), marker + " 已删除", new BigDecimal("15.50"));
        mockMvc.perform(delete("/api/items/{id}", deletedId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + seller.token()))
                .andExpect(status().isOk());

        JsonNode firstPage = readJson(mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .param("keyword", marker)
                        .param("current", "1")
                        .param("size", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn()).path("data");
        assertEquals(4, firstPage.path("total").asInt());
        assertEquals(1, firstPage.path("current").asInt());
        assertEquals(2, firstPage.path("size").asInt());
        assertEquals(2, firstPage.path("pages").asInt());
        assertEquals(2, firstPage.path("records").size());

        JsonNode all = readJson(mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .param("keyword", marker)
                        .param("size", "10"))
                .andExpect(status().isOk())
                .andReturn()).path("data");
        Set<Long> listedIds = new HashSet<>();
        for (JsonNode row : all.path("records")) {
            Set<String> actualFields = new HashSet<>();
            row.fieldNames().forEachRemaining(actualFields::add);
            assertEquals(ITEM_RESPONSE_FIELDS, actualFields);
            assertEquals(seller.id(), row.path("sellerId").asLong());
            assertEquals("管理端列表卖家", row.path("sellerNickname").asText());
            assertEquals(1, row.path("categoryId").asLong());
            assertFalse(row.path("categoryName").asText().isBlank());
            listedIds.add(row.path("id").asLong());
        }
        assertEquals(Set.of(onSaleId, offShelfId, reservedId, soldId), listedIds);
        assertFalse(listedIds.contains(deletedId));

        JsonNode onSale = findById(all.path("records"), onSaleId);
        assertNotNull(onSale);
        assertEquals(marker + " 在售", onSale.path("title").asText());
        assertEquals(0, new BigDecimal("11.10").compareTo(onSale.path("price").decimalValue()));
        assertEquals(1, onSale.path("status").asInt());
        assertFalse(onSale.path("createdAt").isNull());
        assertFalse(onSale.path("updatedAt").isNull());

        Map<Integer, Long> expectedByStatus = new HashMap<>();
        expectedByStatus.put(1, onSaleId);
        expectedByStatus.put(2, soldId);
        expectedByStatus.put(3, offShelfId);
        expectedByStatus.put(4, reservedId);
        for (Map.Entry<Integer, Long> entry : expectedByStatus.entrySet()) {
            JsonNode filtered = readJson(mockMvc.perform(get("/api/admin/items")
                            .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                            .param("keyword", marker)
                            .param("status", String.valueOf(entry.getKey()))
                            .param("size", "10"))
                    .andExpect(status().isOk())
                    .andReturn()).path("data");
            assertEquals(1, filtered.path("total").asInt());
            assertEquals(entry.getValue(), filtered.path("records").get(0).path("id").asLong());
            assertEquals(entry.getKey(), filtered.path("records").get(0).path("status").asInt());
        }

        mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .param("status", "5"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));
        mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .param("size", "101"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));
        mockMvc.perform(get("/api/admin/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + admin.token())
                        .param("current", "0"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        String raw = all.toString().toLowerCase();
        assertFalse(raw.contains("password"));
        assertFalse(raw.contains("phone"));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void adminOnlyTogglesOnSaleAndOffShelfWithoutTouchingOtherItemFields() throws Exception {
        Session admin = registerAdmin("t7ta_");
        Session seller = registerAndLogin("t7ts_", "管理员上下架卖家");
        long itemId = createItem(seller.token(), "管理员可上下架 " + shortId(), new BigDecimal("123.45"));
        Item before = itemMapper.selectById(itemId);
        assertEquals(1, before.getStatus().intValue());

        JsonNode offShelf = readJson(adminPatchStatus(admin.token(), itemId, 3)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn()).path("data");
        assertEquals(itemId, offShelf.path("id").asLong());
        assertEquals(3, offShelf.path("status").asInt());
        assertEquals(before.getTitle(), offShelf.path("title").asText());
        Item afterOffShelf = itemMapper.selectById(itemId);
        assertItemBusinessFieldsUnchanged(before, afterOffShelf);
        assertEquals(3, afterOffShelf.getStatus().intValue());

        JsonNode onSale = readJson(adminPatchStatus(admin.token(), itemId, 1)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn()).path("data");
        assertEquals(1, onSale.path("status").asInt());
        Item afterRestore = itemMapper.selectById(itemId);
        assertItemBusinessFieldsUnchanged(before, afterRestore);
        assertEquals(1, afterRestore.getStatus().intValue());

        for (int invalidTarget : new int[]{1, 2, 4}) {
            adminPatchStatus(admin.token(), itemId, invalidTarget)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902))
                    .andExpect(jsonPath("$.data").isEmpty());
            assertEquals(1, itemMapper.selectById(itemId).getStatus().intValue());
        }
        Long orderCount = tradeOrderMapper.selectCount(new LambdaQueryWrapper<TradeOrder>()
                .eq(TradeOrder::getItemId, itemId));
        assertEquals(0L, orderCount.longValue());

        mockMvc.perform(delete("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + seller.token()))
                .andExpect(status().isOk());
        adminPatchStatus(admin.token(), itemId, 3)
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
        assertNull(CurrentUserContext.get());
    }

    @Test
    void reservedAndSoldItemsAreReadOnlyAndOrdersStayIntact() throws Exception {
        Session admin = registerAdmin("t7ra_");
        Session seller = registerAndLogin("t7rs_", "只读状态卖家");
        Session buyer = registerAndLogin("t7rb_", "只读状态买家");

        long reservedItemId = createItem(seller.token(), "预约中管理员只读 " + shortId(), new BigDecimal("88.00"));
        long pendingOrderId = reserveOrderId(buyer.token(), reservedItemId);
        TradeOrder pendingBefore = tradeOrderMapper.selectById(pendingOrderId);

        for (int target : new int[]{1, 2, 3, 4}) {
            adminPatchStatus(admin.token(), reservedItemId, target)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(4, itemMapper.selectById(reservedItemId).getStatus().intValue());
        }
        TradeOrder pendingAfter = tradeOrderMapper.selectById(pendingOrderId);
        assertEquals(0, pendingAfter.getStatus().intValue());
        assertEquals(pendingBefore.getPrice(), pendingAfter.getPrice());
        assertEquals(pendingBefore.getBuyerId(), pendingAfter.getBuyerId());
        assertEquals(pendingBefore.getSellerId(), pendingAfter.getSellerId());
        assertEquals(1L, tradeOrderMapper.selectCount(new LambdaQueryWrapper<TradeOrder>()
                .eq(TradeOrder::getItemId, reservedItemId).eq(TradeOrder::getStatus, 0)).longValue());

        long soldItemId = createItem(seller.token(), "成交后管理员只读 " + shortId(), new BigDecimal("99.00"));
        long completedOrderId = reserveOrderId(buyer.token(), soldItemId);
        mockMvc.perform(post("/api/orders/{id}/confirm", completedOrderId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + seller.token()))
                .andExpect(status().isOk());
        TradeOrder completedBefore = tradeOrderMapper.selectById(completedOrderId);

        for (int target : new int[]{1, 2, 3, 4}) {
            adminPatchStatus(admin.token(), soldItemId, target)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(2, itemMapper.selectById(soldItemId).getStatus().intValue());
        }
        TradeOrder completedAfter = tradeOrderMapper.selectById(completedOrderId);
        assertEquals(2, completedAfter.getStatus().intValue());
        assertEquals(completedBefore.getPrice(), completedAfter.getPrice());
        assertEquals(completedBefore.getBuyerId(), completedAfter.getBuyerId());
        assertEquals(completedBefore.getSellerId(), completedAfter.getSellerId());
        assertNull(CurrentUserContext.get());
    }

    @Test
    void blockingOrdersStopBothDirectionsButCancelledOrderDoesNot() throws Exception {
        Session admin = registerAdmin("t7oa_");
        Session seller = registerAndLogin("t7os_", "旧订单保护卖家");
        Session buyer = registerAndLogin("t7ob_", "旧订单保护买家");

        // 旧库可能出现商品状态与订单不一致：即使 item 仍为 1，有关联订单也不允许管理员下架。
        for (int orderStatus : new int[]{0, 1, 2}) {
            long itemId = createItem(seller.token(), "在售拦截下架 " + orderStatus + " " + shortId(),
                    new BigDecimal("61.00"));
            long orderId = insertOrder(buyer.id(), seller.id(), itemId, orderStatus);
            adminPatchStatus(admin.token(), itemId, 3)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(1, itemMapper.selectById(itemId).getStatus().intValue());
            assertEquals(orderStatus, tradeOrderMapper.selectById(orderId).getStatus().intValue());
        }

        // item 为 3 但还关联未完成/已完成订单时，同样不能恢复在售。
        for (int orderStatus : new int[]{0, 1, 2}) {
            long itemId = createItem(seller.token(), "下架拦截恢复 " + orderStatus + " " + shortId(),
                    new BigDecimal("62.00"));
            sellerPatch(seller.token(), itemId, 3).andExpect(status().isOk());
            long orderId = insertOrder(buyer.id(), seller.id(), itemId, orderStatus);
            adminPatchStatus(admin.token(), itemId, 1)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(3, itemMapper.selectById(itemId).getStatus().intValue());
            assertEquals(orderStatus, tradeOrderMapper.selectById(orderId).getStatus().intValue());
        }

        // 正常取消留下的 CANCELLED 历史订单不阻止管理员上下架。
        long restorableItemId = createItem(seller.token(), "取消后可恢复 " + shortId(), new BigDecimal("63.00"));
        long cancelledOrderId = reserveOrderId(buyer.token(), restorableItemId);
        mockMvc.perform(post("/api/orders/{id}/cancel", cancelledOrderId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyer.token()))
                .andExpect(status().isOk());
        assertEquals(3, tradeOrderMapper.selectById(cancelledOrderId).getStatus().intValue());
        assertEquals(1, itemMapper.selectById(restorableItemId).getStatus().intValue());

        adminPatchStatus(admin.token(), restorableItemId, 3)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(3));
        adminPatchStatus(admin.token(), restorableItemId, 1)
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(1));
        assertEquals(1, itemMapper.selectById(restorableItemId).getStatus().intValue());
        assertEquals(3, tradeOrderMapper.selectById(cancelledOrderId).getStatus().intValue());
        assertNull(CurrentUserContext.get());
    }

    private void assertItemBusinessFieldsUnchanged(Item before, Item after) {
        assertEquals(before.getId(), after.getId());
        assertEquals(before.getSellerId(), after.getSellerId());
        assertEquals(before.getCategoryId(), after.getCategoryId());
        assertEquals(before.getTitle(), after.getTitle());
        assertEquals(before.getDescription(), after.getDescription());
        assertEquals(before.getImageUrl(), after.getImageUrl());
        assertEquals(0, before.getPrice().compareTo(after.getPrice()));
        assertEquals(before.getDeleted(), after.getDeleted());
        assertEquals(before.getCreatedAt(), after.getCreatedAt());
    }

    private JsonNode findById(JsonNode records, long id) {
        for (JsonNode row : records) {
            if (row.path("id").asLong() == id) {
                return row;
            }
        }
        return null;
    }

    private long insertOrder(long buyerId, long sellerId, long itemId, int status) {
        TradeOrder order = new TradeOrder();
        order.setBuyerId(buyerId);
        order.setSellerId(sellerId);
        order.setItemId(itemId);
        order.setPrice(itemMapper.selectById(itemId).getPrice());
        order.setStatus(status);
        tradeOrderMapper.insert(order);
        assertNotNull(order.getId());
        return order.getId();
    }

    private ResultActions adminPatchStatus(String token, long itemId, int targetStatus) throws Exception {
        return mockMvc.perform(patch("/api/admin/items/{id}/status", itemId)
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("status", targetStatus))));
    }

    private ResultActions sellerPatch(String token, long itemId, int targetStatus) throws Exception {
        return mockMvc.perform(patch("/api/items/{id}/status", itemId)
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("status", targetStatus))));
    }

    private ResultActions reserve(String token, long itemId) throws Exception {
        return mockMvc.perform(post("/api/orders")
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("itemId", itemId))));
    }

    private long reserveOrderId(String token, long itemId) throws Exception {
        MvcResult result = reserve(token, itemId)
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private long createItem(String token, String title, BigDecimal price) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 7 管理员商品管理测试");
        body.put("price", price);
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private Session registerAndLogin(String prefix, String nickname) throws Exception {
        String username = prefix + shortId();
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", nickname));
        mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(registerJson))
                .andExpect(status().isCreated());

        String loginJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
        MvcResult login = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson))
                .andExpect(status().isOk())
                .andReturn();
        JsonNode data = readJson(login).path("data");
        return new Session(data.path("token").asText(), data.path("user").path("id").asLong(), username);
    }

    private Session registerAdmin(String prefix) throws Exception {
        Session user = registerAndLogin(prefix, "管理员商品测试用户");
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, user.id())
                .set(User::getRole, "ADMIN"));
        return new Session(user.token(), user.id(), user.username());
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private String shortId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }

    private record Session(String token, long id, String username) {
    }
}

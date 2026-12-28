package com.campusmarket.backend;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.campusmarket.backend.entity.Favorite;
import com.campusmarket.backend.entity.Item;
import com.campusmarket.backend.entity.TradeOrder;
import com.campusmarket.backend.entity.User;
import com.campusmarket.backend.mapper.FavoriteMapper;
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
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.ResultActions;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
@TestPropertySource(properties = "campus.upload.image-dir=target/test-uploads")
class FullChainRegressionIntegrationTest {

    private static final String PASSWORD = "Day7FullFlow#2026";
    private static final String NICKNAME = "全链路回归用户";
    private static final byte[] PNG_BYTES = Base64.getDecoder().decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=");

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

    @Autowired
    private FavoriteMapper favoriteMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void fullTradingAndAdminFlowKeepsStateMachineConsistent() throws Exception {
        String uploadedImageUrl = null;
        try {
            Session seller = registerAndLogin("t7fs_", "全链路卖家");
            Session buyer = registerAndLogin("t7fb_", "全链路买家");
            Session admin = registerAndLogin("t7fa_", "全链路管理员");
            promoteToAdmin(admin.id());
            String adminToken = login(admin.username());
            assertEquals("ADMIN", loginUserRole(adminToken));

            // 登录后 /me 返回公开资料，不包含密码字段。
            JsonNode me = readJson(mockMvc.perform(get("/api/user/me")
                            .header(HttpHeaders.AUTHORIZATION, bearer(seller.token())))
                    .andExpect(status().isOk())
                    .andReturn()).path("data");
            assertEquals(seller.id(), me.path("id").asLong());
            assertEquals("全链路卖家", me.path("nickname").asText());
            assertFalse(me.has("passwordHash"));
            assertFalse(me.has("password_hash"));
            assertFalse(me.has("phone"));

            // 真正上传一张 PNG，再把返回的 imageUrl 用于发布。
            MockMultipartFile png = new MockMultipartFile(
                    "file", "flow-evidence.png", MediaType.IMAGE_PNG_VALUE, PNG_BYTES);
            uploadedImageUrl = readJson(mockMvc.perform(multipart("/api/items/images")
                            .file(png)
                            .header(HttpHeaders.AUTHORIZATION, bearer(seller.token())))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).at("/data/imageUrl").asText();
            assertTrue(uploadedImageUrl.matches("/uploads/items/[0-9a-f-]{36}\\.png"));

            String marker = "T7FULL" + shortId();
            String title = "全链路验收 " + marker;
            String description = "带图发布与搜索回归 " + marker;
            long itemId = createItem(seller.token(), title, description,
                    new BigDecimal("128.80"), uploadedImageUrl);
            String secondMarker = "T7ADMIN" + shortId();
            long secondItemId = createItem(seller.token(), "管理员操作另一件在售 " + secondMarker,
                    "该商品用于管理员下架恢复，不能被成交", new BigDecimal("45.60"), null);

            Item createdItem = itemMapper.selectById(itemId);
            assertEquals(1, createdItem.getStatus().intValue());
            assertEquals(uploadedImageUrl, createdItem.getImageUrl());
            assertEquals(seller.id(), createdItem.getSellerId().longValue());

            // 公开搜索：关键词、分类、状态、价格区间、排序和分页参数一起使用。
            JsonNode search = readJson(mockMvc.perform(get("/api/items")
                            .param("keyword", marker)
                            .param("categoryId", "1")
                            .param("status", "1")
                            .param("minPrice", "100")
                            .param("maxPrice", "150")
                            .param("sort", "priceAsc")
                            .param("current", "1")
                            .param("size", "10"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            assertEquals(1, search.path("total").asInt());
            assertEquals(itemId, search.path("records").get(0).path("id").asLong());
            assertEquals(title, search.path("records").get(0).path("title").asText());
            assertEquals(uploadedImageUrl, search.path("records").get(0).path("imageUrl").asText());

            // 公开详情和公开图片都能读取，卖家公开信息只含 id、nickname。
            JsonNode detail = readJson(mockMvc.perform(get("/api/items/{id}", itemId))
                    .andExpect(status().isOk())
                    .andReturn()).path("data");
            assertEquals(1, detail.path("status").asInt());
            assertEquals(uploadedImageUrl, detail.path("imageUrl").asText());
            assertEquals(Set.of("id", "nickname"), fieldNames(detail.path("seller")));
            assertEquals(seller.id(), detail.at("/seller/id").asLong());
            mockMvc.perform(get(uploadedImageUrl))
                    .andExpect(status().isOk())
                    .andExpect(content().contentType(MediaType.IMAGE_PNG));

            // 收藏幂等，且收藏列表能看到带图商品。
            mockMvc.perform(post("/api/favorites/{itemId}", itemId)
                            .header(HttpHeaders.AUTHORIZATION, bearer(buyer.token())))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.favorited").value(true));
            mockMvc.perform(post("/api/favorites/{itemId}", itemId)
                            .header(HttpHeaders.AUTHORIZATION, bearer(buyer.token())))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.favorited").value(true));
            JsonNode favorites = readJson(mockMvc.perform(get("/api/favorites")
                            .header(HttpHeaders.AUTHORIZATION, bearer(buyer.token())))
                    .andExpect(status().isOk())
                    .andReturn()).path("data");
            assertEquals(1, favorites.size());
            assertEquals(itemId, favorites.get(0).path("itemId").asLong());
            assertEquals(uploadedImageUrl, favorites.get(0).path("imageUrl").asText());
            assertEquals(1L, favoriteMapper.selectCount(new LambdaQueryWrapper<Favorite>()
                    .eq(Favorite::getUserId, buyer.id())
                    .eq(Favorite::getItemId, itemId)).longValue());

            // 第一次预约，只提交 itemId；金额从数据库读取为 128.80。
            JsonNode firstReservation = readJson(reserve(buyer.token(), itemId)
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            long firstOrderId = firstReservation.path("id").asLong();
            assertEquals(0, firstReservation.path("status").asInt());
            assertEquals(4, firstReservation.path("itemStatus").asInt());
            assertEquals(0, new BigDecimal("128.80")
                    .compareTo(firstReservation.path("price").decimalValue()));
            assertEquals(4, itemMapper.selectById(itemId).getStatus().intValue());

            // 管理员不能绕过 PENDING 预约下架；驳回后订单和商品状态不变。
            adminPatchStatus(adminToken, itemId, 3)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(4, itemMapper.selectById(itemId).getStatus().intValue());
            assertEquals(0, tradeOrderMapper.selectById(firstOrderId).getStatus().intValue());

            // 买家取消：订单 CANCELLED，商品恢复在售。
            JsonNode cancelled = readJson(mockMvc.perform(post("/api/orders/{id}/cancel", firstOrderId)
                            .header(HttpHeaders.AUTHORIZATION, bearer(buyer.token())))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            assertEquals(3, cancelled.path("status").asInt());
            assertEquals(1, cancelled.path("itemStatus").asInt());
            assertEquals(1, itemMapper.selectById(itemId).getStatus().intValue());

            // 同一买家再次预约：新订单，仍为 PENDING，价格快照一致。
            JsonNode secondReservation = readJson(reserve(buyer.token(), itemId)
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            long secondOrderId = secondReservation.path("id").asLong();
            assertNotEquals(firstOrderId, secondOrderId);
            assertEquals(0, secondReservation.path("status").asInt());
            assertEquals(4, secondReservation.path("itemStatus").asInt());
            assertEquals(0, new BigDecimal("128.80")
                    .compareTo(secondReservation.path("price").decimalValue()));
            assertEquals(4, itemMapper.selectById(itemId).getStatus().intValue());

            // 卖家确认成交：订单 COMPLETED，商品 SOLD。
            JsonNode confirmed = readJson(mockMvc.perform(post("/api/orders/{id}/confirm", secondOrderId)
                            .header(HttpHeaders.AUTHORIZATION, bearer(seller.token())))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            assertEquals(2, confirmed.path("status").asInt());
            assertEquals(2, confirmed.path("itemStatus").asInt());
            assertEquals(0, new BigDecimal("128.80")
                    .compareTo(confirmed.path("price").decimalValue()));
            assertEquals(2, itemMapper.selectById(itemId).getStatus().intValue());

            JsonNode ordersMine = readJson(mockMvc.perform(get("/api/orders/mine")
                            .header(HttpHeaders.AUTHORIZATION, bearer(buyer.token())))
                    .andExpect(status().isOk())
                    .andReturn()).path("data");
            assertEquals(2, ordersMine.path("buyerOrders").size());
            assertEquals(0, ordersMine.path("sellerOrders").size());
            Set<Integer> orderStatuses = new java.util.HashSet<>();
            for (JsonNode order : ordersMine.path("buyerOrders")) {
                orderStatuses.add(order.path("status").asInt());
                assertEquals(itemId, order.path("itemId").asLong());
                assertEquals(0, new BigDecimal("128.80")
                        .compareTo(order.path("price").decimalValue()));
            }
            assertEquals(Set.of(2, 3), orderStatuses);

            List<TradeOrder> storedOrders = tradeOrderMapper.selectList(
                    new LambdaQueryWrapper<TradeOrder>()
                            .eq(TradeOrder::getItemId, itemId)
                            .orderByAsc(TradeOrder::getId));
            assertEquals(2, storedOrders.size());
            assertEquals(3, storedOrders.get(0).getStatus().intValue());
            assertEquals(2, storedOrders.get(1).getStatus().intValue());
            for (TradeOrder order : storedOrders) {
                assertEquals(0, new BigDecimal("128.80").compareTo(order.getPrice()));
            }

            // 管理员操作另一件仍在售商品；成交商品保持 SOLD 终态。
            assertEquals(1, itemMapper.selectById(secondItemId).getStatus().intValue());
            adminPatchStatus(adminToken, secondItemId, 3)
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.status").value(3));
            assertEquals(3, itemMapper.selectById(secondItemId).getStatus().intValue());
            assertEquals(2, itemMapper.selectById(itemId).getStatus().intValue());
            adminPatchStatus(adminToken, secondItemId, 1)
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.data.status").value(1));
            assertEquals(1, itemMapper.selectById(secondItemId).getStatus().intValue());

            adminPatchStatus(adminToken, itemId, 1)
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.code").value(40902));
            assertEquals(2, itemMapper.selectById(itemId).getStatus().intValue());
            assertEquals(2L, tradeOrderMapper.selectCount(new LambdaQueryWrapper<TradeOrder>()
                    .eq(TradeOrder::getItemId, itemId)).longValue());
            assertEquals(3, tradeOrderMapper.selectById(firstOrderId).getStatus().intValue());
            assertEquals(2, tradeOrderMapper.selectById(secondOrderId).getStatus().intValue());
            assertEquals(1L, favoriteMapper.selectCount(new LambdaQueryWrapper<Favorite>()
                    .eq(Favorite::getUserId, buyer.id())
                    .eq(Favorite::getItemId, itemId)).longValue());

            JsonNode adminItems = readJson(mockMvc.perform(get("/api/admin/items")
                            .header(HttpHeaders.AUTHORIZATION, bearer(adminToken))
                            .param("keyword", marker)
                            .param("size", "10"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.code").value(0))
                    .andReturn()).path("data");
            assertEquals(1, adminItems.path("total").asInt());
            assertEquals(itemId, adminItems.path("records").get(0).path("id").asLong());
            assertEquals(2, adminItems.path("records").get(0).path("status").asInt());
            assertEquals("全链路卖家", adminItems.path("records").get(0).path("sellerNickname").asText());

            assertNull(CurrentUserContext.get());
        } finally {
            if (uploadedImageUrl != null) {
                Files.deleteIfExists(Path.of("target/test-uploads")
                        .resolve(Path.of(uploadedImageUrl).getFileName()));
            }
        }
    }

    private ResultActions reserve(String token, long itemId) throws Exception {
        return mockMvc.perform(post("/api/orders")
                .header(HttpHeaders.AUTHORIZATION, bearer(token))
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("itemId", itemId))));
    }

    private ResultActions adminPatchStatus(String token, long itemId, int targetStatus) throws Exception {
        return mockMvc.perform(patch("/api/admin/items/{id}/status", itemId)
                .header(HttpHeaders.AUTHORIZATION, bearer(token))
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("status", targetStatus))));
    }

    private long createItem(String token, String title, String description,
                            BigDecimal price, String imageUrl) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", description);
        body.put("price", price);
        if (imageUrl != null) {
            body.put("imageUrl", imageUrl);
        }
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, bearer(token))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.code").value(0))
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
        String token = login(username);
        User saved = userMapper.selectOne(new LambdaQueryWrapper<User>()
                .eq(User::getUsername, username));
        assertNotNull(saved);
        assertEquals(nickname, saved.getNickname());
        return new Session(token, saved.getId(), username);
    }

    private String login(String username) throws Exception {
        String loginJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD));
        MvcResult login = mockMvc.perform(post("/api/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(loginJson))
                .andExpect(status().isOk())
                .andReturn();
        return readJson(login).at("/data/token").asText();
    }

    private String loginUserRole(String token) throws Exception {
        return readJson(mockMvc.perform(get("/api/user/me")
                        .header(HttpHeaders.AUTHORIZATION, bearer(token)))
                .andExpect(status().isOk())
                .andReturn()).at("/data/role").asText();
    }

    private void promoteToAdmin(long userId) {
        userMapper.update(null, new LambdaUpdateWrapper<User>()
                .eq(User::getId, userId)
                .set(User::getRole, "ADMIN"));
    }

    private Set<String> fieldNames(JsonNode node) {
        Set<String> names = new java.util.HashSet<>();
        node.fieldNames().forEachRemaining(names::add);
        return names;
    }

    private String bearer(String token) {
        return "Bearer " + token;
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

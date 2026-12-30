package com.campusmarket.backend;

import com.campusmarket.backend.service.AgentConversationOwnershipService;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Day 16：提案/确认/拒绝/幂等/审计的数据库与 HTTP 全边界测试。 */
@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ReservationProposalIntegrationTest {

    private static final String PASSWORD = "Day16Proposal#2026";

    @Autowired private MockMvc mockMvc;
    @Autowired private ObjectMapper objectMapper;
    @Autowired private JdbcTemplate jdbcTemplate;

    @MockitoBean
    private AgentConversationOwnershipService ownershipService;

    @BeforeEach
    void ownershipIsOwnedByDefault() {
        when(ownershipService.isOwnedBy(anyLong(), anyString())).thenReturn(true);
    }

    @AfterEach
    void clearThreadLocal() {
        com.campusmarket.backend.security.CurrentUserContext.clear();
    }

    @Test
    void createOnlyWritesProposalSnapshotAndAuditNeverAnOrder() throws Exception {
        Actor seller = registerAndLogin("d16s_", "提案卖家");
        Actor buyer = registerAndLogin("d16b_", "提案买家");
        long itemId = createItem(seller.token, "Day16 提案商品 " + shortId(), new BigDecimal("88.50"));
        String conversationId = "d16-conv-" + shortId();
        String createRequestId = "create-" + shortId();

        MvcResult created = mockMvc.perform(createProposal(buyer.token, conversationId, itemId, createRequestId))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.action").value("create_reservation"))
                .andExpect(jsonPath("$.data.status").value("pending"))
                .andExpect(jsonPath("$.data.target.itemId").value(itemId))
                .andExpect(jsonPath("$.data.target.status").value(1))
                .andExpect(jsonPath("$.data.target.statusLabel").value("在售"))
                .andReturn();
        JsonNode data = readJson(created).path("data");
        String actionId = data.path("actionId").asText();
        assertEquals(36, actionId.length());
        assertTrue(data.path("target").path("title").asText().startsWith("Day16 提案商品"));
        assertEquals(0, new BigDecimal("88.50").compareTo(data.path("target").path("price").decimalValue()));
        assertTrue(data.path("expiresAtEpochMs").asLong() > System.currentTimeMillis());

        // 关键安全断言：只有提案，没有任何订单，商品仍是原状态并仍可被原业务预约。
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        assertEquals("PENDING", jdbcTemplate.queryForObject(
                "SELECT status FROM reservation_proposal WHERE action_id = ?", String.class, actionId));

        Map<String, Object> audit = jdbcTemplate.queryForMap(
                "SELECT actor_user_id, occurred_at, action_type, target_item_id, result, request_id, order_id "
                        + "FROM reservation_action_audit WHERE action_id = ? ORDER BY id DESC LIMIT 1", actionId);
        assertEquals(buyer.id, ((Number) audit.get("actor_user_id")).longValue());
        assertNotNull(audit.get("occurred_at"));
        assertEquals("CREATE_PROPOSAL", audit.get("action_type"));
        assertEquals(itemId, ((Number) audit.get("target_item_id")).longValue());
        assertEquals("proposal_created", audit.get("result"));
        assertEquals(createRequestId, audit.get("request_id"));
        assertNull(audit.get("order_id"));

        // 复用同一 request_id 重放：返回同一 action_id，不新增提案也不写订单。
        MvcResult replay = mockMvc.perform(createProposal(buyer.token, conversationId, itemId, createRequestId))
                .andExpect(status().isCreated()).andReturn();
        assertEquals(actionId, readJson(replay).path("data").path("actionId").asText());
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_proposal WHERE user_id = ?", buyer.id));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));

        // 同一 request_id 不能偷偷换会话/商品（这里换 conversationId）。
        mockMvc.perform(createProposal(buyer.token, "different-" + shortId(), itemId, createRequestId))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40916));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_proposal WHERE user_id = ?", buyer.id));
    }

    @Test
    void unconfirmedProposalHasNoOrderAndOtherUsersCannotReadOrConfirmIt() throws Exception {
        Actor seller = registerAndLogin("d16os_", "越权卖家");
        Actor buyer = registerAndLogin("d16ob_", "越权买家");
        Actor other = registerAndLogin("d16oo_", "另一位买家");
        long itemId = createItem(seller.token, "越权测试 " + shortId(), new BigDecimal("35.00"));
        String conversationId = "d16-conv-" + shortId();
        String actionId = createProposalAndGetId(buyer.token, conversationId, itemId);
        String originalToken = buyer.token;

        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        mockMvc.perform(confirmProposal(actionId, "confirm-other-old", null))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));
        mockMvc.perform(get("/api/reservation-proposals/{id}", actionId).header(HttpHeaders.AUTHORIZATION,
                        "Bearer " + other.token))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
        MvcResult forbidden = mockMvc.perform(confirmProposal(actionId, "confirm-other-1", other.token))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401))
                .andReturn();
        assertFalse(forbidden.getResponse().getContentAsString().contains(originalToken));

        // 别人不能借 action_id 写任何东西；原买家仍未确认，订单数仍是 0。
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        assertEquals("PENDING", jdbcTemplate.queryForObject(
                "SELECT status FROM reservation_proposal WHERE action_id = ?", String.class, actionId));
        List<Map<String, Object>> audits = jdbcTemplate.queryForList(
                "SELECT actor_user_id, action_type, result FROM reservation_action_audit WHERE action_id = ? "
                        + "ORDER BY id", actionId);
        assertTrue(audits.stream().anyMatch(row -> "confirm_rejected_not_owner".equals(row.get("result"))
                && ((Number) row.get("actor_user_id")).longValue() == other.id));

        // 所有者确认前，GET 只能看到 pending；它仍不是订单。
        mockMvc.perform(get("/api/reservation-proposals/{id}", actionId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyer.token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("pending"))
                .andExpect(jsonPath("$.data.orderId").doesNotExist());
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
    }

    @Test
    void ownerConfirmCreatesRealOrderOnceAndReplayReturnsSameResult() throws Exception {
        Actor seller = registerAndLogin("d16ss_", "成功卖家");
        Actor buyer = registerAndLogin("d16sb_", "成功买家");
        long sellerId = seller.id;
        long buyerId = buyer.id;
        long itemId = createItem(seller.token, "成功确认 " + shortId(), new BigDecimal("88.50"));
        String actionId = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), itemId);
        String confirmRequestId = "confirm-" + shortId();

        MvcResult first = mockMvc.perform(confirmProposal(actionId, confirmRequestId, buyer.token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andExpect(jsonPath("$.data.status").value("confirmed"))
                .andExpect(jsonPath("$.data.orderId").isNumber())
                .andExpect(jsonPath("$.data.orderStatus").value(0))
                .andReturn();
        String firstBody = first.getResponse().getContentAsString();
        long orderId = readJson(first).path("data").path("orderId").asLong();

        // 写入证据：走的是原 trade_order 表，buyer/seller/price 都来自 JWT 与数据库。
        Map<String, Object> order = jdbcTemplate.queryForMap(
                "SELECT buyer_id, seller_id, item_id, price, status FROM trade_order WHERE id = ?", orderId);
        assertEquals(buyerId, ((Number) order.get("buyer_id")).longValue());
        assertEquals(sellerId, ((Number) order.get("seller_id")).longValue());
        assertEquals(itemId, ((Number) order.get("item_id")).longValue());
        assertEquals(0, ((Number) order.get("status")).intValue());
        assertEquals(0, new BigDecimal("88.50").compareTo((BigDecimal) order.get("price")));
        assertEquals(4, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        Map<String, Object> proposal = jdbcTemplate.queryForMap(
                "SELECT status, order_id, resolution_request_id FROM reservation_proposal WHERE action_id = ?", actionId);
        assertEquals("CONFIRMED", proposal.get("status"));
        assertEquals(orderId, ((Number) proposal.get("order_id")).longValue());
        assertEquals(confirmRequestId, proposal.get("resolution_request_id"));

        Map<String, Object> confirmedAudit = jdbcTemplate.queryForMap(
                "SELECT actor_user_id, occurred_at, action_type, target_item_id, result, request_id, order_id "
                        + "FROM reservation_action_audit WHERE action_id = ? AND result = 'confirmed'", actionId);
        assertEquals(buyerId, ((Number) confirmedAudit.get("actor_user_id")).longValue());
        assertNotNull(confirmedAudit.get("occurred_at"));
        assertEquals("CONFIRM_PROPOSAL", confirmedAudit.get("action_type"));
        assertEquals(itemId, ((Number) confirmedAudit.get("target_item_id")).longValue());
        assertEquals(confirmRequestId, confirmedAudit.get("request_id"));
        assertEquals(orderId, ((Number) confirmedAudit.get("order_id")).longValue());

        // 同 request_id 重放：HTTP 200 + 同一个订单，不再 insert trade_order。
        MvcResult replay = mockMvc.perform(confirmProposal(actionId, confirmRequestId, buyer.token))
                .andExpect(status().isOk()).andReturn();
        assertEquals(firstBody, replay.getResponse().getContentAsString());
        assertEquals(1L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirmed'", actionId));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirm_replayed'", actionId));

        // 一次性：换一个新的 request_id 再确认已确认的提案，必须 409 且订单数不变。
        mockMvc.perform(confirmProposal(actionId, "confirm-second-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40912));
        assertEquals(1L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirm_rejected_already_confirmed'", actionId));

        // 响应与审计中都不应出现 JWT；审计只存 who/when/action/target/result/request_id。
        String allAuditValues = jdbcTemplate.queryForList(
                "SELECT actor_user_id, occurred_at, action_type, target_item_id, result, request_id, order_id, action_id "
                        + "FROM reservation_action_audit WHERE action_id = ?", actionId).toString();
        assertFalse(firstBody.contains(buyer.token));
        assertFalse(allAuditValues.contains(buyer.token));
    }

    @Test
    void expiredProposalIsRejectedAndNeverWritesOrder() throws Exception {
        Actor seller = registerAndLogin("d16es_", "过期卖家");
        Actor buyer = registerAndLogin("d16eb_", "过期买家");
        long itemId = createItem(seller.token, "过期提案 " + shortId(), new BigDecimal("20.00"));
        String actionId = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), itemId);
        jdbcTemplate.update("UPDATE reservation_proposal SET expires_at = '2000-01-01 00:00:00.000' WHERE action_id = ?", actionId);

        mockMvc.perform(confirmProposal(actionId, "confirm-expired-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40911));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        Map<String, Object> proposal = jdbcTemplate.queryForMap(
                "SELECT status, failure_code, order_id FROM reservation_proposal WHERE action_id = ?", actionId);
        assertEquals("EXPIRED", proposal.get("status"));
        assertEquals("EXPIRED", proposal.get("failure_code"));
        assertNull(proposal.get("order_id"));
        assertTrue(count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirm_rejected_expired'", actionId) >= 1);
    }

    @Test
    void itemReservedByAnotherBuyerRejectsConfirmWithoutSecondOrder() throws Exception {
        Actor seller = registerAndLogin("d16rs_", "被抢卖家");
        Actor buyer = registerAndLogin("d16rb_", "被抢买家");
        Actor other = registerAndLogin("d16ro_", "抢先买家");
        long itemId = createItem(seller.token, "被抢预约 " + shortId(), new BigDecimal("42.00"));
        String actionId = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), itemId);
        mockMvc.perform(post("/api/orders").header(HttpHeaders.AUTHORIZATION, "Bearer " + other.token)
                        .contentType(MediaType.APPLICATION_JSON).content(objectMapper.writeValueAsString(Map.of("itemId", itemId))))
                .andExpect(status().isCreated());

        mockMvc.perform(confirmProposal(actionId, "confirm-taken-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40913));
        assertEquals(1L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(4, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        Map<String, Object> proposal = jdbcTemplate.queryForMap(
                "SELECT status, failure_code, order_id FROM reservation_proposal WHERE action_id = ?", actionId);
        assertEquals("FAILED", proposal.get("status"));
        assertEquals("ITEM_UNAVAILABLE", proposal.get("failure_code"));
        assertNull(proposal.get("order_id"));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirm_rejected_item_unavailable'", actionId));
    }

    @Test
    void itemOffShelfOrPriceChangedAfterProposalRejectsWithoutWriting() throws Exception {
        Actor seller = registerAndLogin("d16cs_", "改状态卖家");
        Actor buyer = registerAndLogin("d16cb_", "改状态买家");
        long offShelfItem = createItem(seller.token, "下架提案 " + shortId(), new BigDecimal("31.00"));
        String offShelfAction = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), offShelfItem);
        mockMvc.perform(patch("/api/items/{id}/status", offShelfItem)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + seller.token)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isOk());
        mockMvc.perform(confirmProposal(offShelfAction, "confirm-offshelf-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40913));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", offShelfItem));
        assertEquals("FAILED", jdbcTemplate.queryForObject(
                "SELECT status FROM reservation_proposal WHERE action_id = ?", String.class, offShelfAction));

        long repricedItem = createItem(seller.token, "改价提案 " + shortId(), new BigDecimal("50.00"));
        String repricedAction = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), repricedItem);
        jdbcTemplate.update("UPDATE item SET price = ? WHERE id = ?", new BigDecimal("59.00"), repricedItem);
        mockMvc.perform(confirmProposal(repricedAction, "confirm-repriced-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40914));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", repricedItem));
        Map<String, Object> proposal = jdbcTemplate.queryForMap(
                "SELECT status, failure_code FROM reservation_proposal WHERE action_id = ?", repricedAction);
        assertEquals("FAILED", proposal.get("status"));
        assertEquals("PRICE_CHANGED", proposal.get("failure_code"));
    }

    @Test
    void cancelIsIdempotentAndAfterwardsConfirmCannotWrite() throws Exception {
        Actor seller = registerAndLogin("d16xs_", "取消提案卖家");
        Actor buyer = registerAndLogin("d16xb_", "取消提案买家");
        long itemId = createItem(seller.token, "取消提案 " + shortId(), new BigDecimal("25.00"));
        String actionId = createProposalAndGetId(buyer.token, "d16-conv-" + shortId(), itemId);
        String cancelRequestId = "cancel-" + shortId();
        MvcResult first = mockMvc.perform(cancelProposal(actionId, cancelRequestId, buyer.token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value("cancelled"))
                .andReturn();
        String firstBody = first.getResponse().getContentAsString();
        MvcResult replay = mockMvc.perform(cancelProposal(actionId, cancelRequestId, buyer.token))
                .andExpect(status().isOk()).andReturn();
        assertEquals(firstBody, replay.getResponse().getContentAsString());
        mockMvc.perform(confirmProposal(actionId, "confirm-after-cancel-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40912));
        mockMvc.perform(cancelProposal(actionId, "cancel-another-" + shortId(), buyer.token))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.code").value(40912));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals(1, jdbcTemplate.queryForObject("SELECT status FROM item WHERE id = ?", Integer.class, itemId));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'cancelled'", actionId));
    }

    @Test
    void confirmRechecksConversationOwnershipAndWritesNothingWhenItFails() throws Exception {
        Actor seller = registerAndLogin("d16ws_", "复查会话卖家");
        Actor buyer = registerAndLogin("d16wb_", "复查会话买家");
        long itemId = createItem(seller.token, "会话复查 " + shortId(), new BigDecimal("14.00"));
        String conversationId = "d16-conv-" + shortId();
        String actionId = createProposalAndGetId(buyer.token, conversationId, itemId);
        when(ownershipService.isOwnedBy(buyer.id, conversationId)).thenReturn(false);

        mockMvc.perform(confirmProposal(actionId, "confirm-no-conversation-" + shortId(), buyer.token))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
        assertEquals(0L, count("SELECT COUNT(*) FROM trade_order WHERE item_id = ?", itemId));
        assertEquals("PENDING", jdbcTemplate.queryForObject(
                "SELECT status FROM reservation_proposal WHERE action_id = ?", String.class, actionId));
        assertEquals(1L, count("SELECT COUNT(*) FROM reservation_action_audit WHERE action_id = ? AND result = 'confirm_rejected_conversation'", actionId));
    }

    private MockHttpServletRequestBuilder createProposal(
            String token, String conversationId, long itemId, String requestId) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("conversationId", conversationId);
        body.put("itemId", itemId);
        body.put("requestId", requestId);
        return post("/api/reservation-proposals")
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(body));
    }

    private String createProposalAndGetId(String token, String conversationId, long itemId) throws Exception {
        MvcResult result = mockMvc.perform(createProposal(token, conversationId, itemId, "create-" + shortId()))
                .andExpect(status().isCreated()).andReturn();
        return readJson(result).path("data").path("actionId").asText();
    }

    private MockHttpServletRequestBuilder confirmProposal(String actionId, String requestId, String token) throws Exception {
        MockHttpServletRequestBuilder builder = post("/api/reservation-proposals/{id}/confirm", actionId)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("requestId", requestId)));
        if (token != null) builder.header(HttpHeaders.AUTHORIZATION, "Bearer " + token);
        return builder;
    }

    private MockHttpServletRequestBuilder cancelProposal(String actionId, String requestId, String token) throws Exception {
        return post("/api/reservation-proposals/{id}/cancel", actionId)
                .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                .contentType(MediaType.APPLICATION_JSON)
                .content(objectMapper.writeValueAsString(Map.of("requestId", requestId)));
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }

    private long count(String sql, Object... args) {
        Number result = jdbcTemplate.queryForObject(sql, Number.class, args);
        return result == null ? 0L : result.longValue();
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
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "Day 16 预约提案集成测试");
        body.put("price", price);
        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated()).andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private String shortId() {
        return UUID.randomUUID().toString().replace("-", "").substring(0, 8);
    }

    private record Actor(long id, String token) {
    }
}

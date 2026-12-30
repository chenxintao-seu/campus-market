package com.campusmarket.backend;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** 单独上下文：关闭 feature flag 后，创建入口直接 403，不会生成提案或订单。 */
@SpringBootTest(properties = "campus.reservation.write-enabled=false")
@AutoConfigureMockMvc
@Transactional
class ReservationProposalFeatureFlagIntegrationTest {

    @Autowired private MockMvc mockMvc;
    @Autowired private ObjectMapper objectMapper;
    @Autowired private JdbcTemplate jdbcTemplate;

    @Test
    void writeDisabledReturns403AndWritesNothing() throws Exception {
        String password = "Day16Flag#2026";
        String username = "d16flag_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
        mockMvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "username", username, "password", password, "nickname", "开关测试"))))
                .andExpect(status().isCreated());
        MvcResult login = mockMvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("username", username, "password", password))))
                .andExpect(status().isOk()).andReturn();
        JsonNode data = objectMapper.readTree(login.getResponse().getContentAsByteArray()).path("data");
        long buyerId = data.path("user").path("id").asLong();
        String buyerToken = data.path("token").asText();

        Map<String, Object> item = new LinkedHashMap<>();
        item.put("categoryId", 1); item.put("title", "开关测试商品"); item.put("description", "Day16 flag");
        item.put("price", new BigDecimal("10.00"));
        MvcResult createdItem = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken)
                        .contentType(MediaType.APPLICATION_JSON).content(objectMapper.writeValueAsString(item)))
                .andExpect(status().isCreated()).andReturn();
        long itemId = objectMapper.readTree(createdItem.getResponse().getContentAsByteArray()).at("/data/id").asLong();

        Map<String, Object> proposal = new LinkedHashMap<>();
        proposal.put("conversationId", "flag-conversation"); proposal.put("itemId", itemId);
        proposal.put("requestId", "flag-request-1");
        mockMvc.perform(post("/api/reservation-proposals")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + buyerToken)
                        .contentType(MediaType.APPLICATION_JSON).content(objectMapper.writeValueAsString(proposal)))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40303));
        assertEquals(0L, jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM reservation_proposal WHERE user_id = ?", Long.class, buyerId));
        assertEquals(0L, jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM trade_order WHERE item_id = ?", Long.class, itemId));
    }
}

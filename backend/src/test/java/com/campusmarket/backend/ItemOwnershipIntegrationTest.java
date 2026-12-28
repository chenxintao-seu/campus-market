package com.campusmarket.backend;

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
class ItemOwnershipIntegrationTest {

    private static final String PASSWORD = "Day5Test#2026";

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void anonymousWritesAreRejectedButReadsStayPublic() throws Exception {
        String itemJson = objectMapper.writeValueAsString(itemBody(null, "匿名发布"));

        mockMvc.perform(post("/api/items")
                        .contentType(MediaType.APPLICATION_JSON).content(itemJson))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        mockMvc.perform(put("/api/items/1")
                        .contentType(MediaType.APPLICATION_JSON).content(itemJson))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        mockMvc.perform(patch("/api/items/1/status")
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        mockMvc.perform(delete("/api/items/1"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        mockMvc.perform(get("/api/items")).andExpect(status().isOk());
    }

    @Test
    void sellerIdComesFromTokenAndOtherUserCannotOperate() throws Exception {
        JsonNode seller = registerAndLogin("t5s_");
        JsonNode other = registerAndLogin("t5o_");
        String sellerToken = seller.path("token").asText();
        String otherToken = other.path("token").asText();
        long sellerId = seller.path("user").path("id").asLong();
        long otherId = other.path("user").path("id").asLong();

        String title = "Day5 所有权 " + UUID.randomUUID().toString().substring(0, 8);
        Map<String, Object> publish = itemBody(otherId, title); // 伪造另一个卖家
        publish.put("description", "原始描述");

        MvcResult created = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(publish)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();

        JsonNode createdJson = readJson(created);
        assertEquals(sellerId, createdJson.at("/data/sellerId").asLong());
        assertEquals(1, createdJson.at("/data/status").asInt());
        long itemId = createdJson.at("/data/id").asLong();

        mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.title").value(title));

        Map<String, Object> edit = itemBody(null, "越权修改后的标题");
        edit.put("description", "越权修改");
        String editJson = objectMapper.writeValueAsString(edit);

        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + otherToken)
                        .contentType(MediaType.APPLICATION_JSON).content(editJson))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));

        mockMvc.perform(patch("/api/items/{id}/status", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + otherToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));

        mockMvc.perform(delete("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + otherToken))
                .andExpect(status().isForbidden())
                .andExpect(jsonPath("$.code").value(40301));

        mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.title").value(title))
                .andExpect(jsonPath("$.data.description").value("原始描述"))
                .andExpect(jsonPath("$.data.status").value(1));

        edit.put("title", "卖家修改后的标题");
        edit.put("description", "卖家修改后的描述");
        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(edit)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.title").value("卖家修改后的标题"))
                .andExpect(jsonPath("$.data.status").value(1));

        mockMvc.perform(patch("/api/items/{id}/status", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":3}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(3))
                .andExpect(jsonPath("$.data.description").value("卖家修改后的描述"));

        mockMvc.perform(patch("/api/items/{id}/status", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":1}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.status").value(1));

        mockMvc.perform(patch("/api/items/{id}/status", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken)
                        .contentType(MediaType.APPLICATION_JSON).content("{\"status\":4}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        mockMvc.perform(delete("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + sellerToken))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0));

        mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.code").value(40401));
    }

    private JsonNode registerAndLogin(String prefix) throws Exception {
        String username = prefix + UUID.randomUUID().toString()
                .replace("-", "").substring(0, 8);
        String registerJson = objectMapper.writeValueAsString(Map.of(
                "username", username, "password", PASSWORD, "nickname", "Day5 Tester"));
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

    private Map<String, Object> itemBody(Long sellerId, String title) {
        Map<String, Object> body = new LinkedHashMap<>();
        if (sellerId != null) {
            body.put("sellerId", sellerId);
        }
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "集成测试描述");
        body.put("price", new BigDecimal("88.80"));
        return body;
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }
}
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
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
class ItemQueryIntegrationTest {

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
    void categoriesArePublicAndOrdered() throws Exception {
        MvcResult result = mockMvc.perform(get("/api/categories"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();

        JsonNode list = readJson(result).path("data");
        assertEquals(4, list.size());
        assertEquals(1, list.get(0).path("id").asInt());
        assertEquals("教材", list.get(0).path("name").asText());
        assertEquals("数码", list.get(1).path("name").asText());
        assertEquals("运动", list.get(2).path("name").asText());
        assertEquals("生活用品", list.get(3).path("name").asText());
    }

    @Test
    void listCombinesFiltersSortsAndPaginates() throws Exception {
        String token = registerAndLogin("t5q_", "查询测试卖家").path("token").asText();
        String keyword = "Q" + UUID.randomUUID().toString().replace("-", "");

        long a = createItem(token, 1, "检索甲 " + keyword, "普通描述", "10.00");
        long b = createItem(token, 2, "检索乙 " + keyword, "普通描述", "20.00");
        long c = createItem(token, 2, "检索丙 " + keyword, "普通描述", "30.00");
        long d = createItem(token, 1, "与关键词无关的标题", "描述含有 " + keyword, "40.00");

        JsonNode asc = getPage("keyword", keyword, "sort", "priceAsc");
        assertEquals(4, asc.path("total").asInt());
        assertEquals(List.of(a, b, c, d), recordIds(asc));

        JsonNode latest = getPage("keyword", keyword);
        assertEquals(List.of(d, c, b, a), recordIds(latest));

        JsonNode desc = getPage("keyword", keyword, "sort", "priceDesc");
        assertEquals(List.of(d, c, b, a), recordIds(desc));

        // categoryId=1 只留下 A、D，说明 AND 没有把其他分类放进来。
        JsonNode categoryAndKeyword = getPage("keyword", keyword, "categoryId", "1");
        assertEquals(2, categoryAndKeyword.path("total").asInt());
        assertEquals(Set.of(a, d), Set.copyOf(recordIds(categoryAndKeyword)));

        // 分类、关键词、价格上下界同时生效，只剩 B。
        JsonNode ranged = getPage("keyword", keyword, "categoryId", "2",
                "minPrice", "15", "maxPrice", "25");
        assertEquals(1, ranged.path("total").asInt());
        assertEquals(List.of(b), recordIds(ranged));

        JsonNode firstPage = getPage("keyword", keyword, "sort", "priceAsc",
                "current", "1", "size", "2");
        assertEquals(2, firstPage.path("pages").asInt());
        assertEquals(List.of(a, b), recordIds(firstPage));

        JsonNode secondPage = getPage("keyword", keyword, "sort", "priceAsc",
                "current", "2", "size", "2");
        assertEquals(List.of(c, d), recordIds(secondPage));
    }

    @Test
    void invalidSortOrPriceRangeIsRejected() throws Exception {
        mockMvc.perform(get("/api/items").param("sort", "hot"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        mockMvc.perform(get("/api/items").param("minPrice", "50").param("maxPrice", "10"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        mockMvc.perform(get("/api/items").param("minPrice", "-1"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));
    }

    @Test
    void detailContainsOnlyPublicSellerInfo() throws Exception {
        JsonNode session = registerAndLogin("t5q_", "公开昵称");
        String token = session.path("token").asText();
        long sellerId = session.path("user").path("id").asLong();
        long itemId = createItem(token, 1, "详情公开信息测试 " + UUID.randomUUID(),
                "详情描述", "12.00");

        MvcResult result = mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(status().isOk())
                .andReturn();

        JsonNode data = readJson(result).path("data");
        assertEquals(itemId, data.path("id").asLong());
        assertEquals(sellerId, data.path("sellerId").asLong());
        assertEquals(sellerId, data.at("/seller/id").asLong());
        assertEquals("公开昵称", data.at("/seller/nickname").asText());
        assertEquals(2, data.path("seller").size());

        assertFalse(data.path("seller").has("passwordHash"));
        assertFalse(data.path("seller").has("phone"));
        assertFalse(data.path("seller").has("username"));
        assertFalse(data.has("passwordHash"));
        assertFalse(data.has("phone"));
    }

    private JsonNode getPage(String... pairs) throws Exception {
        MockHttpServletRequestBuilder request = get("/api/items");
        for (int i = 0; i < pairs.length; i += 2) {
            request.param(pairs[i], pairs[i + 1]);
        }
        MvcResult result = mockMvc.perform(request)
                .andExpect(status().isOk())
                .andReturn();
        return readJson(result).path("data");
    }

    private List<Long> recordIds(JsonNode pageData) {
        List<Long> ids = new ArrayList<>();
        pageData.path("records").forEach(record -> ids.add(record.path("id").asLong()));
        return ids;
    }

    private long createItem(String token, long categoryId, String title,
                            String description, String price) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", categoryId);
        body.put("title", title);
        body.put("description", description);
        body.put("price", new BigDecimal(price));

        MvcResult result = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn();
        return readJson(result).at("/data/id").asLong();
    }

    private JsonNode registerAndLogin(String prefix, String nickname) throws Exception {
        String username = prefix + UUID.randomUUID().toString()
                .replace("-", "").substring(0, 8);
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

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }
}
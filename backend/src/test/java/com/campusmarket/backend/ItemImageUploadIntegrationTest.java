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
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@Transactional
@TestPropertySource(properties = "campus.upload.image-dir=target/test-uploads")
class ItemImageUploadIntegrationTest {

    private static final String PASSWORD = "Day5Test#2026";
    private static final long MAX_IMAGE_BYTES = 5L * 1024 * 1024;
    private static final byte[] PNG_BYTES = Base64.getDecoder().decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=");

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @AfterEach
    void clearThreadLocal() {
        CurrentUserContext.clear();
    }

    @Test
    void uploadRequiresTokenAndUsesContentNotOriginalName() throws Exception {
        MockMultipartFile png = new MockMultipartFile(
                "file", "not-an-image.exe", "application/octet-stream", PNG_BYTES);

        mockMvc.perform(multipart("/api/items/images").file(png))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.code").value(40100));

        String token = registerAndLogin("t5i_").path("token").asText();
        MvcResult uploadResult = mockMvc.perform(multipart("/api/items/images")
                        .file(png)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();

        String imageUrl = readJson(uploadResult).at("/data/imageUrl").asText();
        assertTrue(imageUrl.matches("/uploads/items/[0-9a-f-]{36}\\.png"), imageUrl);
        assertFalse(imageUrl.contains("not-an-image"));

        // 图片读取是公开的：这里故意不带 token。
        mockMvc.perform(get(imageUrl))
                .andExpect(status().isOk())
                .andExpect(content().contentType(MediaType.IMAGE_PNG));
    }

    @Test
    void fakeImageAndOversizedUploadAreRejected() throws Exception {
        String token = registerAndLogin("t5i_").path("token").asText();
        MockMultipartFile fake = new MockMultipartFile(
                "file", "photo.jpg", "image/jpeg",
                "this is not an image".getBytes(StandardCharsets.UTF_8));

        mockMvc.perform(multipart("/api/items/images")
                        .file(fake)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        MockMultipartFile tooLarge = new MockMultipartFile(
                "file", "too-large.png", "image/png",
                new byte[(int) MAX_IMAGE_BYTES + 1]);

        mockMvc.perform(multipart("/api/items/images")
                        .file(tooLarge)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));
    }

    @Test
    void imageCanBeAttachedReplacedAndKeptWhenEditOmitsIt() throws Exception {
        String token = registerAndLogin("t5i_").path("token").asText();
        String firstImage = upload(token, "first.png");

        Map<String, Object> body = itemBody("图片链路 " + UUID.randomUUID());
        body.put("imageUrl", firstImage);
        MvcResult created = mockMvc.perform(post("/api/items")
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isCreated())
                .andReturn();

        JsonNode createdJson = readJson(created);
        assertEquals(firstImage, createdJson.at("/data/imageUrl").asText());
        long itemId = createdJson.at("/data/id").asLong();

        // 编辑请求不带 imageUrl：旧图保留。
        Map<String, Object> edit = itemBody("只改标题，不传 imageUrl");
        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(edit)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.imageUrl").value(firstImage));

        // 重新上传后，可以把商品主图替换为新的随机文件名。
        String secondImage = upload(token, "second.png");
        assertNotEquals(firstImage, secondImage);
        edit.put("title", "换成第二张图");
        edit.put("imageUrl", secondImage);
        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(edit)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.imageUrl").value(secondImage));

        // 不接受外部 URL；失败的修改不能覆盖原图。
        edit.put("imageUrl", "https://example.invalid/attack.png");
        mockMvc.perform(put("/api/items/{id}", itemId)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(edit)))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.code").value(40001));

        mockMvc.perform(get("/api/items/{id}", itemId))
                .andExpect(jsonPath("$.data.imageUrl").value(secondImage));
    }

    private String upload(String token, String filename) throws Exception {
        MockMultipartFile file = new MockMultipartFile(
                "file", filename, MediaType.IMAGE_PNG_VALUE, PNG_BYTES);
        MvcResult result = mockMvc.perform(multipart("/api/items/images")
                        .file(file)
                        .header(HttpHeaders.AUTHORIZATION, "Bearer " + token))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.code").value(0))
                .andReturn();
        return readJson(result).at("/data/imageUrl").asText();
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

    private Map<String, Object> itemBody(String title) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("categoryId", 1);
        body.put("title", title);
        body.put("description", "图片集成测试描述");
        body.put("price", new BigDecimal("88.80"));
        return body;
    }

    private JsonNode readJson(MvcResult result) throws Exception {
        return objectMapper.readTree(result.getResponse().getContentAsByteArray());
    }
}
package com.campusmarket.backend.service;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Map;
import java.util.function.Supplier;

/**
 * Day 15：只在 Spring Boot 已由 AdminInterceptor 查库确认管理员后，才用内部令牌
 * 访问 agent-service 的知识库管理接口。浏览器 JWT 不转发给 FastAPI。
 */
@Service
public class AdminKnowledgeService {

    private final RestClient restClient;
    private final ObjectMapper objectMapper;
    private final boolean hasInternalToken;

    public AdminKnowledgeService(
            RestClient.Builder builder,
            ObjectMapper objectMapper,
            @Value("${campus.knowledge.admin-base-url:http://127.0.0.1:8000}") String baseUrl,
            @Value("${campus.knowledge.internal-token:}") String internalToken) {
        SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
        requestFactory.setConnectTimeout(Duration.ofSeconds(3));
        requestFactory.setReadTimeout(Duration.ofSeconds(30));
        RestClient.Builder configured = builder.baseUrl(baseUrl).requestFactory(requestFactory);
        this.hasInternalToken = internalToken != null && !internalToken.isBlank();
        if (this.hasInternalToken) {
            configured = configured.defaultHeader("X-Agent-Internal-Token", internalToken);
        }
        this.restClient = configured.build();
        this.objectMapper = objectMapper;
    }

    public JsonNode listDocuments() {
        return call(() -> restClient.get()
                .uri("/internal/admin/knowledge/documents")
                .retrieve().body(JsonNode.class));
    }

    public JsonNode getDocument(String docId) {
        return call(() -> restClient.get()
                .uri("/internal/admin/knowledge/documents/{docId}", docId)
                .retrieve().body(JsonNode.class));
    }

    public JsonNode createDocument(String filename, String content) {
        return call(() -> restClient.post()
                .uri("/internal/admin/knowledge/documents")
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("filename", filename, "content", content))
                .retrieve().body(JsonNode.class));
    }

    public JsonNode updateDocument(String docId, String content) {
        return call(() -> restClient.put()
                .uri("/internal/admin/knowledge/documents/{docId}", docId)
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of("content", content))
                .retrieve().body(JsonNode.class));
    }

    public JsonNode createRebuild() {
        return call(() -> restClient.post()
                .uri("/internal/admin/knowledge/rebuilds")
                .contentType(MediaType.APPLICATION_JSON)
                .body(Map.of())
                .retrieve().body(JsonNode.class));
    }

    public JsonNode getRebuild(String taskId) {
        return call(() -> restClient.get()
                .uri("/internal/admin/knowledge/rebuilds/{taskId}", taskId)
                .retrieve().body(JsonNode.class));
    }

    private <T> T call(Supplier<T> request) {
        if (!hasInternalToken) {
            throw new BusinessException(ErrorCode.KNOWLEDGE_SERVICE_UNAVAILABLE,
                    "知识库管理内部凭据未配置，请按 README 配置本地环境");
        }
        try {
            return request.get();
        } catch (RestClientResponseException ex) {
            throw translate(ex);
        } catch (ResourceAccessException ex) {
            throw new BusinessException(ErrorCode.KNOWLEDGE_SERVICE_UNAVAILABLE,
                    "连不上知识库管理服务，请确认 agent-service 已启动");
        } catch (RestClientException ex) {
            throw new BusinessException(ErrorCode.KNOWLEDGE_SERVICE_UNAVAILABLE);
        }
    }

    private BusinessException translate(RestClientResponseException ex) {
        int status = ex.getStatusCode().value();
        if (status == 401 || status == 403) {
            return new BusinessException(ErrorCode.KNOWLEDGE_SERVICE_UNAVAILABLE,
                    "知识库管理内部凭据无效，请检查本地配置");
        }
        String detail = readDetail(ex);
        if (status == 404) {
            return new BusinessException(ErrorCode.RESOURCE_NOT_FOUND, detail);
        }
        if (status == 409) {
            return new BusinessException(ErrorCode.STATE_CONFLICT, detail);
        }
        if (status == 413) {
            return new BusinessException(ErrorCode.KNOWLEDGE_TOO_LARGE, detail);
        }
        if (status == 422) {
            return new BusinessException(ErrorCode.KNOWLEDGE_INVALID_REQUEST, detail);
        }
        if (status == 400) {
            return new BusinessException(ErrorCode.INVALID_PARAM, detail);
        }
        return new BusinessException(ErrorCode.KNOWLEDGE_SERVICE_UNAVAILABLE);
    }

    private String readDetail(RestClientResponseException ex) {
        try {
            JsonNode body = objectMapper.readTree(ex.getResponseBodyAsString(StandardCharsets.UTF_8));
            JsonNode detail = body == null ? null : body.get("detail");
            if (detail != null && detail.isTextual() && !detail.asText().isBlank()) {
                return detail.asText();
            }
        } catch (Exception ignored) {
            // 上游错误体不是 JSON 时只返回通用错误，不把 HTML 或堆栈回传给浏览器。
        }
        return ErrorCode.KNOWLEDGE_INVALID_REQUEST.getMessage();
    }
}

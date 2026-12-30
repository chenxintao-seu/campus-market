package com.campusmarket.backend.service;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

import java.time.Duration;

/**
 * Day 16：Spring 向 agent-service 的“只读会话归属”内部接口再确认一次。
 * 使用与 Day 15 知识库代理相同的本地内部令牌（不是浏览器 JWT）；不转发用户 JWT。
 * 返回 false 与查询失败严格区分：false 是 404，网络/凭据错误是 503。
 */
@Service
public class AgentConversationOwnershipService {

    private final RestClient restClient;
    private final boolean hasInternalToken;

    public AgentConversationOwnershipService(
            RestClient.Builder builder,
            @Value("${campus.knowledge.admin-base-url:http://127.0.0.1:8000}") String baseUrl,
            @Value("${campus.knowledge.internal-token:}") String internalToken) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(3));
        factory.setReadTimeout(Duration.ofSeconds(5));
        RestClient.Builder configured = builder.baseUrl(baseUrl).requestFactory(factory);
        this.hasInternalToken = internalToken != null && !internalToken.isBlank();
        if (this.hasInternalToken) {
            configured = configured.defaultHeader("X-Agent-Internal-Token", internalToken);
        }
        this.restClient = configured.build();
    }

    public boolean isOwnedBy(Long userId, String conversationId) {
        if (!hasInternalToken) {
            throw unavailable("会话校验内部凭据未配置，请按 README 配置本地环境");
        }
        try {
            JsonNode body = restClient.get()
                    .uri(uri -> uri.path("/internal/conversations/{conversationId}/ownership")
                            .queryParam("user_id", userId)
                            .build(conversationId))
                    .retrieve()
                    .body(JsonNode.class);
            JsonNode owned = body == null ? null : body.get("owned");
            if (owned == null || !owned.isBoolean()) {
                throw unavailable("交易助手会话校验返回格式异常");
            }
            return owned.asBoolean();
        } catch (RestClientResponseException ex) {
            throw unavailable("交易助手会话校验服务暂不可用");
        } catch (ResourceAccessException ex) {
            throw unavailable("连不上交易助手会话校验服务，请确认 agent-service 已启动");
        } catch (RestClientException ex) {
            throw unavailable("交易助手会话校验服务暂不可用");
        }
    }

    private BusinessException unavailable(String message) {
        return new BusinessException(ErrorCode.AGENT_SESSION_SERVICE_UNAVAILABLE, message);
    }
}

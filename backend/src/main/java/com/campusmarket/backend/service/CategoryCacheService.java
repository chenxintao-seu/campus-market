package com.campusmarket.backend.service;

import com.campusmarket.backend.config.CategoryCacheProperties;
import com.campusmarket.backend.dto.CategoryResponse;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.function.Supplier;

/**
 * cache-aside：先读 Redis；miss 或 Redis 不可用时由 loader 回查 MySQL，再把结果写回 Redis。
 */
@Service
public class CategoryCacheService {

    private static final Logger log = LoggerFactory.getLogger(CategoryCacheService.class);
    private static final TypeReference<List<CategoryResponse>> CATEGORY_LIST = new TypeReference<>() {};

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final CategoryCacheProperties properties;

    public CategoryCacheService(StringRedisTemplate redis,
                                ObjectMapper objectMapper,
                                CategoryCacheProperties properties) {
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.properties = properties;
    }

    public List<CategoryResponse> getOrLoad(Supplier<List<CategoryResponse>> mysqlLoader) {
        String key = properties.getKey();

        try {
            String cached = redis.opsForValue().get(key);
            if (cached == null) {
                log.info("category-cache MISS key={} source=mysql", key);
            } else {
                try {
                    List<CategoryResponse> categories = objectMapper.readValue(cached, CATEGORY_LIST);
                    if (categories == null) {
                        log.warn("category-cache INVALID_PAYLOAD key={} action=reload-from-mysql", key);
                    } else {
                        log.info("category-cache HIT key={}", key);
                        return categories;
                    }
                } catch (JsonProcessingException ex) {
                    log.warn("category-cache INVALID_PAYLOAD key={} action=reload-from-mysql", key);
                }
            }
        } catch (RuntimeException ex) {
            log.warn("category-cache UNAVAILABLE key={} action=fallback-mysql error={}",
                    key, ex.getClass().getSimpleName());
        }

        // MySQL 自身的异常不能吞掉：Redis 回退只是换数据来源，不是把数据库错误也藏起来。
        List<CategoryResponse> fresh = mysqlLoader.get();

        try {
            redis.opsForValue().set(key, objectMapper.writeValueAsString(fresh), properties.getTtl());
            log.info("category-cache FILL key={} ttlSeconds={}", key, properties.getTtl().toSeconds());
        } catch (JsonProcessingException ex) {
            log.warn("category-cache SERIALIZE_FAILED key={} action=return-mysql", key);
        } catch (RuntimeException ex) {
            log.warn("category-cache FILL_FAILED key={} action=return-mysql error={}",
                    key, ex.getClass().getSimpleName());
        }

        return fresh;
    }
}

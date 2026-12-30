package com.campusmarket.backend.config;

import jakarta.annotation.PostConstruct;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

import java.time.Duration;

/**
 * 分类缓存配置：Key 和 TTL 都来自 application.properties，不在业务逻辑里写死。
 */
@Component
@ConfigurationProperties(prefix = "campus.cache.categories")
public class CategoryCacheProperties {

    private String key;
    private Duration ttl;

    public String getKey() {
        return key;
    }

    public void setKey(String key) {
        this.key = key;
    }

    public Duration getTtl() {
        return ttl;
    }

    public void setTtl(Duration ttl) {
        this.ttl = ttl;
    }

    @PostConstruct
    void validate() {
        if (key == null || key.isBlank()) {
            throw new IllegalArgumentException("campus.cache.categories.key 不能为空");
        }
        if (ttl == null || ttl.isZero() || ttl.isNegative()) {
            throw new IllegalArgumentException("campus.cache.categories.ttl 必须大于 0");
        }
    }
}

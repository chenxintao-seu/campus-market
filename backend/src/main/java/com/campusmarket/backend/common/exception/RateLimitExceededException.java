package com.campusmarket.backend.common.exception;

import com.campusmarket.backend.common.ErrorCode;

/**
 * 429 业务异常：额外携带秒级的 Retry-After。
 */
public class RateLimitExceededException extends BusinessException {

    private final long retryAfterSeconds;

    public RateLimitExceededException(long retryAfterSeconds) {
        super(ErrorCode.TOO_MANY_REQUESTS, "登录尝试过于频繁，请稍后重试");
        this.retryAfterSeconds = Math.max(1L, retryAfterSeconds);
    }

    public long getRetryAfterSeconds() {
        return retryAfterSeconds;
    }
}

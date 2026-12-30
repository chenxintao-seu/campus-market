package com.campusmarket.backend.common;

import org.springframework.http.HttpStatus;

public enum ErrorCode {

    SUCCESS(0, "成功", HttpStatus.OK),
    INVALID_PARAM(40001, "请求参数校验失败", HttpStatus.BAD_REQUEST),
    RESOURCE_NOT_FOUND(40401, "资源不存在", HttpStatus.NOT_FOUND),
    USERNAME_ALREADY_EXISTS(40901, "用户名已存在", HttpStatus.CONFLICT),
    STATE_CONFLICT(40902, "当前状态不允许该操作，请刷新后重试", HttpStatus.CONFLICT),
    INVALID_CREDENTIALS(40101, "用户名或密码错误", HttpStatus.UNAUTHORIZED),
    TOO_MANY_REQUESTS(42901, "请求过于频繁，请稍后重试", HttpStatus.TOO_MANY_REQUESTS),
    UNAUTHORIZED(40100, "未登录或登录已过期", HttpStatus.UNAUTHORIZED),
    FORBIDDEN(40301, "无权操作该商品", HttpStatus.FORBIDDEN),
    ADMIN_REQUIRED(40302, "需要管理员权限", HttpStatus.FORBIDDEN),
    RESERVATION_WRITE_DISABLED(40303, "预约写功能已关闭", HttpStatus.FORBIDDEN),
    METHOD_NOT_ALLOWED(40501, "请求方法不支持", HttpStatus.METHOD_NOT_ALLOWED),
    KNOWLEDGE_TOO_LARGE(41301, "知识库文档过大", HttpStatus.PAYLOAD_TOO_LARGE),
    UNSUPPORTED_MEDIA_TYPE(41501, "Content-Type 不支持，请使用 application/json", HttpStatus.UNSUPPORTED_MEDIA_TYPE),
    KNOWLEDGE_INVALID_REQUEST(42202, "知识库文档校验失败", HttpStatus.UNPROCESSABLE_ENTITY),
    KNOWLEDGE_SERVICE_UNAVAILABLE(50301, "知识库管理服务暂时不可用", HttpStatus.SERVICE_UNAVAILABLE),
    AGENT_SESSION_SERVICE_UNAVAILABLE(50302, "交易助手会话服务暂时不可用", HttpStatus.SERVICE_UNAVAILABLE),
    RESERVATION_PROPOSAL_EXPIRED(40911, "预约提案已过期，请重新发起", HttpStatus.CONFLICT),
    RESERVATION_PROPOSAL_NOT_PENDING(40912, "预约提案已处理，请重新发起", HttpStatus.CONFLICT),
    RESERVATION_PROPOSAL_ITEM_UNAVAILABLE(40913, "商品已不在售或已被预约，请刷新后重试", HttpStatus.CONFLICT),
    RESERVATION_PROPOSAL_PRICE_CHANGED(40914, "商品价格已变化，请重新发起预约提案", HttpStatus.CONFLICT),
    RESERVATION_PROPOSAL_CHANGED(40915, "商品信息已变化，请重新发起预约提案", HttpStatus.CONFLICT),
    RESERVATION_PROPOSAL_IDEMPOTENCY_MISMATCH(40916, "同一 request_id 已用于不同的预约操作，请重新发起", HttpStatus.CONFLICT),
    INTERNAL_ERROR(50000, "系统内部错误，请稍后重试", HttpStatus.INTERNAL_SERVER_ERROR);


    private final int code;
    private final String message;
    private final HttpStatus httpStatus;

    ErrorCode(int code, String message, HttpStatus httpStatus) {
        this.code = code;
        this.message = message;
        this.httpStatus = httpStatus;
    }

    public int getCode() {
        return code;
    }

    public String getMessage() {
        return message;
    }

    public HttpStatus getHttpStatus() {
        return httpStatus;
    }
}

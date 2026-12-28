package com.campusmarket.backend.common;

public enum TradeOrderStatus {
    PENDING(0, "待确认"),
    LEGACY_PENDING_DELIVERY(1, "待交付（历史）"),
    COMPLETED(2, "已完成"),
    CANCELLED(3, "已取消");

    private final int code;
    private final String label;

    TradeOrderStatus(int code, String label) {
        this.code = code;
        this.label = label;
    }

    public int getCode() {
        return code;
    }

    public String getLabel() {
        return label;
    }

    public static TradeOrderStatus fromCode(Integer code) {
        if (code != null) {
            for (TradeOrderStatus status : values()) {
                if (status.code == code) {
                    return status;
                }
            }
        }
        throw new IllegalArgumentException("未知订单状态: " + code);
    }
}

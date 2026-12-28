package com.campusmarket.backend.common;

public enum ItemStatus {
    ON_SALE(1, "在售"),
    SOLD(2, "已售出"),
    OFF_SHELF(3, "已下架"),
    RESERVED(4, "已预约");

    private final int code;
    private final String label;

    ItemStatus(int code, String label) {
        this.code = code;
        this.label = label;
    }

    public int getCode() {
        return code;
    }

    public String getLabel() {
        return label;
    }

    public static ItemStatus fromCode(Integer code) {
        if (code != null) {
            for (ItemStatus status : values()) {
                if (status.code == code) {
                    return status;
                }
            }
        }
        throw new IllegalArgumentException("未知商品状态: " + code);
    }
}

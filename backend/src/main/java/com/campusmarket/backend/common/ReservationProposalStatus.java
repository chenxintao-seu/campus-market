package com.campusmarket.backend.common;

import java.util.Locale;

/** 待确认预约提案的状态；只有 PENDING 可以在确认后写原预约业务表。 */
public enum ReservationProposalStatus {
    PENDING,
    CONFIRMED,
    CANCELLED,
    EXPIRED,
    FAILED;

    public String wireName() {
        return name().toLowerCase(Locale.ROOT);
    }
}

package com.campusmarket.backend.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.campusmarket.backend.entity.TradeOrder;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Update;

@Mapper
public interface TradeOrderMapper extends BaseMapper<TradeOrder> {

    // 只有该订单的买家、且状态还是 PENDING 时，才能改成 CANCELLED。
    @Update("""
            UPDATE trade_order
               SET status = #{cancelledStatus}
             WHERE id = #{orderId}
               AND buyer_id = #{buyerId}
               AND status = #{pendingStatus}
            """)
    int cancelIfPending(@Param("orderId") Long orderId,
                        @Param("buyerId") Long buyerId,
                        @Param("pendingStatus") int pendingStatus,
                        @Param("cancelledStatus") int cancelledStatus);

    // 只有该订单的卖家、且状态还是 PENDING 时，才能改成 COMPLETED。
    @Update("""
            UPDATE trade_order
               SET status = #{completedStatus}
             WHERE id = #{orderId}
               AND seller_id = #{sellerId}
               AND status = #{pendingStatus}
            """)
    int confirmIfPending(@Param("orderId") Long orderId,
                         @Param("sellerId") Long sellerId,
                         @Param("pendingStatus") int pendingStatus,
                         @Param("completedStatus") int completedStatus);
}

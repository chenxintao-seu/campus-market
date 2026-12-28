package com.campusmarket.backend.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.campusmarket.backend.entity.Item;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Update;

@Mapper
public interface ItemMapper extends BaseMapper<Item> {

    // 预约的第一道闸门：判断和改状态在同一条 UPDATE，并检查影响行数。
    @Update("""
            UPDATE item
               SET status = #{reservedStatus}
             WHERE id = #{itemId}
               AND status = #{onSaleStatus}
               AND deleted = 0
               AND seller_id <> #{buyerId}
            """)
    int reserveIfOnSale(@Param("itemId") Long itemId,
                        @Param("buyerId") Long buyerId,
                        @Param("onSaleStatus") int onSaleStatus,
                        @Param("reservedStatus") int reservedStatus);

    // 买家取消预约时恢复在售；只有仍处于已预约且未删除的商品才改。
    @Update("""
            UPDATE item
               SET status = #{onSaleStatus}
             WHERE id = #{itemId}
               AND status = #{reservedStatus}
               AND deleted = 0
            """)
    int restoreOnSaleAfterCancel(@Param("itemId") Long itemId,
                                @Param("reservedStatus") int reservedStatus,
                                @Param("onSaleStatus") int onSaleStatus);

    // 卖家手动改状态、卖家确认成交共用：必须是当前卖家，且当前状态仍等于期望值。
    @Update("""
            UPDATE item
               SET status = #{newStatus}
             WHERE id = #{itemId}
               AND seller_id = #{sellerId}
               AND status = #{expectedStatus}
               AND deleted = 0
            """)
    int updateOwnerStatusIfCurrent(@Param("itemId") Long itemId,
                                   @Param("sellerId") Long sellerId,
                                   @Param("expectedStatus") int expectedStatus,
                                   @Param("newStatus") int newStatus);

    // 只允许在售或下架时逻辑删除；已预约/已售出都不能删除。
    @Update("""
            UPDATE item
               SET deleted = 1
             WHERE id = #{itemId}
               AND seller_id = #{sellerId}
               AND deleted = 0
               AND status IN (#{onSaleStatus}, #{offShelfStatus})
            """)
    int deleteIfOwnerAndEditable(@Param("itemId") Long itemId,
                                @Param("sellerId") Long sellerId,
                                @Param("onSaleStatus") int onSaleStatus,
                                @Param("offShelfStatus") int offShelfStatus);
}

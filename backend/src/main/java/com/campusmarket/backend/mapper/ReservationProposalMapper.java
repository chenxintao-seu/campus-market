package com.campusmarket.backend.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.campusmarket.backend.entity.ReservationProposal;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface ReservationProposalMapper extends BaseMapper<ReservationProposal> {

    @Select("SELECT * FROM reservation_proposal WHERE action_id = #{actionId} FOR UPDATE")
    ReservationProposal selectByActionIdForUpdate(@Param("actionId") String actionId);

    @Select("SELECT * FROM reservation_proposal WHERE action_id = #{actionId}")
    ReservationProposal selectByActionId(@Param("actionId") String actionId);

    @Select("SELECT * FROM reservation_proposal WHERE user_id = #{userId} "
            + "AND create_request_id = #{requestId}")
    ReservationProposal selectByUserAndCreateRequestId(@Param("userId") Long userId,
                                                       @Param("requestId") String requestId);

    @Select("SELECT * FROM reservation_proposal WHERE user_id = #{userId} "
            + "AND resolution_request_id = #{requestId} FOR UPDATE")
    ReservationProposal selectByUserAndResolutionRequestIdForUpdate(@Param("userId") Long userId,
                                                                   @Param("requestId") String requestId);
}

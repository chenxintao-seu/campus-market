package com.campusmarket.backend.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.campusmarket.backend.entity.User;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface UserMapper extends BaseMapper<User> {
}
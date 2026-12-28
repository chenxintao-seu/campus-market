package com.campusmarket.backend.dto;

public class UserInfoResponse {

    private final Long id;
    private final String username;
    private final String nickname;
    private final String role;

    public UserInfoResponse(Long id, String username, String nickname, String role) {
        this.id = id;
        this.username = username;
        this.nickname = nickname;
        this.role = role;
    }

    public Long getId() {
        return id;
    }

    public String getUsername() {
        return username;
    }

    public String getNickname() {
        return nickname;
    }

    public String getRole() {
        return role;
    }
}
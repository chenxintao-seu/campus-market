package com.campusmarket.backend.dto;

public class LoginResponse {

    private final String token;
    private final UserInfoResponse user;

    public LoginResponse(String token, UserInfoResponse user) {
        this.token = token;
        this.user = user;
    }

    public String getToken() {
        return token;
    }

    public UserInfoResponse getUser() {
        return user;
    }
}
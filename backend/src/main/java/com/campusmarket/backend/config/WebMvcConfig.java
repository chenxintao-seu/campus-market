package com.campusmarket.backend.config;

import com.campusmarket.backend.security.JwtInterceptor;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;

@Configuration
public class WebMvcConfig implements WebMvcConfigurer {

    private final JwtInterceptor jwtInterceptor;

    private final UploadProperties uploadProperties;

    public WebMvcConfig(JwtInterceptor jwtInterceptor, UploadProperties uploadProperties) {
        this.jwtInterceptor = jwtInterceptor;
        this.uploadProperties = uploadProperties;
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(jwtInterceptor)
                .addPathPatterns("/api/**")
                .excludePathPatterns(
                        "/api/auth/login",
                        "/api/auth/register",
                        "/api/hello"
//                        "/api/items",
//                        "/api/items/**"
                );
    }

    //把 /uploads/items/** 映射到同一个图片目录
    @Override
    public void addResourceHandlers(ResourceHandlerRegistry registry) {
        String location = uploadProperties.getImageDir().toUri().toString();
        if (!location.endsWith("/")) {
            location += "/";
        }
        registry.addResourceHandler(UploadProperties.IMAGE_URL_PREFIX + "**")
                .addResourceLocations(location);
    }
}
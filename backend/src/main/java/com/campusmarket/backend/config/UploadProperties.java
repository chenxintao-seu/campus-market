package com.campusmarket.backend.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.nio.file.Path;
import java.nio.file.Paths;

//把配置集中到一个类，供上传逻辑和静态映射共同使用
@Component
public class UploadProperties {

    public static final String IMAGE_URL_PREFIX = "/uploads/items/";

    private final Path imageDir;
    private final long maxImageBytes;

    public UploadProperties(
            @Value("${campus.upload.image-dir}") String imageDir,
            @Value("${campus.upload.image-max-bytes}") long maxImageBytes) {
        this.imageDir = Paths.get(imageDir).toAbsolutePath().normalize();
        this.maxImageBytes = maxImageBytes;
    }

    public Path getImageDir() {
        return imageDir;
    }

    public long getMaxImageBytes() {
        return maxImageBytes;
    }
}
package com.campusmarket.backend.service;

import com.campusmarket.backend.common.ErrorCode;
import com.campusmarket.backend.common.exception.BusinessException;
import com.campusmarket.backend.config.UploadProperties;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.UUID;
import java.util.regex.Pattern;

@Service
public class ItemImageStorageService {

    private static final Pattern IMAGE_URL_PATTERN = Pattern.compile(
            "^/uploads/items/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\\.(jpg|png)$");
    private static final int MAX_IMAGE_SIDE = 8000;
    private static final long MAX_IMAGE_PIXELS = 25_000_000L;

    private final UploadProperties properties;

    public ItemImageStorageService(UploadProperties properties) {
        this.properties = properties;
    }

    public String store(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw invalid("请选择要上传的图片");
        }
        if (file.getSize() > properties.getMaxImageBytes()) {
            throw invalid("图片大小不能超过 5MB");
        }

        byte[] bytes;
        try {
            bytes = file.getBytes();
        } catch (IOException ex) {
            throw invalid("读取图片失败，请重新选择图片");
        }
        if (bytes.length > properties.getMaxImageBytes()) {
            throw invalid("图片大小不能超过 5MB");
        }

        String extension = validateContentAndGetExtension(bytes);
        String filename = UUID.randomUUID() + "." + extension;
        Path target = properties.getImageDir().resolve(filename);

        try {
            Files.createDirectories(properties.getImageDir());
            Files.write(target, bytes, StandardOpenOption.CREATE_NEW);
        } catch (IOException ex) {
            throw new IllegalStateException("保存商品图片失败", ex);
        }
        return UploadProperties.IMAGE_URL_PREFIX + filename;
    }

    public void validateImageUrl(String imageUrl) {
        if (imageUrl == null) {
            return;
        }
        if (!IMAGE_URL_PATTERN.matcher(imageUrl).matches()) {
            throw invalid("imageUrl 必须是上传接口返回的图片地址");
        }

        String filename = imageUrl.substring(UploadProperties.IMAGE_URL_PREFIX.length());
        Path target = properties.getImageDir().resolve(filename).normalize();
        if (!target.startsWith(properties.getImageDir()) || !Files.isRegularFile(target)) {
            throw invalid("图片不存在，请重新上传");
        }
    }

    private String validateContentAndGetExtension(byte[] bytes) {
        String extension = detectExtension(bytes);
        if (extension == null) {
            throw invalid("只允许上传真实的 JPEG 或 PNG 图片");
        }

        try {
            BufferedImage image = ImageIO.read(new ByteArrayInputStream(bytes));
            if (image == null || image.getWidth() <= 0 || image.getHeight() <= 0) {
                throw invalid("图片内容无法解析，请更换图片");
            }
            if (image.getWidth() > MAX_IMAGE_SIDE || image.getHeight() > MAX_IMAGE_SIDE
                    || (long) image.getWidth() * image.getHeight() > MAX_IMAGE_PIXELS) {
                throw invalid("图片尺寸过大");
            }
        } catch (IOException ex) {
            throw invalid("图片内容无法解析，请更换图片");
        }
        return extension;
    }

    private String detectExtension(byte[] bytes) {
        boolean png = bytes.length >= 8
                && bytes[0] == (byte) 0x89 && bytes[1] == 0x50
                && bytes[2] == 0x4E && bytes[3] == 0x47
                && bytes[4] == 0x0D && bytes[5] == 0x0A
                && bytes[6] == 0x1A && bytes[7] == 0x0A;
        if (png) {
            return "png";
        }
        boolean jpeg = bytes.length >= 3
                && (bytes[0] & 0xFF) == 0xFF
                && (bytes[1] & 0xFF) == 0xD8
                && (bytes[2] & 0xFF) == 0xFF;
        return jpeg ? "jpg" : null;
    }

    private BusinessException invalid(String message) {
        return new BusinessException(ErrorCode.INVALID_PARAM, message);
    }
}
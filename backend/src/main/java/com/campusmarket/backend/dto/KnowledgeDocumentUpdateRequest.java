package com.campusmarket.backend.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record KnowledgeDocumentUpdateRequest(
        @NotBlank(message = "content 不能为空")
        @Size(max = 262144, message = "content 最多 262144 个字符")
        String content) {
}

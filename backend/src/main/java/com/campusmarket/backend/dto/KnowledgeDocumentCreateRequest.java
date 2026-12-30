package com.campusmarket.backend.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record KnowledgeDocumentCreateRequest(
        @NotBlank(message = "filename 不能为空")
        @Size(max = 100, message = "filename 最长 100 个字符")
        String filename,
        @NotBlank(message = "content 不能为空")
        @Size(max = 262144, message = "content 最多 262144 个字符")
        String content) {
}

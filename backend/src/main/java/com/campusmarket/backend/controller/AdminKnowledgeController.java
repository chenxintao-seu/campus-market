package com.campusmarket.backend.controller;

import com.campusmarket.backend.common.Result;
import com.campusmarket.backend.dto.KnowledgeDocumentCreateRequest;
import com.campusmarket.backend.dto.KnowledgeDocumentUpdateRequest;
import com.campusmarket.backend.service.AdminKnowledgeService;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * Day 15：管理端知识库代理。/api/admin/** 先经 JwtInterceptor，再经 AdminInterceptor
 * 每次查 MySQL 里的 role/status；这里的 service 才持有 agent-service 内部服务凭据。
 */
@RestController
@RequestMapping("/api/admin/knowledge")
public class AdminKnowledgeController {

    private final AdminKnowledgeService adminKnowledgeService;

    public AdminKnowledgeController(AdminKnowledgeService adminKnowledgeService) {
        this.adminKnowledgeService = adminKnowledgeService;
    }

    @GetMapping("/documents")
    public Result<JsonNode> listDocuments() {
        return Result.success(adminKnowledgeService.listDocuments());
    }

    @GetMapping("/documents/{docId}")
    public Result<JsonNode> getDocument(@PathVariable("docId") String docId) {
        return Result.success(adminKnowledgeService.getDocument(docId));
    }

    @PostMapping("/documents")
    @ResponseStatus(HttpStatus.CREATED)
    public Result<JsonNode> createDocument(@Valid @RequestBody KnowledgeDocumentCreateRequest request) {
        return Result.success(adminKnowledgeService.createDocument(request.filename(), request.content()));
    }

    @PutMapping("/documents/{docId}")
    public Result<JsonNode> updateDocument(
            @PathVariable("docId") String docId,
            @Valid @RequestBody KnowledgeDocumentUpdateRequest request) {
        return Result.success(adminKnowledgeService.updateDocument(docId, request.content()));
    }

    @PostMapping("/rebuilds")
    public ResponseEntity<Result<JsonNode>> createRebuild() {
        return ResponseEntity.status(HttpStatus.ACCEPTED)
                .body(Result.success(adminKnowledgeService.createRebuild()));
    }

    @GetMapping("/rebuilds/{taskId}")
    public Result<JsonNode> getRebuild(@PathVariable("taskId") String taskId) {
        return Result.success(adminKnowledgeService.getRebuild(taskId));
    }
}

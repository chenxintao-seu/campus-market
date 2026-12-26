package com.campusmarket.backend.controller;
import com.campusmarket.backend.common.Result;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HelloController {

    @GetMapping("/api/hello")
    public Result<String> hello() {
        return Result.success("Hello, Campus Market!");
    }
}
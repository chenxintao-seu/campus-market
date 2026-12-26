package com.campusmarket.backend.common;

import com.baomidou.mybatisplus.core.metadata.IPage;

import java.util.List;

/*分页结果封装类，
 把 MyBatis-Plus 的分页对象 IPage<T>
转换成项目自己定义的分页响应结构，
供 Controller 返回给前端*/
public class PageResult<T> {

    private final List<T> records;
    private final long total;
    private final long current;
    private final long size;
    private final long pages;

    public PageResult(List<T> records, long total, long current, long size, long pages) {
        this.records = records;
        this.total = total;
        this.current = current;
        this.size = size;
        this.pages = pages;
    }

    public static <T> PageResult<T> from(IPage<T> page) {
        return new PageResult<>(
                page.getRecords(),
                page.getTotal(),
                page.getCurrent(),
                page.getSize(),
                page.getPages()
        );
    }

    public List<T> getRecords() {
        return records;
    }

    public long getTotal() {
        return total;
    }

    public long getCurrent() {
        return current;
    }

    public long getSize() {
        return size;
    }

    public long getPages() {
        return pages;
    }
}
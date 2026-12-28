package com.ruoyi;

import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import java.util.Collections;
import java.util.Map;

/** Lab-only dependency probe. Fixed queries, no request input or returned data. */
@RestController
public class LabTraceController {
    private final StringRedisTemplate redis;
    private final JdbcTemplate sql;

    public LabTraceController(StringRedisTemplate redis, JdbcTemplate sql) {
        this.redis = redis;
        this.sql = sql;
    }

    @GetMapping("/lab/trace")
    public Map<String, Integer> probe() {
        redis.hasKey("lab:trace:probe");
        Integer id = sql.queryForObject("SELECT id FROM lab_probe WHERE id=1", Integer.class);
        return Collections.singletonMap("code", Integer.valueOf(1).equals(id) ? 200 : 503);
    }
}

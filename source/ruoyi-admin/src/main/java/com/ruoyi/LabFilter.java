package com.ruoyi;
import java.io.IOException;
import javax.servlet.*;
import javax.servlet.http.*;
import org.slf4j.*;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
@Component
public class LabFilter extends OncePerRequestFilter {
    private static final Logger log = LoggerFactory.getLogger(LabFilter.class);
    @Override protected void doFilterInternal(HttpServletRequest req,HttpServletResponse res,FilterChain chain)
            throws ServletException, IOException {
        String id=req.getHeader("X-Request-ID");
        if(id==null){chain.doFilter(req,res);return;}
        MDC.put("rid",id);
        long start=System.nanoTime();
        try { chain.doFilter(req,res); }
        finally {
            log.info("{} {} status={} ms={}",req.getMethod(),req.getRequestURI(),res.getStatus(),(System.nanoTime()-start)/1000000);
            MDC.remove("rid");
        }
    }
}

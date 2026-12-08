package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

@Component
public class AuthRateLimitFilter extends OncePerRequestFilter {
    private static final int TOO_MANY_REQUESTS = 429;

    private final boolean enabled;
    private final int maxRequests;
    private final long windowSeconds;
    private final ObjectMapper objectMapper;
    private final Cache<String, AtomicInteger> counters;

    public AuthRateLimitFilter(
            @Value("${app.auth-rate-limit.enabled:true}") boolean enabled,
            @Value("${app.auth-rate-limit.max-requests:20}") int maxRequests,
            @Value("${app.auth-rate-limit.window:1m}") Duration window,
            ObjectMapper objectMapper
    ) {
        this.enabled = enabled;
        this.maxRequests = Math.max(1, maxRequests);
        this.windowSeconds = Math.max(1L, window.toSeconds());
        this.objectMapper = objectMapper;
        this.counters = Caffeine.newBuilder()
                .expireAfterWrite(window)
                .maximumSize(100_000)
                .build();
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        if (!enabled || !"POST".equalsIgnoreCase(request.getMethod())) {
            return true;
        }
        String path = request.getRequestURI();
        return !"/api/auth/login".equals(path) && !"/api/auth/register".equals(path);
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain
    ) throws ServletException, IOException {
        String key = request.getRemoteAddr() + ":" + request.getRequestURI();
        AtomicInteger count = counters.get(key, ignored -> new AtomicInteger());
        if (count.incrementAndGet() > maxRequests) {
            response.setStatus(TOO_MANY_REQUESTS);
            response.setHeader("Retry-After", String.valueOf(windowSeconds));
            response.setContentType("application/json;charset=UTF-8");
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("timestamp", Instant.now().toString());
            body.put("status", TOO_MANY_REQUESTS);
            body.put("code", "TOO_MANY_REQUESTS");
            body.put("message", "Quá nhiều yêu cầu xác thực; vui lòng thử lại sau");
            body.put("path", request.getRequestURI());
            body.put("fields", null);
            objectMapper.writeValue(response.getWriter(), body);
            return;
        }
        filterChain.doFilter(request, response);
    }
}

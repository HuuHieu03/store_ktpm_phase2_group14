package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;

import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

@Component
public class AuthRateLimitFilter extends OncePerRequestFilter {
    private static final Logger log = LoggerFactory.getLogger(AuthRateLimitFilter.class);
    private static final int TOO_MANY_REQUESTS = 429;
    private static final String REDIS_PREFIX = "rate:auth:";

    private final boolean enabled;
    private final int maxRequests;
    private final Duration window;
    private final long windowSeconds;
    private final ObjectMapper objectMapper;
    private final boolean redisEnabled;
    private final StringRedisTemplate redis;
    private final RedisCircuitBreaker circuitBreaker;
    private final Cache<String, AtomicInteger> counters;

    public AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper) {
        this(enabled, maxRequests, window, objectMapper, false, (StringRedisTemplate) null, null);
    }

    @Autowired
    public AuthRateLimitFilter(
            @Value("${app.auth-rate-limit.enabled:true}") boolean enabled,
            @Value("${app.auth-rate-limit.max-requests:20}") int maxRequests,
            @Value("${app.auth-rate-limit.window:1m}") Duration window,
            ObjectMapper objectMapper,
            @Value("${app.redis.enabled:false}") boolean redisEnabled,
            ObjectProvider<StringRedisTemplate> redisProvider,
            ObjectProvider<RedisCircuitBreaker> circuitBreakerProvider) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled,
                redisProvider != null ? redisProvider.getIfAvailable() : null,
                circuitBreakerProvider != null ? circuitBreakerProvider.getIfAvailable() : null);
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled, redis, new RedisCircuitBreaker());
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis,
            RedisCircuitBreaker circuitBreaker) {
        this.enabled = enabled;
        this.maxRequests = Math.max(1, maxRequests);
        this.window = window;
        this.windowSeconds = Math.max(1L, window.toSeconds());
        this.objectMapper = objectMapper;
        this.redisEnabled = redisEnabled;
        this.redis = redis;
        this.circuitBreaker = circuitBreaker != null ? circuitBreaker : new RedisCircuitBreaker();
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
        String key = clientIp(request) + ":" + request.getRequestURI();
        if (incrementAndCheckExceeded(key)) {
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

    private boolean incrementAndCheckExceeded(String key) {
        if (redisEnabled && redis != null && circuitBreaker.allowRequest()) {
            try {
                String redisKey = REDIS_PREFIX + key;
                Long count = redis.opsForValue().increment(redisKey);
                if (count != null && count == 1L) {
                    redis.expire(redisKey, window);
                }
                circuitBreaker.recordSuccess();
                return count != null && count > maxRequests;
            } catch (RuntimeException ex) {
                circuitBreaker.recordFailure(ex);
                log.warn("Redis rate limit failed; falling back to local counter", ex);
            }
        }
        AtomicInteger count = counters.get(key, ignored -> new AtomicInteger());
        return count.incrementAndGet() > maxRequests;
    }

    private String clientIp(HttpServletRequest request) {
        String forwarded = request.getHeader("X-Forwarded-For");
        if (forwarded != null && !forwarded.isBlank()) {
            int comma = forwarded.indexOf(',');
            return (comma > 0 ? forwarded.substring(0, comma) : forwarded).trim();
        }
        return request.getRemoteAddr();
    }
}

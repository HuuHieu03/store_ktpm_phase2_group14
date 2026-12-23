package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Metrics;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;
import vn.edu.sales.infrastructure.redis.RedisFallbackCounter;

import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

@Component
public class AuthRateLimitFilter extends OncePerRequestFilter {
    private static final Logger log = LoggerFactory.getLogger(AuthRateLimitFilter.class);
    /** Same logger and line as {@code api.system.common.ApiErrorRecorder}, which this layer may not import. */
    private static final Logger errorLog = LoggerFactory.getLogger("vn.edu.sales.api.errors");
    /** Same MDC key as {@code api.system.common.RequestIdFilter.MDC_KEY}. */
    private static final String REQUEST_ID_MDC_KEY = "requestId";
    private static final int TOO_MANY_REQUESTS = 429;
    private static final String REDIS_PREFIX = "rate:auth:";
    /** Everything that checks or sets a password. Changing one needs a token, but a stolen token could guess here. */
    private static final Set<String> LIMITED_PATHS =
            Set.of("/api/auth/login", "/api/auth/register", "/api/users/me/password");

    private final boolean enabled;
    private final int maxRequests;
    private final Duration window;
    private final long windowSeconds;
    private final ObjectMapper objectMapper;
    private final boolean redisEnabled;
    private final StringRedisTemplate redis;
    private final RedisCircuitBreaker circuitBreaker;
    private final Cache<String, AtomicInteger> counters;
    private final Counter rejected;
    private final RedisFallbackCounter redisFallbacks;
    private final String clientIpHeader;

    public AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper) {
        this(enabled, maxRequests, window, objectMapper, false, null, new RedisCircuitBreaker(),
                Metrics.globalRegistry, "");
    }

    @Autowired
    public AuthRateLimitFilter(
            @Value("${app.auth-rate-limit.enabled:true}") boolean enabled,
            @Value("${app.auth-rate-limit.max-requests:20}") int maxRequests,
            @Value("${app.auth-rate-limit.window:1m}") Duration window,
            ObjectMapper objectMapper,
            @Value("${app.redis.enabled:false}") boolean redisEnabled,
            ObjectProvider<StringRedisTemplate> redisProvider,
            ObjectProvider<RedisCircuitBreaker> circuitBreakerProvider,
            MeterRegistry registry,
            @Value("${app.auth-rate-limit.client-ip-header:}") String clientIpHeader) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled,
                redisProvider != null ? redisProvider.getIfAvailable() : null,
                circuitBreakerProvider != null ? circuitBreakerProvider.getIfAvailable() : null,
                registry, clientIpHeader);
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled, redis, new RedisCircuitBreaker(),
                Metrics.globalRegistry, "");
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis,
            RedisCircuitBreaker circuitBreaker) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled, redis, circuitBreaker,
                Metrics.globalRegistry, "");
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis,
            MeterRegistry registry) {
        this(enabled, maxRequests, window, objectMapper, redisEnabled, redis, new RedisCircuitBreaker(),
                registry, "");
    }

    AuthRateLimitFilter(
            boolean enabled,
            int maxRequests,
            Duration window,
            ObjectMapper objectMapper,
            boolean redisEnabled,
            StringRedisTemplate redis,
            RedisCircuitBreaker circuitBreaker,
            MeterRegistry registry,
            String clientIpHeader) {
        this.rejected = Counter.builder("store.api.errors")
                .description("Error responses by ApiError code")
                .tags("code", "TOO_MANY_REQUESTS", "status", String.valueOf(TOO_MANY_REQUESTS))
                .register(registry);
        this.redisFallbacks = new RedisFallbackCounter(registry, "rate_limit");
        this.clientIpHeader = clientIpHeader == null ? "" : clientIpHeader.trim();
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
        return !LIMITED_PATHS.contains(path);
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
            body.put("requestId", MDC.get(REQUEST_ID_MDC_KEY));
            rejected.increment();
            errorLog.info("status={} code={} method={} path={}", TOO_MANY_REQUESTS, "TOO_MANY_REQUESTS",
                    request.getMethod(), request.getRequestURI());
            objectMapper.writeValue(response.getWriter(), body);
            return;
        }
        filterChain.doFilter(request, response);
    }

    private boolean incrementAndCheckExceeded(String key) {
        boolean useRedis = redisEnabled && redis != null;
        if (useRedis && !circuitBreaker.allowRequest()) {
            redisFallbacks.circuitOpen();
            useRedis = false;
        }
        if (useRedis) {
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
                redisFallbacks.error();
                log.warn("Redis rate limit failed; falling back to local counter", ex);
            }
        }
        AtomicInteger count = counters.get(key, ignored -> new AtomicInteger());
        return count.incrementAndGet() > maxRequests;
    }

    /**
     * The address of the connection, unless a proxy in front is configured to put the client's address in a header
     * of its own. X-Forwarded-For is not used: its first value is whatever the client typed, so changing it on
     * every request used to avoid the limit.
     */
    private String clientIp(HttpServletRequest request) {
        String fromProxy = clientIpHeader.isEmpty() ? null : request.getHeader(clientIpHeader);
        return fromProxy == null || fromProxy.isBlank() ? request.getRemoteAddr() : fromProxy.trim();
    }
}

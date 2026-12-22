package vn.edu.sales.infrastructure.security;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Metrics;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.TokenRevocationPort;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;
import vn.edu.sales.infrastructure.redis.RedisFallbackCounter;

import java.time.Duration;
import java.time.Instant;
import java.util.Locale;

@Component
@ConditionalOnProperty(name = "app.redis.enabled", havingValue = "true")
public class RedisTokenRevocationStore implements TokenRevocationPort {
    private static final Logger log = LoggerFactory.getLogger(RedisTokenRevocationStore.class);
    private static final String JTI_PREFIX = "jwt:revoked:jti:";
    private static final String USER_PREFIX = "jwt:revoked:user:";

    private final StringRedisTemplate redis;
    private final Duration ttl;
    private final RedisCircuitBreaker circuitBreaker;
    /**
     * Every fallback here weakens logout: a revocation that was not stored, or a check that let a possibly
     * revoked token through (fail-open), whether Redis failed or the circuit breaker skipped it.
     * OBS-01 alerts on any increase (C-4).
     */
    private final RedisFallbackCounter fallbacks;

    public RedisTokenRevocationStore(StringRedisTemplate redis, long expirationMs) {
        this(redis, expirationMs, new RedisCircuitBreaker(), Metrics.globalRegistry);
    }

    public RedisTokenRevocationStore(StringRedisTemplate redis, long expirationMs, RedisCircuitBreaker circuitBreaker) {
        this(redis, expirationMs, circuitBreaker, Metrics.globalRegistry);
    }

    public RedisTokenRevocationStore(StringRedisTemplate redis, long expirationMs, MeterRegistry registry) {
        this(redis, expirationMs, new RedisCircuitBreaker(), registry);
    }

    @Autowired
    public RedisTokenRevocationStore(
            StringRedisTemplate redis,
            @Value("${app.jwt.expiration-ms:900000}") long expirationMs,
            RedisCircuitBreaker circuitBreaker,
            MeterRegistry registry) {
        this.redis = redis;
        this.ttl = Duration.ofMillis(Math.max(1000L, expirationMs));
        this.circuitBreaker = circuitBreaker != null ? circuitBreaker : new RedisCircuitBreaker();
        this.fallbacks = new RedisFallbackCounter(registry, "token_revocation");
    }

    @Override
    public void revokeToken(String jti) {
        if (jti == null || jti.isBlank()) return;
        if (!circuitBreaker.allowRequest()) {
            fallbacks.circuitOpen();
            return;
        }
        try {
            redis.opsForValue().set(JTI_PREFIX + jti, "1", ttl);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis token revocation failed for jti={}", jti, ex);
        }
    }

    @Override
    public void revokeAllForUser(String email) {
        if (email == null || email.isBlank()) return;
        if (!circuitBreaker.allowRequest()) {
            fallbacks.circuitOpen();
            return;
        }
        try {
            String key = USER_PREFIX + email.toLowerCase(Locale.ROOT);
            redis.opsForValue().set(key, String.valueOf(Instant.now().toEpochMilli()), ttl);
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            // No email in the log (OBS-01, AC-13): which user does not help fixing Redis.
            log.warn("Redis revocation of all tokens of a user failed; they stay valid until they expire", ex);
        }
    }

    @Override
    public boolean isRevoked(String jti, String email, Instant issuedAt) {
        if (!circuitBreaker.allowRequest()) {
            fallbacks.circuitOpen();
            return false;
        }
        try {
            if (jti != null && Boolean.TRUE.equals(redis.hasKey(JTI_PREFIX + jti))) {
                circuitBreaker.recordSuccess();
                return true;
            }
            if (email != null && issuedAt != null) {
                String raw = redis.opsForValue().get(USER_PREFIX + email.toLowerCase(Locale.ROOT));
                circuitBreaker.recordSuccess();
                if (raw != null) {
                    long cutoffMs = Long.parseLong(raw);
                    return issuedAt.toEpochMilli() <= cutoffMs;
                }
                return false;
            }
            circuitBreaker.recordSuccess();
        } catch (RuntimeException ex) {
            circuitBreaker.recordFailure(ex);
            fallbacks.error();
            log.warn("Redis token revocation check failed; treating as not revoked", ex);
        }
        return false;
    }
}

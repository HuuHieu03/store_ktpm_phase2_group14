package vn.edu.sales.infrastructure.security;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import vn.edu.sales.infrastructure.redis.RedisCircuitBreaker;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

@ExtendWith(OutputCaptureExtension.class)
class RedisTokenRevocationStoreTest {
    @SuppressWarnings("unchecked")
    @Test
    void revokesAndChecksJtiAndUserCutoffInRedis() {
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        ValueOperations<String, String> values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);

        var store = new RedisTokenRevocationStore(redis, 900_000L);
        store.revokeToken("jti-1");
        verify(values).set("jwt:revoked:jti:jti-1", "1", Duration.ofMillis(900_000L));

        when(redis.hasKey("jwt:revoked:jti:jti-1")).thenReturn(true);
        assertThat(store.isRevoked("jti-1", "a@example.test", Instant.now())).isTrue();

        long cutoff = Instant.now().toEpochMilli();
        when(redis.hasKey("jwt:revoked:jti:jti-2")).thenReturn(false);
        when(values.get("jwt:revoked:user:a@example.test")).thenReturn(String.valueOf(cutoff));

        assertThat(store.isRevoked("jti-2", "A@Example.test", Instant.ofEpochMilli(cutoff - 10))).isTrue();
        assertThat(store.isRevoked("jti-2", "A@Example.test", Instant.ofEpochMilli(cutoff + 10))).isFalse();
    }

    @Test
    void treatsTokenAsNotRevokedWhenRedisIsUnavailable() {
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        when(redis.hasKey(anyString())).thenThrow(new RuntimeException("Redis down"));

        var store = new RedisTokenRevocationStore(redis, 900_000L);
        assertThat(store.isRevoked("jti-1", "a@example.test", Instant.now())).isFalse();
    }

    @SuppressWarnings("unchecked")
    @Test
    // OBS-01, AC-3 and AC-13: every Redis failure is counted, and no email ends up in the log.
    void countsEveryFallbackAndLogsNoEmail(CapturedOutput output) {
        var registry = new SimpleMeterRegistry();
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        ValueOperations<String, String> values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);
        when(redis.hasKey(anyString())).thenThrow(new RuntimeException("Redis down"));
        doThrow(new RuntimeException("Redis down")).when(values).set(anyString(), anyString(), any(Duration.class));

        var store = new RedisTokenRevocationStore(redis, 900_000L, registry);
        store.revokeToken("jti-1");
        store.revokeAllForUser("someone@example.test");
        store.isRevoked("jti-1", "someone@example.test", Instant.now());

        assertThat(registry.get("store.redis.fallback").tags("component", "token_revocation", "reason", "error").counter().count())
                .isEqualTo(3);
        assertThat(output.getOut()).doesNotContain("someone@example.test");
    }

    @Test
    // OBS-01 with the Redis circuit breaker: checks it skips while open still count, so alert C-4 keeps firing.
    void countsChecksSkippedByAnOpenCircuitBreaker() {
        var registry = new SimpleMeterRegistry();
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        when(redis.hasKey(anyString())).thenThrow(new RuntimeException("Redis down"));
        var breaker = new RedisCircuitBreaker(true, 1, Duration.ofMinutes(1), 1, Clock.systemUTC());

        var store = new RedisTokenRevocationStore(redis, 900_000L, breaker, registry);
        assertThat(store.isRevoked("jti-1", null, null)).isFalse();
        assertThat(store.isRevoked("jti-1", null, null)).isFalse();
        assertThat(store.isRevoked("jti-1", null, null)).isFalse();

        verify(redis, times(1)).hasKey(anyString());
        assertThat(registry.get("store.redis.fallback").tags("component", "token_revocation", "reason", "error")
                .counter().count()).isEqualTo(1);
        assertThat(registry.get("store.redis.fallback").tags("component", "token_revocation", "reason", "circuit_open")
                .counter().count()).isEqualTo(2);
    }
}

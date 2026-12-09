package vn.edu.sales.infrastructure.security;

import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;
import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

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
}

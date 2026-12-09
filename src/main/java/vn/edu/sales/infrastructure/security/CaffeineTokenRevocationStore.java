package vn.edu.sales.infrastructure.security;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.TokenRevocationPort;

import java.time.Duration;
import java.time.Instant;
import java.util.Locale;

@Component
@ConditionalOnProperty(name = "app.redis.enabled", havingValue = "false", matchIfMissing = true)
public class CaffeineTokenRevocationStore implements TokenRevocationPort {
    private final Cache<String, Boolean> revokedJtis;
    private final Cache<String, Instant> revokedUserBefore;

    public CaffeineTokenRevocationStore(@Value("${app.jwt.expiration-ms:900000}") long expirationMs) {
        Duration ttl = Duration.ofMillis(Math.max(1000L, expirationMs));
        this.revokedJtis = Caffeine.newBuilder().expireAfterWrite(ttl).maximumSize(100_000).build();
        this.revokedUserBefore = Caffeine.newBuilder().expireAfterWrite(ttl).maximumSize(100_000).build();
    }

    @Override
    public void revokeToken(String jti) {
        if (jti != null && !jti.isBlank()) {
            revokedJtis.put(jti, Boolean.TRUE);
        }
    }

    @Override
    public void revokeAllForUser(String email) {
        if (email != null && !email.isBlank()) {
            revokedUserBefore.put(email.toLowerCase(Locale.ROOT), Instant.now());
        }
    }

    @Override
    public boolean isRevoked(String jti, String email, Instant issuedAt) {
        if (jti != null && Boolean.TRUE.equals(revokedJtis.getIfPresent(jti))) {
            return true;
        }
        if (email != null && issuedAt != null) {
            Instant cutoff = revokedUserBefore.getIfPresent(email.toLowerCase(Locale.ROOT));
            return cutoff != null && !issuedAt.isAfter(cutoff);
        }
        return false;
    }
}

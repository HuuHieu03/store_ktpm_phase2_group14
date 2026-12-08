package vn.edu.sales.infrastructure.security;

import org.junit.jupiter.api.Test;

import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;

class CaffeineTokenRevocationStoreTest {
    @Test
    void revokesSingleTokenByJtiAndAllTokensByUserTimestamp() {
        var store = new CaffeineTokenRevocationStore(60_000);
        Instant t0 = Instant.now().minusSeconds(5);

        assertThat(store.isRevoked("jti-1", "a@example.test", t0)).isFalse();

        store.revokeToken("jti-1");
        assertThat(store.isRevoked("jti-1", "a@example.test", t0)).isTrue();
        assertThat(store.isRevoked("jti-2", "a@example.test", t0)).isFalse();

        store.revokeAllForUser("A@Example.test");
        assertThat(store.isRevoked("jti-2", "a@example.test", t0)).isTrue();
        assertThat(store.isRevoked("jti-3", "a@example.test", Instant.now().plusMillis(50))).isFalse();
    }
}

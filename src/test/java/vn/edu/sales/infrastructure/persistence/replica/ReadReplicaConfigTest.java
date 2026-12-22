package vn.edu.sales.infrastructure.persistence.replica;

import org.junit.jupiter.api.Test;

import java.time.Duration;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ReadReplicaConfigTest {
    private static final String URL = "jdbc:mysql://replica:3306/single_store_team";

    @Test
    void acceptsTheDefaults() {
        assertThatCode(() -> ReadReplicaConfig.validate(URL, Duration.ofMillis(500), Duration.ofMillis(750)))
                .doesNotThrowAnyException();
    }

    @Test
    void refusesSettingsThatCannotKeepCatalogDataUnderOneSecondOld() {
        assertThatThrownBy(() -> ReadReplicaConfig.validate(URL, Duration.ofMillis(800), Duration.ofMillis(750)))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("max-lag < fence-delay");
        assertThatThrownBy(() -> ReadReplicaConfig.validate(URL, Duration.ofMillis(500), Duration.ofSeconds(1)))
                .isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> ReadReplicaConfig.validate("", Duration.ofMillis(500), Duration.ofMillis(750)))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("READ_REPLICA_URL");
    }
}

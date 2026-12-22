package vn.edu.sales.infrastructure.persistence;

import com.zaxxer.hikari.HikariConfig;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Bindable;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.test.context.ConfigDataApplicationContextInitializer;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.core.env.Environment;

import java.time.Duration;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * INFRA-01: how long a request may wait for MySQL. Reads the shipped configuration without connecting anywhere;
 * what the limits do to a dead or frozen MySQL is checked by scripts/verify_db_timeouts.py.
 */
class DatabaseTimeoutConfigTest {
    /** The browser gives up after this long (frontend/src/api.js); Nginx waits 30 s. */
    private static final long FRONTEND_TIMEOUT_MS = 20_000;

    private static void withProfile(String profile, Consumer<Environment> check, String... properties) {
        new ApplicationContextRunner()
                .withPropertyValues("spring.profiles.active=" + profile, "DB_URL=jdbc:mysql://db:3306/shop",
                        "DB_USERNAME=shop_user", "DB_PASSWORD=not-a-real-password", "JWT_SECRET=unused")
                .withPropertyValues(properties)
                .withInitializer(new ConfigDataApplicationContextInitializer())
                .run(context -> check.accept(context.getEnvironment()));
    }

    private static HikariConfig pool(Environment environment) {
        return Binder.get(environment).bindOrCreate("spring.datasource.hikari", Bindable.of(HikariConfig.class));
    }

    private static long driverMillis(HikariConfig pool, String name) {
        return Long.parseLong(String.valueOf(pool.getDataSourceProperties().get(name)));
    }

    @Test
    @DisplayName("AC-9: MySQL profile waits 3 s for a connection, 2 s to open one, 10 s for an answer")
    void shipsTheAgreedLimits() {
        withProfile("mysql", environment -> {
            HikariConfig pool = pool(environment);
            assertThat(pool.getConnectionTimeout()).isEqualTo(3_000);
            assertThat(driverMillis(pool, "connectTimeout")).isEqualTo(2_000);
            assertThat(driverMillis(pool, "socketTimeout")).isEqualTo(10_000);
            assertThat(environment.getProperty("app.order.placement-timeout")).isEqualTo("5s");
        });
    }

    @Test
    @DisplayName("AC-9: every limit can be changed through the environment")
    void limitsComeFromTheEnvironment() {
        withProfile("mysql", environment -> {
            HikariConfig pool = pool(environment);
            assertThat(pool.getConnectionTimeout()).isEqualTo(5_000);
            assertThat(driverMillis(pool, "connectTimeout")).isEqualTo(1_500);
            assertThat(driverMillis(pool, "socketTimeout")).isZero();
        }, "DB_POOL_WAIT_MS=5000", "DB_CONNECT_TIMEOUT_MS=1500", "DB_SOCKET_TIMEOUT_MS=0");
    }

    @Test
    @DisplayName("AC-3, AC-8: inner limits run out before outer ones")
    void limitsAreOrdered() {
        withProfile("mysql", environment -> {
            HikariConfig pool = pool(environment);
            long socketTimeout = driverMillis(pool, "socketTimeout");
            Duration orderDeadline = Binder.get(environment)
                    .bind("app.order.placement-timeout", Duration.class).get();
            assertThat(driverMillis(pool, "connectTimeout")).isLessThan(pool.getConnectionTimeout());
            // Hikari's default (5 s) would let checking one dead idle connection outlast the wait itself.
            assertThat(pool.getValidationTimeout()).isLessThan(pool.getConnectionTimeout());
            assertThat(orderDeadline.toMillis()).isLessThan(socketTimeout);
            // On a frozen MySQL the deadline and the answer limit add up: cancelling the statement takes a new
            // connection, which waits for an answer as well.
            assertThat(pool.getConnectionTimeout() + orderDeadline.toMillis() + socketTimeout)
                    .isLessThan(FRONTEND_TIMEOUT_MS);
        });
    }

    @Test
    @DisplayName("AC-10: Flyway opens its own connection, so a long migration is not cut by the answer limit")
    void flywayDoesNotUseThePool() {
        withProfile("mysql", environment -> {
            assertThat(environment.getProperty("spring.flyway.url")).isEqualTo("jdbc:mysql://db:3306/shop");
            assertThat(environment.getProperty("spring.flyway.user")).isEqualTo("shop_user");
            assertThat(environment.getProperty("spring.flyway.password")).isEqualTo("not-a-real-password");
        });
    }

    @Test
    @DisplayName("AC-11: the H2 profile keeps the defaults")
    void h2IsUnchanged() {
        withProfile("default", environment -> {
            assertThat(pool(environment).getDataSourceProperties()).isEmpty();
            assertThat(environment.getProperty("spring.datasource.hikari.connection-timeout")).isNull();
            assertThat(environment.getProperty("spring.flyway.url")).isNull();
        });
    }
}

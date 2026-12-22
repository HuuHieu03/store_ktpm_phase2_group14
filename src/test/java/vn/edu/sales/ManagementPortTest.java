package vn.edu.sales;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.autoconfigure.actuate.observability.AutoConfigureObservability;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalManagementPort;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.ActiveProfiles;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * OBS-01, AC-13: with a management port of its own (what the mysql profile does), health and metrics answer on
 * that port only. The app port, the one Nginx proxies, does not serve them.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT, properties = {
        "management.server.port=0",
        // Own database: another context on the shared test database would recreate its tables.
        "spring.datasource.url=jdbc:h2:mem:obs-management-port;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "app.security.expose-dev-tools=false"
})
@AutoConfigureObservability(tracing = false)
@ActiveProfiles("test")
class ManagementPortTest {
    private final HttpClient http = HttpClient.newHttpClient();

    @LocalServerPort
    int appPort;

    @LocalManagementPort
    int managementPort;

    @Test
    @DisplayName("AC-13: the management port serves readiness and metrics without a login")
    void managementPortServesProbesAndMetrics() throws Exception {
        assertThat(managementPort).isNotEqualTo(appPort);

        HttpResponse<String> readiness = get(managementPort, "/actuator/health/readiness");
        assertThat(readiness.statusCode()).isEqualTo(200);

        HttpResponse<String> metrics = get(managementPort, "/actuator/prometheus");
        assertThat(metrics.statusCode()).isEqualTo(200);
        assertThat(metrics.body()).contains("jvm_memory_used_bytes");
        // O-4: request threads of the app's Tomcat (needs server.tomcat.mbeanregistry.enabled).
        assertThat(metrics.body()).contains("tomcat_threads_busy_threads", "tomcat_threads_config_max_threads");
    }

    @Test
    @DisplayName("AC-13: the app port does not serve actuator endpoints")
    void appPortDoesNotServeActuator() throws Exception {
        for (String path : new String[]{"/actuator/prometheus", "/actuator/health", "/actuator/health/readiness"}) {
            HttpResponse<String> response = get(appPort, path);
            assertThat(response.statusCode()).as(path).isIn(401, 404);
            assertThat(response.body()).as(path).doesNotContain("jvm_memory_used_bytes");
        }
    }

    private HttpResponse<String> get(int port, String path) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path)).GET().build();
        return http.send(request, HttpResponse.BodyHandlers.ofString());
    }
}

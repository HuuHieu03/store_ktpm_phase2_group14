package vn.edu.sales.api.system.common;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.mock.web.MockHttpServletRequest;

import static org.assertj.core.api.Assertions.assertThat;

/** OBS-01: one count per ApiError code (O-2) and one log line per error response (AC-11). */
@ExtendWith(OutputCaptureExtension.class)
class ApiErrorRecorderTest {
    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final ApiErrorRecorder recorder = new ApiErrorRecorder(registry);

    @Test
    @DisplayName("AC-6 (O-2): error responses are counted by code and status")
    void countsByCodeAndStatus() {
        var request = new MockHttpServletRequest("POST", "/api/orders");
        recorder.record(request, ApiError.of(409, "BUSINESS_CONFLICT", "Hết hàng", "/api/orders"));
        recorder.record(request, ApiError.of(409, "BUSINESS_CONFLICT", "Hết hàng", "/api/orders"));
        recorder.record(request, ApiError.of(503, "SERVICE_BUSY", "Bận", "/api/orders"));

        assertThat(registry.get("store.api.errors").tags("code", "BUSINESS_CONFLICT", "status", "409")
                .counter().count()).isEqualTo(2);
        assertThat(registry.get("store.api.errors").tags("code", "SERVICE_BUSY", "status", "503")
                .counter().count()).isEqualTo(1);
    }

    @Test
    @DisplayName("AC-9 (C-3): the 5xx codes exist at 0 before the first error, so rate() sees the first burst")
    void fiveHundredCodesExistFromStartup() {
        assertThat(registry.get("store.api.errors").tags("code", "DATABASE_ERROR", "status", "500")
                .counter().count()).isZero();
        assertThat(registry.get("store.api.errors").tags("code", "SERVICE_BUSY", "status", "503")
                .counter().count()).isZero();
    }

    @Test
    @DisplayName("AC-11: 4xx are logged at INFO and 5xx at WARN, with code, method and path but no message")
    void logsOneLinePerError(CapturedOutput output) {
        var request = new MockHttpServletRequest("GET", "/api/orders/7");
        recorder.record(request, ApiError.of(404, "RESOURCE_NOT_FOUND", "secret detail", "/api/orders/7"));
        recorder.record(request, ApiError.of(503, "SERVICE_BUSY", "secret detail", "/api/orders/7"));

        assertThat(output.getOut().lines().filter(line -> line.contains("status=404 code=RESOURCE_NOT_FOUND"))
                .toList()).singleElement().asString().contains("INFO").contains("method=GET path=/api/orders/7");
        assertThat(output.getOut().lines().filter(line -> line.contains("status=503 code=SERVICE_BUSY"))
                .toList()).singleElement().asString().contains("WARN");
        assertThat(output.getOut()).doesNotContain("secret detail");
    }
}

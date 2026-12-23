package vn.edu.sales.api.system.common;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import java.io.IOException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class UnexpectedErrorFilterTest {
    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final ApiErrorRecorder recorder = new ApiErrorRecorder(registry);

    private void run(FilterChain chain) throws Exception {
        new UnexpectedErrorFilter(recorder).doFilter(new MockHttpServletRequest("GET", "/api/products"),
                new MockHttpServletResponse(), chain);
    }

    private double unexpected() {
        return registry.get("store.api.errors").tags("code", "INTERNAL_ERROR", "status", "500").counter().count();
    }

    @Test
    void aBugIsCountedOnceAndStillReachesTheServer() {
        assertThat(unexpected()).isZero();
        assertThatThrownBy(() -> run((request, response) -> {
            throw new IllegalStateException("bug");
        })).isInstanceOf(IllegalStateException.class);
        assertThat(unexpected()).isEqualTo(1);
    }

    @Test
    void a500WithoutAnExceptionIsCounted() throws Exception {
        run((request, response) -> ((jakarta.servlet.http.HttpServletResponse) response).sendError(500));
        assertThat(unexpected()).isEqualTo(1);
    }

    @Test
    void errorsAlreadyCountedAndClientsThatLeftAreNot() throws Exception {
        run((request, response) -> {
            var http = (jakarta.servlet.http.HttpServletRequest) request;
            recorder.record(http, ApiError.of(500, "DATABASE_ERROR", "", http.getRequestURI()));
            ((jakarta.servlet.http.HttpServletResponse) response).setStatus(500);
        });
        run((request, response) -> ((jakarta.servlet.http.HttpServletResponse) response).sendError(405));
        assertThatThrownBy(() -> run((request, response) -> {
            throw new IOException("Broken pipe");
        })).isInstanceOf(IOException.class);
        assertThat(unexpected()).isZero();
        assertThat(registry.get("store.api.errors").tag("code", "DATABASE_ERROR").counter().count()).isEqualTo(1);
    }
}

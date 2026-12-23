package vn.edu.sales.api.system.common;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.servlet.http.HttpServletRequest;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Leaves a trace of every error response (spec OBS-01): one log line, so that the request id leads to a backend
 * line even for a 4xx, and one count per {@code code} (O-2, tactic Exception).
 * <p>
 * 4xx are logged at INFO, 5xx at WARN, on the logger {@value #LOGGER}: set it to WARN to silence 4xx lines in a
 * load test. Database errors keep their own ERROR line with the stack trace in {@link ApiExceptionHandler}.
 */
@Component
public class ApiErrorRecorder {
    public static final String LOGGER = "vn.edu.sales.api.errors";
    /** Code of a 500 nobody handled, see {@link UnexpectedErrorFilter}. */
    static final String UNEXPECTED = "INTERNAL_ERROR";
    private static final String ATTRIBUTE = ApiErrorRecorder.class.getName() + ".recorded";
    private static final Logger log = LoggerFactory.getLogger(LOGGER);

    private final MeterRegistry registry;

    public ApiErrorRecorder(MeterRegistry registry) {
        this.registry = registry;
        // The 5xx codes exist at 0 from startup. A counter that only appears with its first error loses that first
        // burst in Prometheus' rate(), which delayed the 5xx alert (C-3) past 30 s in the OBS-01 fault run.
        counter("DATABASE_ERROR", 500);
        counter(UNEXPECTED, 500);
        counter("SERVICE_BUSY", 503);
    }

    private Counter counter(String code, int status) {
        return Counter.builder("store.api.errors")
                .description("Error responses by ApiError code")
                .tag("code", code)
                .tag("status", String.valueOf(status))
                .register(registry);
    }

    static boolean recorded(HttpServletRequest request) {
        return request.getAttribute(ATTRIBUTE) != null;
    }

    /** @return {@code error}, to chain into the response */
    public ApiError record(HttpServletRequest request, ApiError error) {
        request.setAttribute(ATTRIBUTE, true);
        counter(String.valueOf(error.code()), error.status()).increment();
        String format = "status={} code={} method={} path={}";
        if (error.status() >= 500) {
            log.warn(format, error.status(), error.code(), request.getMethod(), request.getRequestURI());
        } else {
            log.info(format, error.status(), error.code(), request.getMethod(), request.getRequestURI());
        }
        return error;
    }
}

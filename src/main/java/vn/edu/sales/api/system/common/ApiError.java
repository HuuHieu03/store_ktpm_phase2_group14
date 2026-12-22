package vn.edu.sales.api.system.common;

import org.slf4j.MDC;

import java.time.Instant;
import java.util.Map;

/**
 * Body of every error response.
 *
 * @param requestId the lookup id of the request (OBS-01), the same as the {@code X-Request-Id} response header;
 *                  search it in the Nginx and backend logs to find what happened
 */
public record ApiError(Instant timestamp, int status, String code, String message,
                       String path, Map<String, String> fields, String requestId) {
    public static ApiError of(int status, String code, String message, String path) {
        return of(status, code, message, path, null);
    }

    public static ApiError of(int status, String code, String message, String path,
                              Map<String, String> fields) {
        return new ApiError(Instant.now(), status, code, message, path, fields, MDC.get(RequestIdFilter.MDC_KEY));
    }
}

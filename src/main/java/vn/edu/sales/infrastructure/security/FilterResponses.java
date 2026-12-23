package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.web.util.UrlPathHelper;

import java.io.IOException;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

/** What the filters in front of login share: which path a request really means, and the ApiError they answer with. */
final class FilterResponses {
    /** Same logger and line as {@code api.system.common.ApiErrorRecorder}, which this layer may not import. */
    private static final Logger errorLog = LoggerFactory.getLogger("vn.edu.sales.api.errors");
    /** Same MDC key as {@code api.system.common.RequestIdFilter.MDC_KEY}. */
    private static final String REQUEST_ID_MDC_KEY = "requestId";

    private FilterResponses() {
    }

    /**
     * The decoded path, as Spring picks the controller by. The raw URI will not do: /api/auth/logi%6e reaches the
     * login controller too, so a filter comparing raw URIs lets it through unchecked.
     */
    static String path(HttpServletRequest request) {
        return UrlPathHelper.defaultInstance.getPathWithinApplication(request);
    }

    static void write(HttpServletRequest request, HttpServletResponse response, ObjectMapper json,
                      int status, String code, String message) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("timestamp", Instant.now().toString());
        body.put("status", status);
        body.put("code", code);
        body.put("message", message);
        body.put("path", request.getRequestURI());
        body.put("fields", null);
        body.put("requestId", MDC.get(REQUEST_ID_MDC_KEY));
        errorLog.info("status={} code={} method={} path={}", status, code, request.getMethod(), request.getRequestURI());
        json.writeValue(response.getWriter(), body);
    }
}

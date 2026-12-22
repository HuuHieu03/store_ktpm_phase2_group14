package vn.edu.sales.api.system.common;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * Gives every request a lookup id (Correlation ID, spec OBS-01, AC-10 to AC-12).
 * <p>
 * Behind Nginx the id comes from Nginx ({@code $request_id}, 32 hex characters), which also writes it in its
 * access log, so one id finds the Nginx line and the backend lines of the same request. Called directly (H2 on a
 * dev machine), the backend keeps a client id of 1-64 characters {@code [A-Za-z0-9_-]} and makes one up otherwise;
 * a malformed value is never logged. The id goes to the MDC (every log line of the request), to the
 * {@code X-Request-Id} response header and to {@link ApiError#requestId()}.
 * <p>
 * Runs before Spring Security, so 401, 403 and 429 responses carry the id too, and again on the {@code /error}
 * dispatch of an exception nobody handled.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class RequestIdFilter extends OncePerRequestFilter {
    public static final String HEADER = "X-Request-Id";
    /** MDC key; {@code AuthRateLimitFilter} reads the same key for its 429 body. */
    public static final String MDC_KEY = "requestId";
    static final String ATTRIBUTE = RequestIdFilter.class.getName() + ".id";
    private static final Pattern FORMAT = Pattern.compile("[A-Za-z0-9_-]{1,64}");

    @Override
    protected boolean shouldNotFilterErrorDispatch() {
        return false;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        Object kept = request.getAttribute(ATTRIBUTE);
        String id = kept instanceof String value ? value : accept(request.getHeader(HEADER));
        request.setAttribute(ATTRIBUTE, id);
        response.setHeader(HEADER, id);
        String outer = MDC.get(MDC_KEY);
        MDC.put(MDC_KEY, id);
        try {
            chain.doFilter(request, response);
        } finally {
            if (outer == null) {
                MDC.remove(MDC_KEY);
            } else {
                MDC.put(MDC_KEY, outer);
            }
        }
    }

    /** The client id when it is well formed, a new random one otherwise. */
    static String accept(String candidate) {
        return candidate != null && FORMAT.matcher(candidate).matches() ? candidate : newId();
    }

    static String newId() {
        return UUID.randomUUID().toString().replace("-", "");
    }
}

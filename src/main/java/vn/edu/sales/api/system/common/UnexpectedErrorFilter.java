package vn.edu.sales.api.system.common;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;

/**
 * Counts the 500 that {@link ApiExceptionHandler} does not know: a bug. Without it such an error is in no
 * {@code store.api.errors} count and the 5xx alert stays silent. The answer to the client is left as it is.
 * Inside {@link RequestIdFilter}, so the stack trace carries the request id.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 2)
public class UnexpectedErrorFilter extends OncePerRequestFilter {
    private static final Logger log = LoggerFactory.getLogger(UnexpectedErrorFilter.class);
    private static final int INTERNAL_ERROR = 500;

    private final ApiErrorRecorder recorder;

    public UnexpectedErrorFilter(ApiErrorRecorder recorder) {
        this.recorder = recorder;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        try {
            chain.doFilter(request, response);
        } catch (RuntimeException | ServletException | Error bug) {
            log.error("Unexpected error", bug);
            count(request);
            throw bug;
        }
        // An IOException is a client that went away, not a bug, and passes uncounted.
        if (response.getStatus() == INTERNAL_ERROR && !ApiErrorRecorder.recorded(request)) count(request);
    }

    private void count(HttpServletRequest request) {
        recorder.record(request, ApiError.of(INTERNAL_ERROR, ApiErrorRecorder.UNEXPECTED, "", request.getRequestURI()));
    }
}

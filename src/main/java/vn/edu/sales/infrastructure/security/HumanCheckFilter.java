package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.EnumMap;
import java.util.Map;

/**
 * Turns bots away from login and registration before a password is hashed. Runs after {@link AuthRateLimitFilter},
 * so one address cannot make us call Cloudflare without bound.
 * <p>
 * When Cloudflare does not answer, login goes on (selling comes first and the rate limit still holds) but
 * registration stops: that is the moment to create accounts in bulk.
 */
@Component
public class HumanCheckFilter extends OncePerRequestFilter {
    public static final String TOKEN_HEADER = "X-Turnstile-Token";
    private static final String REGISTER = "register";
    /** Path to the action name the widget on that form is given (frontend/src/HumanCheck.jsx). */
    private static final Map<String, String> ACTIONS =
            Map.of("/api/auth/login", "login", "/api/auth/register", REGISTER);

    private final TurnstileVerifier verifier;
    private final ObjectMapper json;
    private final MeterRegistry registry;
    private final Map<TurnstileVerifier.Result, Counter> results = new EnumMap<>(TurnstileVerifier.Result.class);

    public HumanCheckFilter(TurnstileVerifier verifier, ObjectMapper json, MeterRegistry registry) {
        this.verifier = verifier;
        this.json = json;
        this.registry = registry;
        for (TurnstileVerifier.Result result : TurnstileVerifier.Result.values())
            results.put(result, Counter.builder("store.human.check")
                    .description("Turnstile checks by result; unavailable means Cloudflare did not answer")
                    .tag("result", result.name().toLowerCase(java.util.Locale.ROOT)).register(registry));
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !verifier.enabled() || !"POST".equalsIgnoreCase(request.getMethod())
                || !ACTIONS.containsKey(FilterResponses.path(request));
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String action = ACTIONS.get(FilterResponses.path(request));
        TurnstileVerifier.Result result = verifier.verify(request.getHeader(TOKEN_HEADER), action);
        results.get(result).increment();
        if (result == TurnstileVerifier.Result.REJECTED) {
            refuse(request, response, 403, "HUMAN_CHECK_FAILED",
                    "Chưa xác minh được bạn là người thật. Vui lòng thử lại.");
        } else if (result == TurnstileVerifier.Result.UNAVAILABLE && REGISTER.equals(action)) {
            response.setHeader("Retry-After", "30");
            refuse(request, response, 503, "HUMAN_CHECK_UNAVAILABLE",
                    "Tạm thời chưa đăng ký được. Vui lòng thử lại sau ít phút.");
        } else {
            chain.doFilter(request, response);
        }
    }

    private void refuse(HttpServletRequest request, HttpServletResponse response, int status, String code,
                        String message) throws IOException {
        Counter.builder("store.api.errors").description("Error responses by ApiError code")
                .tags("code", code, "status", String.valueOf(status)).register(registry).increment();
        FilterResponses.write(request, response, json, status, code, message);
    }
}

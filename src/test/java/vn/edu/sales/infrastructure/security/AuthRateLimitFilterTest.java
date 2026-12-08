package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import java.time.Duration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class AuthRateLimitFilterTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void returns429TooManyRequestsWhenLoginLimitExceeded() throws Exception {
        var filter = new AuthRateLimitFilter(true, 2, Duration.ofMinutes(1), json);
        FilterChain chain = mock(FilterChain.class);

        for (int i = 0; i < 2; i++) {
            var req = new MockHttpServletRequest("POST", "/api/auth/login");
            req.setRemoteAddr("10.0.0.1");
            var res = new MockHttpServletResponse();
            filter.doFilter(req, res, chain);
            assertThat(res.getStatus()).isEqualTo(200);
        }
        verify(chain, times(2)).doFilter(any(), any());

        var blockedReq = new MockHttpServletRequest("POST", "/api/auth/login");
        blockedReq.setRemoteAddr("10.0.0.1");
        var blockedRes = new MockHttpServletResponse();
        filter.doFilter(blockedReq, blockedRes, chain);

        assertThat(blockedRes.getStatus()).isEqualTo(429);
        assertThat(blockedRes.getHeader("Retry-After")).isEqualTo("60");
        var payload = json.readTree(blockedRes.getContentAsString());
        assertThat(payload.path("code").asText()).isEqualTo("TOO_MANY_REQUESTS");
        verify(chain, times(2)).doFilter(any(), any());
    }

    @Test
    void doesNotLimitNonAuthGetEndpoints() throws Exception {
        var filter = new AuthRateLimitFilter(true, 1, Duration.ofMinutes(1), json);
        FilterChain chain = mock(FilterChain.class);

        for (int i = 0; i < 3; i++) {
            var req = new MockHttpServletRequest("GET", "/api/products");
            req.setRemoteAddr("10.0.0.2");
            var res = new MockHttpServletResponse();
            filter.doFilter(req, res, chain);
            assertThat(res.getStatus()).isEqualTo(200);
        }
        verify(chain, times(3)).doFilter(any(), any());
    }
}

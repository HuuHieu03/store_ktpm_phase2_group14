package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.Test;
import org.slf4j.MDC;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import vn.edu.sales.api.system.common.RequestIdFilter;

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
    // OBS-01, AC-6 and AC-10: a 429 is counted and its body carries the request id of the request.
    void rejectionIsCountedAndCarriesTheRequestId() throws Exception {
        var registry = new SimpleMeterRegistry();
        var filter = new AuthRateLimitFilter(true, 1, Duration.ofMinutes(1), json, false, (StringRedisTemplate) null, registry);
        FilterChain chain = mock(FilterChain.class);
        MDC.put(RequestIdFilter.MDC_KEY, "abc123");
        try {
            for (int i = 0; i < 2; i++) {
                var req = new MockHttpServletRequest("POST", "/api/auth/register");
                req.setRemoteAddr("10.0.0.3");
                filter.doFilter(req, new MockHttpServletResponse(), chain);
            }
            var req = new MockHttpServletRequest("POST", "/api/auth/register");
            req.setRemoteAddr("10.0.0.3");
            var res = new MockHttpServletResponse();
            filter.doFilter(req, res, chain);

            assertThat(res.getStatus()).isEqualTo(429);
            assertThat(json.readTree(res.getContentAsString()).path("requestId").asText()).isEqualTo("abc123");
        } finally {
            MDC.remove(RequestIdFilter.MDC_KEY);
        }
        assertThat(registry.get("store.api.errors").tags("code", "TOO_MANY_REQUESTS", "status", "429")
                .counter().count()).isEqualTo(2);
    }

    @Test
    // OBS-01, AC-3: when Redis fails, the local counter takes over and the fallback is counted.
    @SuppressWarnings("unchecked")
    void redisFailureFallsBackAndIsCounted() throws Exception {
        var registry = new SimpleMeterRegistry();
        StringRedisTemplate redis = mock(StringRedisTemplate.class);
        ValueOperations<String, String> values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);
        when(values.increment(anyString())).thenThrow(new RedisConnectionFailureException("down"));
        var filter = new AuthRateLimitFilter(true, 5, Duration.ofMinutes(1), json, true, redis, registry);
        FilterChain chain = mock(FilterChain.class);

        var req = new MockHttpServletRequest("POST", "/api/auth/login");
        req.setRemoteAddr("10.0.0.4");
        var res = new MockHttpServletResponse();
        filter.doFilter(req, res, chain);

        assertThat(res.getStatus()).isEqualTo(200);
        verify(chain).doFilter(any(), any());
        assertThat(registry.get("store.redis.fallback").tags("component", "rate_limit", "reason", "error").counter().count())
                .isEqualTo(1);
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

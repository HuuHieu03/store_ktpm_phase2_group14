package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import jakarta.servlet.FilterChain;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

/** TURN-01 to TURN-06. Cloudflare is played by a local server, nothing leaves the machine. */
class HumanCheckFilterTest {
    private static final String LOGIN = "/api/auth/login", REGISTER = "/api/auth/register";
    private final ObjectMapper json = new ObjectMapper();
    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final List<String> asked = new CopyOnWriteArrayList<>();
    private volatile String answer;
    private volatile int status = 200;
    private volatile long delayMs;
    private HttpServer cloudflare;

    @BeforeEach
    void start() throws Exception {
        cloudflare = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        cloudflare.createContext("/", exchange -> {
            asked.add(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            try {
                Thread.sleep(delayMs);
                byte[] body = answer.getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(status, body.length);
                exchange.getResponseBody().write(body);
            } catch (InterruptedException | java.io.IOException gone) {
                // the filter stopped waiting
            } finally {
                exchange.close();
            }
        });
        cloudflare.start();
    }

    @AfterEach
    void stop() {
        cloudflare.stop(0);
    }

    private TurnstileVerifier verifier(String secret, String site) {
        return new TurnstileVerifier(secret, site, List.of("shop.example.test"),
                URI.create("http://127.0.0.1:" + cloudflare.getAddress().getPort()), Duration.ofMillis(400), json);
    }

    private static String passed(String action, String hostname) {
        return "{\"success\":true,\"action\":\"%s\",\"hostname\":\"%s\",\"error-codes\":[]}".formatted(action, hostname);
    }

    /** @return the status, or 200 when the request went on to the controller */
    private int call(TurnstileVerifier verifier, String method, String path, String token) throws Exception {
        var request = new MockHttpServletRequest(method, path);
        if (token != null) request.addHeader(HumanCheckFilter.TOKEN_HEADER, token);
        var response = new MockHttpServletResponse();
        FilterChain chain = mock(FilterChain.class);
        new HumanCheckFilter(verifier, json, registry).doFilter(request, response, chain);
        verify(chain, times(response.getStatus() == 200 ? 1 : 0)).doFilter(any(), any());
        if (response.getStatus() == 403)
            assertThat(json.readTree(response.getContentAsString()).path("code").asText()).isEqualTo("HUMAN_CHECK_FAILED");
        return response.getStatus();
    }

    private int call(String path, String token) throws Exception {
        return call(verifier("secret", "site"), "POST", path, token);
    }

    @Test
    void withoutAUsableTokenCloudflareIsNotEvenAsked() throws Exception {
        assertThat(call(LOGIN, null)).isEqualTo(403);
        assertThat(call(LOGIN, " ")).isEqualTo(403);
        assertThat(call(REGISTER, "x".repeat(2049))).isEqualTo(403);
        assertThat(asked).isEmpty();
        assertThat(registry.get("store.human.check").tag("result", "rejected").counter().count()).isEqualTo(3);
    }

    @Test
    void aTokenSolvedOnThisFormPasses() throws Exception {
        answer = passed("login", "shop.example.test");
        assertThat(call(LOGIN, "a&b=c")).isEqualTo(200);
        assertThat(asked).containsExactly("secret=secret&response=a%26b%3Dc");
    }

    @Test
    void spentOrForeignTokensAreRefused() throws Exception {
        answer = "{\"success\":false,\"error-codes\":[\"timeout-or-duplicate\"]}";
        assertThat(call(LOGIN, "spent")).isEqualTo(403);
        answer = passed("register", "shop.example.test");
        assertThat(call(LOGIN, "from the other form")).isEqualTo(403);
        answer = passed("login", "evil.example.test");
        assertThat(call(LOGIN, "from another site")).isEqualTo(403);
    }

    @Test
    void whenCloudflareIsSilentLoginGoesOnAndRegistrationWaits() throws Exception {
        delayMs = 1500;
        answer = passed("login", "shop.example.test");
        long start = System.nanoTime();
        assertThat(call(LOGIN, "t")).isEqualTo(200);
        assertThat(Duration.ofNanos(System.nanoTime() - start)).isLessThan(Duration.ofMillis(1400));
        assertThat(call(REGISTER, "t")).isEqualTo(503);
        assertThat(registry.get("store.human.check").tag("result", "unavailable").counter().count()).isEqualTo(2);
    }

    @Test
    void ourOwnWrongKeyOrABrokenAnswerIsNotBlamedOnTheVisitor() throws Exception {
        status = 400;
        answer = "{\"success\":false,\"error-codes\":[\"invalid-input-secret\"]}";
        assertThat(call(LOGIN, "t")).isEqualTo(200);
        assertThat(call(REGISTER, "t")).isEqualTo(503);
        status = 502;
        answer = "<html>bad gateway</html>";
        assertThat(call(LOGIN, "t")).isEqualTo(200);
        assertThat(call(REGISTER, "t")).isEqualTo(503);
    }

    @Test
    void anEncodedPathIsCheckedToo() throws Exception {
        assertThat(call("/api/auth/logi%6e", null)).isEqualTo(403);
    }

    @Test
    void offWithoutKeysAndOnlyForThoseTwoForms() throws Exception {
        assertThat(call(verifier("", ""), "POST", LOGIN, null)).isEqualTo(200);
        assertThat(call(verifier("secret", "site"), "GET", LOGIN, null)).isEqualTo(200);
        assertThat(call(verifier("secret", "site"), "POST", "/api/orders", null)).isEqualTo(200);
        assertThat(asked).isEmpty();
    }

    @Test
    void oneKeyWithoutTheOtherStopsTheStart() {
        assertThatThrownBy(() -> verifier("secret", "")).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> verifier("", "site")).isInstanceOf(IllegalStateException.class);
    }
}

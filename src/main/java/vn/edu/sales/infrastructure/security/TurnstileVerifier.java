package vn.edu.sales.infrastructure.security;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * Asks Cloudflare whether a Turnstile token came from a person on our own page. Off without a secret key.
 * A token is good for 5 minutes and one use; Cloudflare keeps track of both.
 */
@Component
public class TurnstileVerifier {
    public enum Result { PASSED, REJECTED, UNAVAILABLE }

    private static final Logger log = LoggerFactory.getLogger(TurnstileVerifier.class);
    private static final int MAX_TOKEN_LENGTH = 2048;
    /** Our own mistake or Cloudflare's trouble: says nothing about the visitor. */
    private static final Set<String> NOT_ABOUT_THE_TOKEN =
            Set.of("missing-input-secret", "invalid-input-secret", "bad-request", "internal-error");

    private final String secretKey;
    private final Set<String> hostnames;
    private final URI verifyUrl;
    private final Duration timeout;
    private final ObjectMapper json;
    private final HttpClient http;

    public TurnstileVerifier(@Value("${app.turnstile.secret-key:}") String secretKey,
                             @Value("${app.turnstile.site-key:}") String siteKey,
                             @Value("${app.turnstile.hostnames:}") List<String> hostnames,
                             @Value("${app.turnstile.verify-url:https://challenges.cloudflare.com/turnstile/v0/siteverify}")
                             URI verifyUrl,
                             @Value("${app.turnstile.timeout:2s}") Duration timeout,
                             ObjectMapper json) {
        this.secretKey = secretKey.trim();
        this.hostnames = Set.copyOf(hostnames.stream().map(String::trim).filter(name -> !name.isEmpty()).toList());
        this.verifyUrl = verifyUrl;
        this.timeout = timeout;
        this.json = json;
        this.http = HttpClient.newBuilder().connectTimeout(timeout).build();
        // With only one key either nobody can log in or nobody is checked, and neither is easy to notice.
        if (this.secretKey.isEmpty() != siteKey.isBlank())
            throw new IllegalStateException("Set both TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY, or neither");
        if (enabled() && this.hostnames.isEmpty())
            log.warn("TURNSTILE_HOSTNAMES is empty: tokens solved on any site of this widget are accepted");
    }

    public boolean enabled() {
        return !secretKey.isEmpty();
    }

    public Result verify(String token, String action) {
        if (token == null || token.isBlank() || token.length() > MAX_TOKEN_LENGTH) return Result.REJECTED;
        HttpRequest request = HttpRequest.newBuilder(verifyUrl)
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString("secret=" + encode(secretKey) + "&response=" + encode(token)))
                .build();
        CompletableFuture<HttpResponse<String>> call = http.sendAsync(request, HttpResponse.BodyHandlers.ofString());
        try {
            // One limit for connecting, waiting and reading together.
            return judge(json.readTree(call.get(timeout.toMillis(), TimeUnit.MILLISECONDS).body()), action);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return Result.UNAVAILABLE;
        } catch (ExecutionException | TimeoutException | java.io.IOException failure) {
            call.cancel(true);
            log.warn("Turnstile did not answer: {}", failure.toString());
            return Result.UNAVAILABLE;
        }
    }

    private Result judge(JsonNode answer, String action) {
        if (answer == null || !answer.path("success").isBoolean()) return Result.UNAVAILABLE;
        if (!answer.path("success").asBoolean()) {
            for (JsonNode code : answer.path("error-codes")) {
                if (NOT_ABOUT_THE_TOKEN.contains(code.asText())) {
                    log.error("Turnstile refused our request: {}", code.asText());
                    return Result.UNAVAILABLE;
                }
            }
            return Result.REJECTED;
        }
        // Cloudflare's public test keys pass everybody and name no action. A real key never answers with this mark.
        if (answer.path("metadata").path("result_with_testing_key").asBoolean()) {
            log.warn("Turnstile runs with a public test key: nobody is really checked");
            return Result.PASSED;
        }
        boolean ours = action.equals(answer.path("action").asText())
                && (hostnames.isEmpty() || hostnames.contains(answer.path("hostname").asText()));
        return ours ? Result.PASSED : Result.REJECTED;
    }

    private static String encode(String value) {
        return URLEncoder.encode(value, StandardCharsets.UTF_8);
    }
}

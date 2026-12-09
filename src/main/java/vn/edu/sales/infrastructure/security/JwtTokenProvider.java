package vn.edu.sales.infrastructure.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.TokenProvider;
import vn.edu.sales.domain.model.Role;

import javax.crypto.SecretKey;
import java.time.Instant;
import java.util.Base64;
import java.util.Date;
import java.util.UUID;

@Component
public class JwtTokenProvider implements TokenProvider {
    private final SecretKey key;
    private final long expirationMs;

    public JwtTokenProvider(
            @Value("${app.jwt.secret}") String base64Secret,
            @Value("${app.jwt.expiration-ms}") long expirationMs
    ) {
        if (base64Secret == null || base64Secret.isBlank()) {
            throw new IllegalStateException("app.jwt.secret must be configured");
        }
        byte[] decoded = Base64.getDecoder().decode(base64Secret);
        if (decoded.length < 32) {
            throw new IllegalStateException("app.jwt.secret must be at least 256 bits (32 bytes)");
        }
        this.key = Keys.hmacShaKeyFor(decoded);
        this.expirationMs = expirationMs;
    }

    @Override
    public String generate(String email, Role role) {
        Instant now = Instant.now();
        return Jwts.builder()
                .id(UUID.randomUUID().toString())
                .subject(email)
                .claim("role", role.name())
                .claim("iatMs", now.toEpochMilli())
                .issuedAt(Date.from(now))
                .expiration(Date.from(now.plusMillis(expirationMs)))
                .signWith(key)
                .compact();
    }

    public AuthenticatedUser parse(String token) {
        Claims claims = Jwts.parser()
                .verifyWith(key)
                .build()
                .parseSignedClaims(token)
                .getPayload();
        Long iatMs = claims.get("iatMs", Long.class);
        Instant issuedAt = iatMs != null
                ? Instant.ofEpochMilli(iatMs)
                : (claims.getIssuedAt() != null ? claims.getIssuedAt().toInstant() : Instant.EPOCH);
        return new AuthenticatedUser(
                claims.getSubject(),
                Role.valueOf(claims.get("role", String.class)),
                claims.getId(),
                issuedAt
        );
    }

    public record AuthenticatedUser(String email, Role role, String jti, Instant issuedAt) {
        public AuthenticatedUser(String email, Role role) {
            this(email, role, null, Instant.EPOCH);
        }
    }
}

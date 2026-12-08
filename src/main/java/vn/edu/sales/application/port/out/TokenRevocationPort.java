package vn.edu.sales.application.port.out;

import java.time.Instant;

public interface TokenRevocationPort {
    void revokeToken(String jti);

    void revokeAllForUser(String email);

    boolean isRevoked(String jti, String email, Instant issuedAt);
}

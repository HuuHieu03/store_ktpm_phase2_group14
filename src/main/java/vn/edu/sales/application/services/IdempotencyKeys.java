package vn.edu.sales.application.services;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.regex.Pattern;

/** Validation and request fingerprinting for the optional Idempotency-Key header (CONC-03). */
public final class IdempotencyKeys {
    private static final Pattern FORMAT = Pattern.compile("[A-Za-z0-9_-]{1,64}");

    private IdempotencyKeys() {
    }

    /** @return the key, or null when the client sent none (old behaviour, no idempotency). */
    public static String normalize(String raw) {
        if (raw == null) return null;
        if (!FORMAT.matcher(raw).matches())
            throw new IllegalArgumentException("Idempotency-Key phải gồm 1-64 ký tự A-Z, a-z, 0-9, '-' hoặc '_'");
        return raw;
    }

    /** SHA-256 hex over the parts, each length-prefixed so ("ab","c") and ("a","bc") differ. */
    static String fingerprint(String... parts) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            for (String part : parts) {
                byte[] bytes = (part == null ? "" : part.trim()).getBytes(StandardCharsets.UTF_8);
                digest.update((bytes.length + ":").getBytes(StandardCharsets.US_ASCII));
                digest.update(bytes);
            }
            return HexFormat.of().formatHex(digest.digest());
        } catch (NoSuchAlgorithmException impossible) {
            throw new IllegalStateException("SHA-256 is required by every Java runtime", impossible);
        }
    }
}

package vn.edu.sales.api.system;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** Process readiness only; database readiness is added with the persistence module. */
@RestController
public class HealthController {
    private final String instanceId;

    public HealthController(@Value("${app.instance-id:local}") String instanceId) {
        this.instanceId = instanceId;
    }

    @GetMapping("/api/health")
    public HealthResponse health() {
        return new HealthResponse("single-store-service", "UP", "base", instanceId);
    }

    public record HealthResponse(String service, String status, String stage, String instance) {}
}

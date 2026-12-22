package vn.edu.sales.application.port.out;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

public interface InventoryStore {
    void record(Long productId, Long orderId, String type, int quantityChange, int stockBefore,
                int stockAfter, String referenceCode, String note, Long actorUserId);

    List<Movement> byProduct(Long productId);

    MovementPage byProduct(Long productId, int page, int size);

    Optional<Movement> findByReferenceCode(String referenceCode);

    record Movement(Long id, Long productId, Long orderId, String type, int quantityChange,
                    int stockBefore, int stockAfter, String referenceCode, String note,
                    Long actorUserId, LocalDateTime createdAt) {
    }

    record MovementPage(List<Movement> items, int page, int size, long totalElements, int totalPages) {
    }
}

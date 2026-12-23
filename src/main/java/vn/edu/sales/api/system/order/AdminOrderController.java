package vn.edu.sales.api.system.order;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import org.springframework.web.bind.annotation.*;
import org.springframework.security.core.Authentication;
import vn.edu.sales.application.port.out.OrderStatusHistoryStore;
import vn.edu.sales.application.services.OrderQueryService;
import vn.edu.sales.application.services.OrderStatusService;
import vn.edu.sales.domain.model.OrderActor;
import vn.edu.sales.domain.model.OrderStatus;

import java.time.LocalDateTime;
import java.util.List;

@RestController
@RequestMapping("/api/admin/orders")
public class AdminOrderController {
    private final OrderQueryService orderQueries;
    private final OrderStatusService orderStatusService;

    public AdminOrderController(OrderQueryService orderQueries, OrderStatusService orderStatusService) {
        this.orderQueries = orderQueries;
        this.orderStatusService = orderStatusService;
    }

    @GetMapping
    public OrderController.PagedOrders getAll(@RequestParam(required = false) OrderStatus status,
                                              @RequestParam(defaultValue = "0") int page,
                                              @RequestParam(defaultValue = "20") int size) {
        return OrderController.PagedOrders.from(orderQueries.searchAll(status, "", page, size));
    }

    @GetMapping("/{id}")
    public OrderController.OrderResponse detail(@PathVariable Long id) {
        return OrderController.OrderResponse.from(orderQueries.getAdminById(id));
    }

    @GetMapping("/search")
    public OrderController.PagedOrders search(@RequestParam(required = false) OrderStatus status,
                                              @RequestParam(defaultValue = "") String code,
                                              @RequestParam(defaultValue = "0") int page,
                                              @RequestParam(defaultValue = "20") int size) {
        return OrderController.PagedOrders.from(orderQueries.searchAll(status, code, page, size));
    }

    @PatchMapping("/{id}/status")
    public OrderController.OrderResponse updateStatus(Authentication authentication, @PathVariable Long id,
                                                      @Valid @RequestBody UpdateOrderStatusRequest request) {
        return OrderController.OrderResponse.from(orderStatusService.changeStatus(authentication.getName(), id,
                request.status(), request.expectedStatus(), request.reason()));
    }

    @GetMapping("/{id}/history")
    public List<StatusChangeResponse> history(@PathVariable Long id) {
        return orderStatusService.history(id).stream().map(StatusChangeResponse::from).toList();
    }

    /** @param expectedStatus optional: the status the admin was looking at; 409 ORDER_STATE_CHANGED if it moved on */
    public record UpdateOrderStatusRequest(@NotNull OrderStatus status, OrderStatus expectedStatus,
                                           @Size(max = 255) String reason) {
    }

    public record StatusChangeResponse(OrderStatus fromStatus, OrderStatus toStatus, OrderActor actorType,
                                       Long actorUserId, String reason, LocalDateTime changedAt) {
        static StatusChangeResponse from(OrderStatusHistoryStore.Change change) {
            return new StatusChangeResponse(change.from(), change.to(), change.actor(), change.actorUserId(),
                    change.reason(), change.changedAt());
        }
    }
}

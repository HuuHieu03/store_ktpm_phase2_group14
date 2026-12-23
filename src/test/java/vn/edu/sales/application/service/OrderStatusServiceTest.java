package vn.edu.sales.application.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import vn.edu.sales.application.port.out.*;
import vn.edu.sales.application.services.OrderStatusService;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.OrderStateChangedException;
import vn.edu.sales.domain.model.*;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.OptionalInt;
import java.util.Set;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class OrderStatusServiceTest {
    private final OrderRepository orders = mock(OrderRepository.class);
    private final ProductRepository products = mock(ProductRepository.class);
    private final UserRepository users = mock(UserRepository.class);
    private final InventoryStore inventory = mock(InventoryStore.class);
    private final OrderStatusHistoryStore history = mock(OrderStatusHistoryStore.class);
    private OrderStatusService service;

    @BeforeEach
    void setUp() {
        TransactionRunner transactions = new TransactionRunner() {
            @Override
            public <T> T execute(Supplier<T> work) {
                return work.get();
            }
        };
        service = new OrderStatusService(orders, products, users, transactions, inventory, history,
                mock(FlashSaleStore.class), Duration.ofSeconds(10));
        when(users.findByEmail("admin@example.com"))
                .thenReturn(Optional.of(new User(4L, "admin@example.com", "hash",
                        "Admin", Role.ADMIN, UserStatus.ACTIVE, null)));
        when(users.findByEmailForUpdate("customer@example.com"))
                .thenReturn(Optional.of(new User(3L, "customer@example.com", "hash",
                        "Customer", Role.CUSTOMER, UserStatus.ACTIVE, null)));
    }

    @Test
    void stateMachineAllowsOnlyTheDocumentedTransitions() {
        Map<OrderStatus, Set<OrderStatus>> allowed = Map.of(
                OrderStatus.PENDING, Set.of(OrderStatus.CONFIRMED, OrderStatus.CANCELLED),
                OrderStatus.CONFIRMED, Set.of(OrderStatus.SHIPPING, OrderStatus.CANCELLED),
                OrderStatus.SHIPPING, Set.of(OrderStatus.COMPLETED),
                OrderStatus.COMPLETED, Set.of(), OrderStatus.CANCELLED, Set.of());
        for (OrderStatus from : OrderStatus.values()) {
            for (OrderStatus to : OrderStatus.values()) {
                assertThat(from.canTransitionTo(to)).as("%s -> %s", from, to).isEqualTo(allowed.get(from).contains(to));
            }
        }
    }

    @Test
    void cancellingRestoresStockOnlyOnce() {
        Order pending = order(OrderStatus.PENDING);
        Order cancelled = pending.withStatus(OrderStatus.CANCELLED);
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(pending), Optional.of(cancelled));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));
        when(products.increaseStock(11L, 2)).thenReturn(OptionalInt.of(7));

        assertThat(service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED, null, null).status()).isEqualTo(OrderStatus.CANCELLED);
        assertThat(service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED, null, null).status()).isEqualTo(OrderStatus.CANCELLED);

        verify(products, times(1)).increaseStock(11L, 2);
        verify(products, never()).findAllByIdsForUpdate(anyList());
        verify(products, never()).saveAll(anyList());
        verify(inventory, times(1)).record(eq(11L), eq(21L), eq("SALE_REVERSAL"), eq(2),
                eq(5), eq(7), anyString(), anyString(), eq(4L));
        verify(orders, times(1)).save(any(Order.class));
    }

    @Test
    void customerCancelsOnlyOwnPendingOrderAndInventoryRecordsActor() {
        Order pending = order(OrderStatus.PENDING);
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(pending));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));
        when(products.increaseStock(11L, 2)).thenReturn(OptionalInt.of(7));

        assertThat(service.cancelMine("customer@example.com", 21L).status())
                .isEqualTo(OrderStatus.CANCELLED);
        verify(inventory).record(eq(11L), eq(21L), eq("SALE_REVERSAL"), eq(2), eq(5), eq(7),
                anyString(), anyString(), eq(3L));
    }

    @Test
    void invalidTransitionReturnsConflict() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.PENDING)));
        assertThatThrownBy(() -> service.changeStatus("admin@example.com", 21L, OrderStatus.COMPLETED, null, null))
                .isInstanceOf(BusinessConflictException.class);

        verify(products, never()).increaseStock(anyLong(), anyInt());
        verify(orders, never()).save(any(Order.class));
    }

    @Test
    void adminCanCancelConfirmedOrderSuccessfully() {
        Order confirmed = order(OrderStatus.CONFIRMED);
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(confirmed));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));
        when(products.increaseStock(11L, 2)).thenReturn(OptionalInt.of(7));

        Order result = service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED, null, null);
        assertThat(result.status()).isEqualTo(OrderStatus.CANCELLED);
        verify(inventory, times(1)).record(eq(11L), eq(21L),
                eq("SALE_REVERSAL"), anyInt(), anyInt(), anyInt(), anyString(), anyString(), eq(4L));
    }

    @Test
    void shippingToCancelledReturnsConflict() {
        Order shipping = order(OrderStatus.SHIPPING);
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(shipping));

        assertThatThrownBy(() -> service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED, null, null))
                .isInstanceOf(BusinessConflictException.class);

        verify(products, never()).increaseStock(anyLong(), anyInt());
        verify(orders, never()).save(any(Order.class));
    }

    @Test
    void adminPatchSameStatusIsNoOpWithoutExtraStockRestoration() {
        Order pending = order(OrderStatus.PENDING);
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(pending));

        Order result = service.changeStatus("admin@example.com", 21L, OrderStatus.PENDING, null, null);
        assertThat(result.status()).isEqualTo(OrderStatus.PENDING);

        verify(orders, never()).save(any(Order.class));
        verify(inventory, never()).record(anyLong(), anyLong(), anyString(), anyInt(), anyInt(), anyInt(),
                anyString(), anyString(), any());
    }

    @Test
    void cancellationStockOverflowLeavesOrderAndInventoryUnchanged() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.PENDING)));
        when(products.increaseStock(11L, 2)).thenReturn(OptionalInt.empty());
        assertThatThrownBy(() -> service.cancelMine("customer@example.com", 21L))
                .isInstanceOf(BusinessConflictException.class)
                .hasMessageContaining("vượt giới hạn");
        verify(orders, never()).save(any());
        verifyNoInteractions(inventory);
    }

    @Test
    void customerRetryingACancelGetsTheCancelledOrderWithoutASecondRestoration() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.CANCELLED)));

        assertThat(service.cancelMine("customer@example.com", 21L).status()).isEqualTo(OrderStatus.CANCELLED);

        verifyNoInteractions(products, inventory, history);
        verify(orders, never()).save(any());
    }

    @Test
    void customerCannotCancelOnceConfirmed() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.CONFIRMED)));

        assertThatThrownBy(() -> service.cancelMine("customer@example.com", 21L))
                .isInstanceOf(BusinessConflictException.class);

        verifyNoInteractions(products, inventory, history);
    }

    @Test
    void decisionBasedOnAnOutdatedStatusIsRejected() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.CONFIRMED)));

        assertThatThrownBy(() -> service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED,
                OrderStatus.PENDING, null))
                .isInstanceOf(OrderStateChangedException.class).hasMessageContaining("CONFIRMED");

        verifyNoInteractions(products, inventory, history);
        verify(orders, never()).save(any());
    }

    @Test
    void twoAdminsMakingTheSameDecisionIsNotAConflict() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.CANCELLED)));

        assertThat(service.changeStatus("admin@example.com", 21L, OrderStatus.CANCELLED,
                OrderStatus.PENDING, null).status()).isEqualTo(OrderStatus.CANCELLED);

        verifyNoInteractions(products, inventory, history);
    }

    @Test
    void everyChangeIsRecordedWithActorAndTrimmedReason() {
        when(orders.findByIdForUpdate(21L)).thenReturn(Optional.of(order(OrderStatus.PENDING)));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));

        service.changeStatus("admin@example.com", 21L, OrderStatus.CONFIRMED, OrderStatus.PENDING, "  Đã gọi khách ");

        verify(history).record(21L, OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderActor.ADMIN, 4L, "Đã gọi khách");
    }

    @Test
    void expiringCancelsAsSystemAndRestoresStock() {
        when(orders.findByIdForUpdateSkipLocked(21L)).thenReturn(Optional.of(order(OrderStatus.PENDING)));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));
        when(products.increaseStock(11L, 2)).thenReturn(OptionalInt.of(7));

        assertThat(service.expire(21L)).isTrue();

        verify(inventory).record(eq(11L), eq(21L), eq("SALE_REVERSAL"), eq(2), eq(5), eq(7), anyString(),
                contains("quá hạn"), isNull());
        verify(history).record(eq(21L), eq(OrderStatus.PENDING), eq(OrderStatus.CANCELLED), eq(OrderActor.SYSTEM),
                isNull(), contains("quá hạn"));
    }

    @Test
    void expiringSkipsOrdersThatAreBusyOrNoLongerPending() {
        when(orders.findByIdForUpdateSkipLocked(21L)).thenReturn(Optional.empty(),
                Optional.of(order(OrderStatus.CONFIRMED)), Optional.of(order(OrderStatus.CANCELLED)));

        for (int attempt = 0; attempt < 3; attempt++) assertThat(service.expire(21L)).isFalse();

        verifyNoInteractions(products, inventory, history);
    }

    private Order order(OrderStatus status) {
        return new Order(21L, "ORD-21", 3L, "Người nhận",
                "0901234567", "Hà Nội", status,
                null, null, null,
                List.of(new OrderItem(1L, 11L, "Bàn phím",
                        new BigDecimal("125.50"), 2, null)));
    }
}

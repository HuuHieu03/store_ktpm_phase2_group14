package vn.edu.sales.application.service;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import vn.edu.sales.application.port.out.*;
import vn.edu.sales.application.services.FlashSaleService;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.application.services.PriceCalculator;
import vn.edu.sales.application.services.PurchaseLimits;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.model.*;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;
import java.util.OptionalInt;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.mockito.Mockito.verifyNoInteractions;

class OrderServiceTest {
    private final OrderRepository orders = mock(OrderRepository.class);
    private final ProductRepository products = mock(ProductRepository.class);
    private final UserRepository users = mock(UserRepository.class);
    private final InventoryStore inventory = mock(InventoryStore.class);
    private final IdempotencyStore idempotency = mock(IdempotencyStore.class);
    private OrderService service;

    private final Product keyboard = new Product(11L, "KB-11", "Bàn phím", "",
            new BigDecimal("125.50"), 5, ProductStatus.ACTIVE, 0L);
    private final Product mouse = new Product(5L, "MS-05", "Chuột", "",
            new BigDecimal("50.00"), 10, ProductStatus.ACTIVE, 0L);

    @BeforeEach
    void setUp() {
        TransactionRunner transactions = new TransactionRunner() {
            @Override
            public <T> T execute(Supplier<T> work) {
                return work.get();
            }
        };
        FlashSaleService sales = mock(FlashSaleService.class);
        service = new OrderService(orders, products, users, transactions, inventory,
                idempotency, sales, new PriceCalculator(sales), java.time.Duration.ofSeconds(10), new PurchaseLimits(50, 10, 5));
        when(users.findByEmail("admin@example.com"))
                .thenReturn(Optional.of(new User(4L, "admin@example.com", "hash",
                        "Admin", Role.ADMIN, UserStatus.ACTIVE, null)));
        when(users.findByEmailForUpdate("customer@example.com"))
                .thenReturn(Optional.of(new User(3L, "customer@example.com", "hash",
                        "Customer", Role.CUSTOMER, UserStatus.ACTIVE, null)));
    }

    @Test
    void createsOrderWithServerCalculatedTotalAndDecreasesStock() {
        when(products.findAllByIds(List.of(11L))).thenReturn(List.of(keyboard));
        when(products.decreaseStock(11L, 2)).thenReturn(OptionalInt.of(3));
        when(orders.save(any(Order.class))).thenAnswer(call -> {
            Order input = call.getArgument(0);
            return new Order(21L, input.orderCode(), input.userId(), input.recipientName(),
                    input.recipientPhone(), input.shippingAddress(), input.status(), input.totalAmount(),
                    input.createdAt(), input.updatedAt(), input.items());
        });

        Order result = service.create("customer@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 2)));

        assertThat(result.status()).isEqualTo(OrderStatus.PENDING);
        assertThat(result.totalAmount()).isEqualByComparingTo("251.00");
        assertThat(result.items().getFirst().productName()).isEqualTo("Bàn phím");
        assertThat(result.items().getFirst().unitPrice()).isEqualByComparingTo("125.50");
        verify(products, never()).findAllByIdsForUpdate(anyList());
        verify(products, never()).saveAll(anyList());
        verify(inventory).record(eq(11L), eq(21L), eq("SALE"), eq(-2), eq(5), eq(3),
                anyString(), eq("Đặt hàng"), eq(3L));
    }

    @Test
    void insufficientStockDoesNotSaveOrderOrChangeInventory() {
        when(products.findAllByIds(List.of(11L))).thenReturn(List.of(keyboard));

        assertThatThrownBy(() -> service.create("customer@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 6))))
                .isInstanceOf(BusinessConflictException.class);

        verify(products, never()).decreaseStock(anyLong(), anyInt());
        verify(orders, never()).save(any());
        verifyNoInteractions(inventory);
    }

    @Test
    void stockTakenByConcurrentBuyerRejectsOrderWithoutSavingIt() {
        when(products.findAllByIds(List.of(11L))).thenReturn(List.of(keyboard));
        when(products.decreaseStock(11L, 2)).thenReturn(OptionalInt.empty());

        assertThatThrownBy(() -> service.create("customer@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 2))))
                .isInstanceOf(BusinessConflictException.class)
                .hasMessageContaining("Không đủ tồn kho");

        verify(orders, never()).save(any());
        verifyNoInteractions(inventory);
    }

    @Test
    void duplicateLinesThrowException() {
        assertThatThrownBy(() -> service.create("customer@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 1),
                        new OrderService.CreateLine(11L, 2))))
                .isInstanceOf(IllegalArgumentException.class);

        verifyNoInteractions(products, orders, inventory);
    }

    @Test
    void inactiveCustomerThrowsException() {
        when(users.findByEmailForUpdate("locked@example.com"))
                .thenReturn(Optional.of(new User(4L, "locked@example.com", "hash",
                        "Locked", Role.CUSTOMER, UserStatus.LOCKED, null)));

        assertThatThrownBy(() -> service.create("locked@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 1))))
                .isInstanceOf(BusinessConflictException.class);

        verifyNoInteractions(products, orders, inventory);
    }

    @Test
    void stockDecreasedInAscendingProductIdOrderBeforeOrderIsWritten() {
        when(products.findAllByIds(List.of(5L, 11L))).thenReturn(List.of(mouse, keyboard));
        when(products.decreaseStock(5L, 2)).thenReturn(OptionalInt.of(8));
        when(products.decreaseStock(11L, 1)).thenReturn(OptionalInt.of(4));
        when(orders.save(any(Order.class))).thenAnswer(call -> call.getArgument(0));

        service.create("customer@example.com", "Người nhận",
                "0901234567", "Hà Nội",
                List.of(new OrderService.CreateLine(11L, 1),
                        new OrderService.CreateLine(5L, 2)));

        // Order matters on MySQL: inserting order_items first takes an FK shared lock on the product row and
        // concurrent buyers deadlock upgrading it. H2 tests cannot show that, so pin the sequence here.
        var inOrder = inOrder(products, orders);
        inOrder.verify(products).decreaseStock(5L, 2);
        inOrder.verify(products).decreaseStock(11L, 1);
        inOrder.verify(orders).save(any(Order.class));
    }

    @Test
    void invalidLinesAreRejectedBeforeOpeningATransaction() {
        for (List<OrderService.CreateLine> lines : List.of(
                java.util.Arrays.asList((OrderService.CreateLine) null),
                List.of(new OrderService.CreateLine(null, 1)),
                List.of(new OrderService.CreateLine(11L, 0)))) {
            assertThatThrownBy(() -> service.create("customer@example.com", "Receiver", "0901234567", "Address", lines))
                    .isInstanceOf(IllegalArgumentException.class);
        }
        verifyNoInteractions(products, orders, inventory);
    }
}

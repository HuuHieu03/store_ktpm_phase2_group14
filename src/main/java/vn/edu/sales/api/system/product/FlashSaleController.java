package vn.edu.sales.api.system.product;

import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import vn.edu.sales.application.services.FlashSaleService;
import vn.edu.sales.domain.model.FlashSale;

import java.math.BigDecimal;
import java.time.Instant;

@RestController
@RequestMapping("/api")
public class FlashSaleController {
    private final FlashSaleService sales;

    public FlashSaleController(FlashSaleService sales) {
        this.sales = sales;
    }

    @GetMapping("/flash-sales")
    public FlashSaleService.Schedule schedule() {
        return sales.list(false);
    }

    @GetMapping("/admin/flash-sales")
    public FlashSaleService.Schedule history() {
        return sales.list(true);
    }

    @PostMapping("/admin/flash-sales")
    @ResponseStatus(HttpStatus.CREATED)
    public FlashSale create(@Valid @RequestBody CreateSale request) {
        return sales.create(request.productId(), request.salePrice(), request.startsAt(), request.endsAt(), request.quota());
    }

    @PatchMapping("/admin/flash-sales/{id}/stop")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void stop(@PathVariable Long id) {
        sales.stop(id);
    }

    public record CreateSale(@NotNull @Positive Long productId,
                             @NotNull @DecimalMin("0.01") @Digits(integer = 13, fraction = 2) BigDecimal salePrice,
                             @NotNull Instant startsAt, @NotNull Instant endsAt, @NotNull @Positive Integer quota) {}
}

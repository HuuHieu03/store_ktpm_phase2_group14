package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.User;

import java.util.Optional;

public interface UserRepository {
    User save(User user);

    Optional<User> findById(Long id);

    Optional<User> findByEmail(String email);

    /**
     * Locks the row until the transaction ends. Must be the transaction's first statement: everything read after it
     * then includes what this customer's previous write committed, and customer writes always lock in the order
     * user, order, product.
     */
    Optional<User> findByEmailForUpdate(String email);

    boolean existsByEmail(String email);

    long count();

    void updatePassword(Long id, String passwordHash);
}

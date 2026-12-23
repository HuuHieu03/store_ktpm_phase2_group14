package vn.edu.sales.infrastructure.persistence.user;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Optional;

public interface SpringDataUserRepository extends JpaRepository<UserJpaEntity,Long> {
    Optional<UserJpaEntity> findByEmail(String email);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from UserJpaEntity u where u.email = :email")
    Optional<UserJpaEntity> findByEmailForUpdate(@Param("email") String email);

    boolean existsByEmail(String email);

    @Modifying
    @Query("update UserJpaEntity u set u.passwordHash = :hash where u.id = :id")
    int updatePassword(@Param("id") Long id, @Param("hash") String hash);
}

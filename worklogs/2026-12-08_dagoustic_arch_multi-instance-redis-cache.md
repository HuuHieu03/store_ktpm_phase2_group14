---
worklog_id: "WL-20261208-DAGOUSTIC-002"
title: "Mở rộng kiến trúc Multi-Instance (2 BE + Nginx) và Distributed Cache với Redis"
date: "2026-12-08"
author:
  name: "Đăng"
  username: "dagoustic"
  student_id: "23021525"
  role: "Backend Developer"
time_spent: "1.5h"
phase: "Phase 2 - Architecture Analysis & Refactoring"
category: "arch"
status: "completed"
task_ref:
  issue: "SCALE-01"
  branch: "feat/dang"
  commits: []
tags:
  - "software-architecture"
  - "phase-2"
  - "redis"
  - "multi-instance"
  - "nginx"
  - "high-availability"
---

# Mở rộng kiến trúc Multi-Instance (2 BE + Nginx) và Distributed Cache với Redis

## 1. Tóm tắt nhanh (Executive Summary)
- **Vấn đề giải quyết:** Ở mô hình 1 instance, mọi trạng thái hiệu năng và bảo mật (cache sản phẩm, danh sách thu hồi JWT, bộ đếm Rate Limit) đều nằm trong RAM cục bộ (Caffeine). Nếu instance bị kill hoặc chạy từ 2 instance trở lên, cache bị mất toàn bộ (SPOF / cold start) và trạng thái bảo mật không đồng bộ giữa các node.
- **Kết quả đạt được:** Đã trừu tượng hóa tầng cache & bảo mật sang mô hình dùng chung **Redis 7** (bật/tắt qua cờ `app.redis.enabled`, giữ mặc định `false` cho dev/test H2), bổ sung nhận diện `instance` trên `/api/health`, và cấu hình cụm **Nginx Load Balancer + `api-1` + `api-2` + `redis` + `mysql`** trong `compose.yaml`.
- **Tác động chính:** Hệ thống backend trở thành **stateless hoàn toàn**, chịu lỗi khi 1 instance bị kill, đồng bộ tức thì cache sản phẩm, thu hồi JWT và rate limit giữa các node, và giữ trọn vẹn fallback xuống DB khi Redis gián đoạn.

---

## 2. Mục tiêu & Phạm vi (Objectives & Scope)
- [x] Thêm `spring-boot-starter-data-redis` và cấu hình `app.redis.enabled` (mặc định `false` để không ảnh hưởng local H2 và test).
- [x] Tách `ProductCache` với 2 adapter: `CaffeineProductCache` (local) và `RedisProductCache` (distributed, có fallback xuống DB).
- [x] Đồng bộ thu hồi JWT (`RedisTokenRevocationStore`) và Rate Limit (`AuthRateLimitFilter` qua Redis `INCR`/`EXPIRE` + đọc `X-Forwarded-For`).
- [x] Trả thêm `instance` trên `GET /api/health` để kiểm chứng cân bằng tải.
- [x] Cấu hình cụm 2 instance BE + Nginx + Redis + MySQL trong `compose.yaml` và `docker/nginx.conf`.
- [x] Bổ sung unit test cho `RedisProductCache` và `RedisTokenRevocationStore`, chạy toàn bộ bộ test Maven.

---

## 3. Bối cảnh & Kiến trúc triển khai

```mermaid
flowchart LR
    Client["Client"] --> Nginx["Nginx Load Balancer (:18081 → :80)"]
    Nginx --> API1["api-1 (Spring Boot :8080)"]
    Nginx --> API2["api-2 (Spring Boot :8080)"]
    API1 --> Redis[("Redis 7 (Cache SP + JWT Revocation + Rate Limit)")]
    API2 --> Redis
    API1 --> MySQL[("MySQL 8.4")]
    API2 --> MySQL
```

### Các quyết định thiết kế chính (Design Decisions):
1. **Chọn mô hình 1 tầng qua cờ `app.redis.enabled` thay vì 2 tầng (Caffeine L1 + Redis Pub/Sub):** Giảm độ phức tạp vận hành, đồng bộ tức thì cả 3 thành phần (`ProductCache`, `TokenRevocationPort`, `AuthRateLimitFilter`) trên cùng `StringRedisTemplate` và vẫn giữ nguyên đường chạy Caffeine cho môi trường H2/test.
2. **Xóa cache trang `O(1)` bằng generation key (`product:pages:gen`):** Dùng `INCR` thay cho `KEYS *` để tránh block Redis khi lưu lượng cao; xóa chi tiết sản phẩm đích danh qua `DEL product:detail:<id>` sau `afterCommit()`.
3. **Graceful Fallback:** Mọi thao tác Redis đều được bọc `try/catch` — nếu Redis tạm thời mất kết nối, hệ thống log cảnh báo và tự fallback sang DB (hoặc local counter với Rate Limit) thay vì làm sập request.

---

## 4. Tệp thay đổi chính
- [pom.xml](../pom.xml), [application.yml](../src/main/resources/application.yml), [application-mysql.yml](../src/main/resources/application-mysql.yml)
- [ProductCache.java](../src/main/java/vn/edu/sales/infrastructure/persistence/product/ProductCache.java), [CaffeineProductCache.java](../src/main/java/vn/edu/sales/infrastructure/persistence/product/CaffeineProductCache.java), [RedisProductCache.java](../src/main/java/vn/edu/sales/infrastructure/persistence/product/RedisProductCache.java), [ProductRepositoryAdapter.java](../src/main/java/vn/edu/sales/infrastructure/persistence/product/ProductRepositoryAdapter.java)
- [RedisTokenRevocationStore.java](../src/main/java/vn/edu/sales/infrastructure/security/RedisTokenRevocationStore.java), [CaffeineTokenRevocationStore.java](../src/main/java/vn/edu/sales/infrastructure/security/CaffeineTokenRevocationStore.java), [AuthRateLimitFilter.java](../src/main/java/vn/edu/sales/infrastructure/security/AuthRateLimitFilter.java)
- [HealthController.java](../src/main/java/vn/edu/sales/api/system/HealthController.java), [compose.yaml](../compose.yaml), [docker/nginx.conf](../docker/nginx.conf)
- [RedisProductCacheTest.java](../src/test/java/vn/edu/sales/infrastructure/persistence/product/RedisProductCacheTest.java), [RedisTokenRevocationStoreTest.java](../src/test/java/vn/edu/sales/infrastructure/security/RedisTokenRevocationStoreTest.java)

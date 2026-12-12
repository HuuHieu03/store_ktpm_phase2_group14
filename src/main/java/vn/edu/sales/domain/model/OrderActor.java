package vn.edu.sales.domain.model;

/** Who changed an order's status; SYSTEM is the job that expires unconfirmed orders. */
public enum OrderActor {
    CUSTOMER,
    ADMIN,
    SYSTEM
}

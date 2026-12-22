package vn.edu.sales.infrastructure.persistence.replica;

import org.junit.jupiter.api.Test;
import vn.edu.sales.infrastructure.persistence.replica.ReplicaFreshness.Source;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;

/** Spec L9 AC-6, AC-7, BR-READ-2/3: when a catalog read may use the replica. */
class ReplicaFreshnessTest {
    private final AtomicLong now = new AtomicLong(10_000);
    private final FakeServers servers = new FakeServers();
    private final ReplicaFreshness freshness = new ReplicaFreshness(servers, Duration.ofMillis(500), now::get);

    /** Primary GTID sets are "g1", "g2", ...; the replica contains every set up to its applied number. */
    static final class FakeServers implements ReplicaFreshness.GtidProbe {
        int primaryCommitted = 1;
        int replicaApplied = 1;
        boolean primaryDown;
        boolean replicaDown;
        String gtidOverride;
        final Set<String> asked = new LinkedHashSet<>();

        @Override
        public String primaryExecuted() throws Exception {
            if (primaryDown) throw new Exception("connection refused");
            return gtidOverride != null ? gtidOverride : "g" + primaryCommitted;
        }

        @Override
        public List<Boolean> replicaContains(List<String> sets) throws Exception {
            if (replicaDown) throw new Exception("connection refused");
            asked.addAll(sets);
            List<Boolean> result = new ArrayList<>();
            for (String set : sets) result.add(Integer.parseInt(set.substring(1)) <= replicaApplied);
            return result;
        }
    }

    @Test
    void replicaThatKeepsUpServesCatalogReads() {
        for (int i = 0; i < 10; i++) {
            servers.primaryCommitted++;
            servers.replicaApplied++;
            freshness.probe();
            now.addAndGet(200);
        }

        assertThat(freshness.preferredSource()).isEqualTo(Source.REPLICA);
        assertThat(freshness.stalenessMillis()).isEqualTo(200);
    }

    @Test
    void replicaMoreThanMaxLagBehindSendsReadsToThePrimary() {
        freshness.probe();                      // replica has g1 at t=10000
        assertThat(freshness.preferredSource()).isEqualTo(Source.REPLICA);

        for (int i = 0; i < 4; i++) {           // primary moves on, the replica's applier is stopped
            now.addAndGet(200);
            servers.primaryCommitted++;
            freshness.probe();
        }

        assertThat(freshness.stalenessMillis()).isEqualTo(800);
        assertThat(freshness.preferredSource()).isEqualTo(Source.PRIMARY);

        servers.replicaApplied = servers.primaryCommitted;   // applier resumes and catches up
        freshness.probe();
        assertThat(freshness.preferredSource()).isEqualTo(Source.REPLICA);
    }

    @Test
    void lagIsMeasuredFromWhenThePrimaryHadWhatTheReplicaHasNow() {
        freshness.probe();                      // t=10000: g1, replica has it
        now.addAndGet(200);
        servers.primaryCommitted = 2;
        freshness.probe();                      // t=10200: g2, replica still at g1
        now.addAndGet(200);
        servers.primaryCommitted = 3;
        servers.replicaApplied = 2;
        freshness.probe();                      // t=10400: replica now has g2 (observed at 10200), not g3

        assertThat(freshness.stalenessMillis()).isEqualTo(200);
    }

    @Test
    void deadPrimaryLeavesCatalogReadsOnTheReplicaWhateverItsLag() {
        freshness.probe();
        now.addAndGet(5_000);
        servers.primaryDown = true;
        freshness.probe();

        assertThat(freshness.preferredSource()).isEqualTo(Source.REPLICA);
    }

    @Test
    void deadReplicaSendsReadsToThePrimary() {
        freshness.probe();
        servers.replicaDown = true;
        freshness.probe();

        assertThat(freshness.preferredSource()).isEqualTo(Source.PRIMARY);
    }

    @Test
    void neverConfirmedOrGtidOffMeansPrimary() {
        assertThat(freshness.preferredSource()).isEqualTo(Source.PRIMARY);

        servers.gtidOverride = "";
        freshness.probe();
        assertThat(freshness.preferredSource()).isEqualTo(Source.PRIMARY);
    }

    @Test
    void keepsOnlyRecentObservations() {
        servers.replicaApplied = 0;             // replica never catches up
        for (int i = 0; i < 50; i++) {
            servers.primaryCommitted++;
            freshness.probe();
            now.addAndGet(200);
            servers.asked.clear();
        }
        freshness.probe();

        assertThat(servers.asked.size()).isLessThanOrEqualTo(12);   // about 2 s of 200 ms probes
    }
}

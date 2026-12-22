package vn.edu.sales.infrastructure.persistence.replica;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.time.Duration;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.function.LongSupplier;

/**
 * Decides whether a catalog read may go to the replica, with a bounded staleness.
 *
 * <p>Every {@link #probe()} asks the primary for its {@code gtid_executed} and remembers when it asked. It then
 * asks the replica which of the remembered sets it has fully applied. If the newest such set was observed at
 * time {@code t*}, everything the primary committed before {@code t*} is on the replica, so a read from the
 * replica now is at most {@code now - t*} behind. Unlike {@code Seconds_Behind_Source} this has millisecond
 * resolution and does not go blind when no transaction is running.
 *
 * <p>Rules (spec L9, BR-READ-2/3): replica unreachable, GTID off or never confirmed → primary; primary
 * unreachable at the last probe → replica, whatever its lag (reads keep working while the primary is down);
 * otherwise replica only if {@code now - t* <= maxLag}.
 */
public class ReplicaFreshness {
    public enum Source { PRIMARY, REPLICA }

    /** The two questions asked on every probe; the MySQL implementation lives in {@link ReadReplicaConnections}. */
    public interface GtidProbe {
        /** {@code @@GLOBAL.gtid_executed} of the primary. */
        String primaryExecuted() throws Exception;

        /** For each set, whether the replica's {@code gtid_executed} contains it, in the same order. */
        List<Boolean> replicaContains(List<String> gtidSets) throws Exception;
    }

    private static final Logger log = LoggerFactory.getLogger(ReplicaFreshness.class);
    private static final long KEEP_OBSERVATIONS_MS = 2_000;

    private record Observation(long atMillis, String gtidSet) {}

    private final GtidProbe probe;
    private final LongSupplier clock;
    private final long maxLagMillis;
    private final Deque<Observation> observations = new ArrayDeque<>();

    private volatile long confirmedAtMillis = -1;
    private volatile boolean primaryReachable = true;
    private volatile boolean replicaReachable = false;
    private volatile boolean gtidEnabled = true;

    public ReplicaFreshness(GtidProbe probe, Duration maxLag, LongSupplier clockMillis) {
        this.probe = probe;
        this.maxLagMillis = maxLag.toMillis();
        this.clock = clockMillis;
    }

    /** One round of questions; called on a fixed delay by {@link ReadReplicaConnections}. Never throws. */
    public synchronized void probe() {
        long now = clock.getAsLong();
        try {
            String executed = probe.primaryExecuted();
            if (!primaryReachable) log.info("Primary reachable again; catalog reads follow replica lag");
            primaryReachable = true;
            gtidEnabled = executed != null && !executed.isBlank();
            if (gtidEnabled) observations.addLast(new Observation(now, executed));
        } catch (Exception ex) {
            if (primaryReachable) log.warn("Primary unreachable; catalog reads go to the replica: {}", ex.toString());
            primaryReachable = false;
        }
        while (!observations.isEmpty() && observations.peekFirst().atMillis() < now - KEEP_OBSERVATIONS_MS
                && observations.size() > 1) {
            observations.removeFirst();
        }
        if (observations.isEmpty()) {
            checkReplicaAlive();
            return;
        }
        try {
            List<Observation> pending = new ArrayList<>(observations);
            List<Boolean> contained = probe.replicaContains(pending.stream().map(Observation::gtidSet).toList());
            replicaReachable = true;
            for (int i = pending.size() - 1; i >= 0; i--) {
                if (Boolean.TRUE.equals(contained.get(i))) {
                    confirmedAtMillis = Math.max(confirmedAtMillis, pending.get(i).atMillis());
                    // Older observations can never become the newest confirmed one again.
                    while (observations.size() > 1 && observations.peekFirst().atMillis() < pending.get(i).atMillis()) {
                        observations.removeFirst();
                    }
                    break;
                }
            }
        } catch (Exception ex) {
            if (replicaReachable) log.warn("Replica unreachable; catalog reads go to the primary: {}", ex.toString());
            replicaReachable = false;
        }
    }

    private void checkReplicaAlive() {
        try {
            probe.replicaContains(List.of());
            replicaReachable = true;
        } catch (Exception ex) {
            replicaReachable = false;
        }
    }

    public Source preferredSource() {
        if (!replicaReachable) return Source.PRIMARY;
        if (!primaryReachable) return Source.REPLICA;
        if (!gtidEnabled || confirmedAtMillis < 0) return Source.PRIMARY;
        return clock.getAsLong() - confirmedAtMillis <= maxLagMillis ? Source.REPLICA : Source.PRIMARY;
    }

    /** Upper bound of the replica's staleness in ms, or -1 if it was never confirmed. */
    public long stalenessMillis() {
        return confirmedAtMillis < 0 ? -1 : clock.getAsLong() - confirmedAtMillis;
    }
}

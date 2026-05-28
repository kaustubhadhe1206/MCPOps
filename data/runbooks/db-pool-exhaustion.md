# Database connection pool exhaustion

_Maintained by: SRE team_
_Tags: database, connection-pool, postgres_

## Symptom

Service shows high CPU and elevated error rate. Logs contain
"Connection pool exhausted" messages. Often coincides with slow queries.

## Diagnosis steps

1. Check current pool size via `pg_stat_activity` count.
2. Identify long-running queries: queries running > 1s.
3. Check if a recent deploy changed query patterns.
4. Verify pool config matches actual traffic (max_connections, pool_size).

## Fix

1. **Immediate**: scale pool size temporarily (`PGPOOL_MAX=50`).
2. **Short-term**: kill long-running queries blocking the pool.
3. **Permanent**: add an index for the slow query, or move it off the hot path.

## Related metrics

- `pg_pool_in_use`
- `pg_query_duration_p99`
- `api_service_cpu_usage`

# Memory leak in api-service

_Maintained by: SRE team_
_Tags: memory, api-service, oom_

## Symptom

Memory usage climbs steadily over hours, eventually triggering OOMKill.
CPU may also rise as GC pressure increases.

## Diagnosis steps

1. Check heap dump from the pod if available.
2. Look for unbounded caches added in recent deploys.
3. Profile with `py-spy` or equivalent.

## Fix

1. Restart affected pods (immediate).
2. Identify the leaking allocation; usually a cache without eviction.
3. Roll back the introducing deploy if in last 24h.

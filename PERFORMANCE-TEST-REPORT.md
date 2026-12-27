# Performance measurements

Measured on 27 December 2026 on one Windows 11 computer with Docker Desktop. Everything, including the
simulators, ran on it. **This is not evidence of production capacity**: real servers hold far more data and
answer over a network.

## Screens with 50 servers of synthetic history (`backend/tests/scale_test.py`)

5,000 jobs and 150,000 history rows: dashboard 2.7 s (5.1 MB), job list 2.0 s, job detail 85 ms, history 0.27 s.
The job list is not paged.

## Collection with 50 direct connections (`backend/tests/load_test.py`)

25 Veeam and 25 Commvault connections to the two simulators (4 and 3 jobs each), 10 collector threads, 60 s interval.

| Measure | Result |
| --- | --- |
| Adding 50 connections | 8 s |
| First synchronization of all 50 | 15 s |
| All 50 read again | within 65 s |
| Connection list | 66 ms (median of 5) |
| Job list (175 jobs) | 86 ms |
| Worker | peak 157 % CPU (of one core = 100 %), 108 MiB |
| Database | peak 59 % CPU, 172 MiB |
| Web | peak 23 % CPU, 65 MiB |

## Large inventories (50 servers, 5,000 components, 5,000 workloads, 5,000 jobs; median of 3, one user)

| Screen data | Time | Size |
|---|---|---|
| Dashboard | 2.4 s | 5.0 MB |
| Jobs | 1.9 s | 5.0 MB |
| Infrastructure | 0.9 s | 2.1 MB |
| Protected workloads | 0.8 s | 3.4 MB |

These lists are sent whole, not paged, so size and time grow with the estate. Component links in this data are
simple, and no restore points were generated.

## Not measured

Realistic inventories per server, database growth over time, several administrators at once, slow or
unreachable servers at scale.

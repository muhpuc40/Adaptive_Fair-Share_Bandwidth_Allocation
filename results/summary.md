# Phase 4 results

Mean ± sample standard deviation over n runs. The first 5 s of each phase are left out. A = baseline (no meters), B = static 16 Mbps per host, C = adaptive.

Retransmit rate = TCP retransmits / delivered packets, with delivered packets = delivered bytes / 1448. Throughput and delivered bytes are iperf3's per-second counts at the sender.

## Clean runs (15; A: 5, B: 5, C: 5)

### Utilization (% of 80 Mbps) \*

| Phase | A baseline | B static | C adaptive |
|---|---|---|---|
| P1 h1 | 111.7 ± 0.8 (n=5) | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) |
| P2 h1+h2 | 111.8 ± 2.1 (n=5) | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) |
| P3 h1+h2+h3 | 111.4 ± 2.3 (n=5) | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) |
| P4 h1+h3 | 112.9 ± 1.7 (n=5) | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) |
| Whole run 0-60 s | 112.2 ± 1.5 (n=5) | 40.6 ± 0.1 (n=5) | 94.3 ± 0.4 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps). The whole-run row is the mean over all 60 s of a run, including the first seconds of each phase.

### P1 h1

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 1 ± 0 (n=5) | 1 ± 0 (n=5) | 1 ± 0 (n=5) |
| h1 (Mbps) | 89.40 ± 0.67 (n=5) | 15.82 ± 0.16 (n=5) | 75.30 ± 0.59 (n=5) |
| Total (Mbps) | 89.40 ± 0.67 (n=5) | 15.82 ± 0.16 (n=5) | 75.30 ± 0.59 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.7 ± 0.8 (n=5) | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) |
| Jain index | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 9.58 ± 3.66 (n=5) | 0.45 ± 0.10 (n=5) | 1.51 ± 0.15 (n=5) |
| RTT p95 (ms) | 13.25 ± 2.67 (n=5) | 2.43 ± 0.46 (n=5) | 3.36 ± 0.75 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1662.2 ± 44.2 (n=5) | 1978.2 ± 221.1 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 1662.2 ± 44.2 (n=5) | 1978.2 ± 221.1 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.18 ± 0.43 (n=5) | 3.04 ± 0.36 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 12.18 ± 0.43 (n=5) | 3.04 ± 0.36 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 2539.2 ± 55.9 (n=5) | 2950.2 ± 250.1 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.70 ± 0.30 (n=5) | 3.09 ± 0.27 (n=5) |
| CPU busy (%) | 7.8 ± 2.0 (n=5) | 7.2 ± 0.6 (n=5) | 18.9 ± 3.6 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P2 h1+h2

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 2 ± 0 (n=5) | 2 ± 0 (n=5) | 2 ± 0 (n=5) |
| h1 (Mbps) | 81.73 ± 8.21 (n=5) | 15.95 ± 0.14 (n=5) | 38.49 ± 0.31 (n=5) |
| h2 (Mbps) | 7.71 ± 6.62 (n=5) | 15.84 ± 0.06 (n=5) | 38.27 ± 0.64 (n=5) |
| Total (Mbps) | 89.45 ± 1.67 (n=5) | 31.79 ± 0.14 (n=5) | 76.76 ± 0.90 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.8 ± 2.1 (n=5) | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) |
| Jain index | 0.5982 ± 0.0940 (n=5) | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 16.24 ± 0.81 (n=5) | 1.87 ± 1.02 (n=5) | 7.79 ± 1.31 (n=5) |
| RTT p95 (ms) | 19.18 ± 1.17 (n=5) | 6.75 ± 3.14 (n=5) | 15.00 ± 3.48 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1617.0 ± 30.0 (n=5) | 1111.2 ± 348.1 (n=5) |
| h2 retransmits | 0.0 ± 0.0 (n=5) | 1650.6 ± 92.6 (n=5) | 1069.4 ± 255.2 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 3267.6 ± 87.3 (n=5) | 2180.6 ± 554.4 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.75 ± 0.24 (n=5) | 3.34 ± 1.03 (n=5) |
| h2 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.07 ± 0.69 (n=5) | 3.24 ± 0.79 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.91 ± 0.32 (n=5) | 3.29 ± 0.84 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 4949.0 ± 144.6 (n=5) | 2936.8 ± 520.9 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.74 ± 0.35 (n=5) | 2.90 ± 0.51 (n=5) |
| CPU busy (%) | 9.0 ± 2.4 (n=5) | 12.9 ± 4.5 (n=5) | 16.9 ± 3.3 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P3 h1+h2+h3

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 3 ± 0 (n=5) | 3 ± 0 (n=5) | 3 ± 0 (n=5) |
| h1 (Mbps) | 75.83 ± 9.99 (n=5) | 16.01 ± 0.17 (n=5) | 25.80 ± 0.42 (n=5) |
| h2 (Mbps) | 9.92 ± 8.66 (n=5) | 16.01 ± 0.09 (n=5) | 25.95 ± 0.23 (n=5) |
| h3 (Mbps) | 3.36 ± 0.42 (n=5) | 15.84 ± 0.36 (n=5) | 25.82 ± 0.53 (n=5) |
| Total (Mbps) | 89.11 ± 1.86 (n=5) | 47.86 ± 0.48 (n=5) | 77.58 ± 0.98 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.4 ± 2.3 (n=5) | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) |
| Jain index | 0.4561 ± 0.0870 (n=5) | 0.9999 ± 0.0001 (n=5) | 0.9999 ± 0.0001 (n=5) |
| RTT mean (ms) | 17.30 ± 1.51 (n=5) | 2.97 ± 0.64 (n=5) | 8.09 ± 1.29 (n=5) |
| RTT p95 (ms) | 20.77 ± 1.90 (n=5) | 9.12 ± 0.99 (n=5) | 14.39 ± 3.68 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1545.4 ± 91.7 (n=5) | 774.2 ± 75.9 (n=5) |
| h2 retransmits | 0.0 ± 0.0 (n=5) | 1547.4 ± 88.6 (n=5) | 808.8 ± 104.0 (n=5) |
| h3 retransmits | 0.0 ± 0.0 (n=5) | 1510.6 ± 53.7 (n=5) | 716.4 ± 267.2 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 4603.4 ± 118.3 (n=5) | 2299.4 ± 438.2 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.18 ± 0.66 (n=5) | 3.47 ± 0.31 (n=5) |
| h2 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.19 ± 0.60 (n=5) | 3.61 ± 0.46 (n=5) |
| h3 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.05 ± 0.48 (n=5) | 3.22 ± 1.19 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.14 ± 0.20 (n=5) | 3.43 ± 0.64 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 6996.2 ± 183.9 (n=5) | 3238.8 ± 655.3 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.04 ± 0.36 (n=5) | 3.14 ± 0.63 (n=5) |
| CPU busy (%) | 9.7 ± 2.5 (n=5) | 15.5 ± 3.3 (n=5) | 18.4 ± 3.2 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P4 h1+h3

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 2 ± 0 (n=5) | 2 ± 0 (n=5) | 2 ± 0 (n=5) |
| h1 (Mbps) | 82.94 ± 7.34 (n=5) | 15.92 ± 0.10 (n=5) | 38.43 ± 0.32 (n=5) |
| h3 (Mbps) | 7.35 ± 6.26 (n=5) | 15.88 ± 0.19 (n=5) | 38.44 ± 0.33 (n=5) |
| Total (Mbps) | 90.29 ± 1.34 (n=5) | 31.80 ± 0.15 (n=5) | 76.87 ± 0.49 (n=5) |
| Utilization (% of 80 Mbps) \* | 112.9 ± 1.7 (n=5) | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) |
| Jain index | 0.5917 ± 0.0872 (n=5) | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 15.63 ± 0.62 (n=5) | 1.77 ± 0.71 (n=5) | 7.67 ± 0.86 (n=5) |
| RTT p95 (ms) | 18.78 ± 1.08 (n=5) | 6.72 ± 2.43 (n=5) | 15.44 ± 3.04 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1608.8 ± 79.2 (n=5) | 1133.0 ± 258.6 (n=5) |
| h3 retransmits | 0.0 ± 0.0 (n=5) | 1678.6 ± 59.4 (n=5) | 1139.2 ± 193.9 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 3287.4 ± 87.0 (n=5) | 2272.2 ± 419.6 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.70 ± 0.51 (n=5) | 3.41 ± 0.77 (n=5) |
| h3 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.24 ± 0.37 (n=5) | 3.43 ± 0.57 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.98 ± 0.31 (n=5) | 3.42 ± 0.62 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 4891.0 ± 142.5 (n=5) | 3955.2 ± 380.8 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.90 ± 0.37 (n=5) | 4.34 ± 0.43 (n=5) |
| CPU busy (%) | 13.0 ± 12.0 (n=5) | 9.8 ± 2.0 (n=5) | 16.0 ± 3.6 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### C vs B

| Phase | Util. B (%) \* | Util. C (%) \* | Gain (% points) | Jain B | Jain C | Change |
|---|---|---|---|---|---|---|
| P1 h1 | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) | +74.4 | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| P2 h1+h2 | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) | +56.2 | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| P3 h1+h2+h3 | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) | +37.1 | 0.9999 ± 0.0001 (n=5) | 0.9999 ± 0.0001 (n=5) | +0.0000 |
| P4 h1+h3 | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) | +56.3 | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| Whole run 0-60 s | 40.6 ± 0.1 (n=5) | 94.3 ± 0.4 (n=5) | +53.6 | – | – | – |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### Reaction time of C

alloc_s: event to first meter change of the host that joined or stopped. conv_s: event to the end of the first second within 10 % of the new target; a smaller n than runs means it was never reached in the others.

| Event | Host | alloc_s | conv_s | Runs |
|---|---|---|---|---|
| t=0  h1 starts | h1 | 0.91 ± 0.33 (n=5) | 2.2 ± 0.8 (n=5) | 5 |
| t=15 h2 joins | h1 | 0.94 ± 0.33 (n=5) | 3.2 ± 1.1 (n=5) | 5 |
| t=15 h2 joins | h2 | 0.94 ± 0.33 (n=5) | 2.6 ± 1.1 (n=5) | 5 |
| t=30 h3 joins | h1 | 1.16 ± 0.26 (n=5) | 3.4 ± 0.9 (n=5) | 5 |
| t=30 h3 joins | h2 | 1.16 ± 0.26 (n=5) | 3.2 ± 0.4 (n=5) | 5 |
| t=30 h3 joins | h3 | 1.16 ± 0.26 (n=5) | 2.8 ± 1.8 (n=5) | 5 |
| t=45 h2 stops | h1 | 4.19 ± 0.26 (n=5) | 5.0 ± 0.7 (n=5) | 5 |
| t=45 h2 stops | h3 | 4.19 ± 0.26 (n=5) | 7.4 ± 1.5 (n=5) | 5 |

## All runs (15; A: 5, B: 5, C: 5)

### Utilization (% of 80 Mbps) \*

| Phase | A baseline | B static | C adaptive |
|---|---|---|---|
| P1 h1 | 111.7 ± 0.8 (n=5) | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) |
| P2 h1+h2 | 111.8 ± 2.1 (n=5) | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) |
| P3 h1+h2+h3 | 111.4 ± 2.3 (n=5) | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) |
| P4 h1+h3 | 112.9 ± 1.7 (n=5) | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) |
| Whole run 0-60 s | 112.2 ± 1.5 (n=5) | 40.6 ± 0.1 (n=5) | 94.3 ± 0.4 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps). The whole-run row is the mean over all 60 s of a run, including the first seconds of each phase.

### P1 h1

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 1 ± 0 (n=5) | 1 ± 0 (n=5) | 1 ± 0 (n=5) |
| h1 (Mbps) | 89.40 ± 0.67 (n=5) | 15.82 ± 0.16 (n=5) | 75.30 ± 0.59 (n=5) |
| Total (Mbps) | 89.40 ± 0.67 (n=5) | 15.82 ± 0.16 (n=5) | 75.30 ± 0.59 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.7 ± 0.8 (n=5) | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) |
| Jain index | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 9.58 ± 3.66 (n=5) | 0.45 ± 0.10 (n=5) | 1.51 ± 0.15 (n=5) |
| RTT p95 (ms) | 13.25 ± 2.67 (n=5) | 2.43 ± 0.46 (n=5) | 3.36 ± 0.75 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1662.2 ± 44.2 (n=5) | 1978.2 ± 221.1 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 1662.2 ± 44.2 (n=5) | 1978.2 ± 221.1 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.18 ± 0.43 (n=5) | 3.04 ± 0.36 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 12.18 ± 0.43 (n=5) | 3.04 ± 0.36 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 2539.2 ± 55.9 (n=5) | 2950.2 ± 250.1 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.70 ± 0.30 (n=5) | 3.09 ± 0.27 (n=5) |
| CPU busy (%) | 7.8 ± 2.0 (n=5) | 7.2 ± 0.6 (n=5) | 18.9 ± 3.6 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P2 h1+h2

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 2 ± 0 (n=5) | 2 ± 0 (n=5) | 2 ± 0 (n=5) |
| h1 (Mbps) | 81.73 ± 8.21 (n=5) | 15.95 ± 0.14 (n=5) | 38.49 ± 0.31 (n=5) |
| h2 (Mbps) | 7.71 ± 6.62 (n=5) | 15.84 ± 0.06 (n=5) | 38.27 ± 0.64 (n=5) |
| Total (Mbps) | 89.45 ± 1.67 (n=5) | 31.79 ± 0.14 (n=5) | 76.76 ± 0.90 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.8 ± 2.1 (n=5) | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) |
| Jain index | 0.5982 ± 0.0940 (n=5) | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 16.24 ± 0.81 (n=5) | 1.87 ± 1.02 (n=5) | 7.79 ± 1.31 (n=5) |
| RTT p95 (ms) | 19.18 ± 1.17 (n=5) | 6.75 ± 3.14 (n=5) | 15.00 ± 3.48 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1617.0 ± 30.0 (n=5) | 1111.2 ± 348.1 (n=5) |
| h2 retransmits | 0.0 ± 0.0 (n=5) | 1650.6 ± 92.6 (n=5) | 1069.4 ± 255.2 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 3267.6 ± 87.3 (n=5) | 2180.6 ± 554.4 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.75 ± 0.24 (n=5) | 3.34 ± 1.03 (n=5) |
| h2 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.07 ± 0.69 (n=5) | 3.24 ± 0.79 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.91 ± 0.32 (n=5) | 3.29 ± 0.84 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 4949.0 ± 144.6 (n=5) | 2936.8 ± 520.9 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.74 ± 0.35 (n=5) | 2.90 ± 0.51 (n=5) |
| CPU busy (%) | 9.0 ± 2.4 (n=5) | 12.9 ± 4.5 (n=5) | 16.9 ± 3.3 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P3 h1+h2+h3

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 3 ± 0 (n=5) | 3 ± 0 (n=5) | 3 ± 0 (n=5) |
| h1 (Mbps) | 75.83 ± 9.99 (n=5) | 16.01 ± 0.17 (n=5) | 25.80 ± 0.42 (n=5) |
| h2 (Mbps) | 9.92 ± 8.66 (n=5) | 16.01 ± 0.09 (n=5) | 25.95 ± 0.23 (n=5) |
| h3 (Mbps) | 3.36 ± 0.42 (n=5) | 15.84 ± 0.36 (n=5) | 25.82 ± 0.53 (n=5) |
| Total (Mbps) | 89.11 ± 1.86 (n=5) | 47.86 ± 0.48 (n=5) | 77.58 ± 0.98 (n=5) |
| Utilization (% of 80 Mbps) \* | 111.4 ± 2.3 (n=5) | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) |
| Jain index | 0.4561 ± 0.0870 (n=5) | 0.9999 ± 0.0001 (n=5) | 0.9999 ± 0.0001 (n=5) |
| RTT mean (ms) | 17.30 ± 1.51 (n=5) | 2.97 ± 0.64 (n=5) | 8.09 ± 1.29 (n=5) |
| RTT p95 (ms) | 20.77 ± 1.90 (n=5) | 9.12 ± 0.99 (n=5) | 14.39 ± 3.68 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1545.4 ± 91.7 (n=5) | 774.2 ± 75.9 (n=5) |
| h2 retransmits | 0.0 ± 0.0 (n=5) | 1547.4 ± 88.6 (n=5) | 808.8 ± 104.0 (n=5) |
| h3 retransmits | 0.0 ± 0.0 (n=5) | 1510.6 ± 53.7 (n=5) | 716.4 ± 267.2 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 4603.4 ± 118.3 (n=5) | 2299.4 ± 438.2 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.18 ± 0.66 (n=5) | 3.47 ± 0.31 (n=5) |
| h2 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.19 ± 0.60 (n=5) | 3.61 ± 0.46 (n=5) |
| h3 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.05 ± 0.48 (n=5) | 3.22 ± 1.19 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.14 ± 0.20 (n=5) | 3.43 ± 0.64 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 6996.2 ± 183.9 (n=5) | 3238.8 ± 655.3 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.04 ± 0.36 (n=5) | 3.14 ± 0.63 (n=5) |
| CPU busy (%) | 9.7 ± 2.5 (n=5) | 15.5 ± 3.3 (n=5) | 18.4 ± 3.2 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### P4 h1+h3

| Metric | A baseline | B static | C adaptive |
|---|---|---|---|
| Sending hosts | 2 ± 0 (n=5) | 2 ± 0 (n=5) | 2 ± 0 (n=5) |
| h1 (Mbps) | 82.94 ± 7.34 (n=5) | 15.92 ± 0.10 (n=5) | 38.43 ± 0.32 (n=5) |
| h3 (Mbps) | 7.35 ± 6.26 (n=5) | 15.88 ± 0.19 (n=5) | 38.44 ± 0.33 (n=5) |
| Total (Mbps) | 90.29 ± 1.34 (n=5) | 31.80 ± 0.15 (n=5) | 76.87 ± 0.49 (n=5) |
| Utilization (% of 80 Mbps) \* | 112.9 ± 1.7 (n=5) | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) |
| Jain index | 0.5917 ± 0.0872 (n=5) | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) |
| RTT mean (ms) | 15.63 ± 0.62 (n=5) | 1.77 ± 0.71 (n=5) | 7.67 ± 0.86 (n=5) |
| RTT p95 (ms) | 18.78 ± 1.08 (n=5) | 6.72 ± 2.43 (n=5) | 15.44 ± 3.04 (n=5) |
| Ping loss (%) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) | 0.00 ± 0.00 (n=5) |
| h1 retransmits | 0.0 ± 0.0 (n=5) | 1608.8 ± 79.2 (n=5) | 1133.0 ± 258.6 (n=5) |
| h3 retransmits | 0.0 ± 0.0 (n=5) | 1678.6 ± 59.4 (n=5) | 1139.2 ± 193.9 (n=5) |
| Retransmits, all hosts | 0.0 ± 0.0 (n=5) | 3287.4 ± 87.0 (n=5) | 2272.2 ± 419.6 (n=5) |
| h1 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 11.70 ± 0.51 (n=5) | 3.41 ± 0.77 (n=5) |
| h3 retransmit rate (%) | 0.00 ± 0.00 (n=5) | 12.24 ± 0.37 (n=5) | 3.43 ± 0.57 (n=5) |
| Retransmit rate, all hosts (%) | 0.00 ± 0.00 (n=5) | 11.98 ± 0.31 (n=5) | 3.42 ± 0.62 (n=5) |
| Retransmits incl. first 5 s | 0.0 ± 0.0 (n=5) | 4891.0 ± 142.5 (n=5) | 3955.2 ± 380.8 (n=5) |
| Retransmit rate incl. first 5 s (%) | 0.00 ± 0.00 (n=5) | 11.90 ± 0.37 (n=5) | 4.34 ± 0.43 (n=5) |
| CPU busy (%) | 13.0 ± 12.0 (n=5) | 9.8 ± 2.0 (n=5) | 16.0 ± 3.6 (n=5) |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### C vs B

| Phase | Util. B (%) \* | Util. C (%) \* | Gain (% points) | Jain B | Jain C | Change |
|---|---|---|---|---|---|---|
| P1 h1 | 19.8 ± 0.2 (n=5) | 94.1 ± 0.7 (n=5) | +74.4 | 1.0000 ± 0.0000 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| P2 h1+h2 | 39.7 ± 0.2 (n=5) | 96.0 ± 1.1 (n=5) | +56.2 | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| P3 h1+h2+h3 | 59.8 ± 0.6 (n=5) | 97.0 ± 1.2 (n=5) | +37.1 | 0.9999 ± 0.0001 (n=5) | 0.9999 ± 0.0001 (n=5) | +0.0000 |
| P4 h1+h3 | 39.7 ± 0.2 (n=5) | 96.1 ± 0.6 (n=5) | +56.3 | 1.0000 ± 0.0001 (n=5) | 1.0000 ± 0.0000 (n=5) | +0.0000 |
| Whole run 0-60 s | 40.6 ± 0.1 (n=5) | 94.3 ± 0.4 (n=5) | +53.6 | – | – | – |

\* 80 Mbps is the managed capacity, not the link limit. Scenario A can exceed 100 % because it is unmanaged (measured TCP maximum about 89 Mbps).

### Reaction time of C

alloc_s: event to first meter change of the host that joined or stopped. conv_s: event to the end of the first second within 10 % of the new target; a smaller n than runs means it was never reached in the others.

| Event | Host | alloc_s | conv_s | Runs |
|---|---|---|---|---|
| t=0  h1 starts | h1 | 0.91 ± 0.33 (n=5) | 2.2 ± 0.8 (n=5) | 5 |
| t=15 h2 joins | h1 | 0.94 ± 0.33 (n=5) | 3.2 ± 1.1 (n=5) | 5 |
| t=15 h2 joins | h2 | 0.94 ± 0.33 (n=5) | 2.6 ± 1.1 (n=5) | 5 |
| t=30 h3 joins | h1 | 1.16 ± 0.26 (n=5) | 3.4 ± 0.9 (n=5) | 5 |
| t=30 h3 joins | h2 | 1.16 ± 0.26 (n=5) | 3.2 ± 0.4 (n=5) | 5 |
| t=30 h3 joins | h3 | 1.16 ± 0.26 (n=5) | 2.8 ± 1.8 (n=5) | 5 |
| t=45 h2 stops | h1 | 4.19 ± 0.26 (n=5) | 5.0 ± 0.7 (n=5) | 5 |
| t=45 h2 stops | h3 | 4.19 ± 0.26 (n=5) | 7.4 ± 1.5 (n=5) | 5 |

## Runs that are not clean (0)

None.

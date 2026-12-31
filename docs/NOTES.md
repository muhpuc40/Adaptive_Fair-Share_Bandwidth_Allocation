# Notes: measured facts

## Capacity and meters

- The measured TCP maximum of the topology is about 86 Mbps (nominal link rate
  100 Mbps).
- Managed capacity C = 80 Mbps. It is below 86 Mbps, so the meters set the
  shares, not the link.
- Static share: 80 / 5 hosts = 16 Mbps.
- Meter burst: 10000 kbit. From this size up, meters hold TCP within ±3 % at
  10–80 Mbps. With 2000 kbit, h1 got only 58 % of a 20 Mbps target.
- UDP is not used in the Phase 3b and Phase 4 experiments. (Only the calibration
  and one Phase 3a test sent UDP.)

## Environment noise

- On some days/hours, runs showed random unfairness: P3 Jain 0.80–0.96 in
  adaptive and scripted runs. The lagging host had 0 packet loss: its meter and
  the server-link queue dropped nothing in P3.
- At other times the same runs gave P3 Jain 0.996–1.000, and a lone host reached
  75.4–76.5 Mbps.
- Static, fixed meters were always fair.
- Guest CPU was only 4–21 % busy (phase means), so the guest was not out of CPU.
- Consequence: Phase 4 probes the environment before and after the experiments
  (`probe.py`, limit P3 Jain 0.99) and reports clean runs and all runs separately.

Runs kept in this repository. Jain and Mbps are means over 35–45 s; losses and
retransmits cover all of P3 (30–45 s).

| Run | P3 Jain | h3 in P3 (Mbps) | h1 alone (Mbps) | Dropped at meter 3 (bytes) / server queue (packets) | h3 retransmits in P3 |
|---|---|---|---|---|---|
| 14 Dec 2026, adaptive | 0.952 | 15.3 | 76.5 | 0 / 0 | 9 |
| 14 Dec 2026, prewarm | 0.885 | 10.2 | 76.0 | 0 / 0 | 0 |
| 14 Dec 2026, scripted, scale 1.0 | 0.827 | 6.9 | 76.0 | 0 / 0 | 5 |
| 14 Dec 2026, scripted, scale 0.5 | 1.000 | 13.3 | 38.0 | 2356332 / 0 | 1635 |
| 31 Dec 2026, scripted, scale 1.0 (probe) | 1.000 | 24.8 | 75.4 | 34884 / 0 | 24 |

The static fixed-meter runs (`--mode static26`) and the other runs behind the
ranges above were not kept in the repository.

## Reaction of the adaptive controller

- A joining host gets its new rate after about 0.7 s.
- The bandwidth of a host that stops is released after about 3.8 s. The
  controller polls every 1 s and needs 3 quiet polls (`IDLE_POLLS = 3`) before it
  calls a host idle.

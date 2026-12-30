"""
Shared experiment parameters (Phase 3a-fix2 calibration decision).

Used by controllers/static_fair.py, run_phase3a.py and, later, the adaptive
controller, so every scenario manages the same capacity.

Calibration results behind these values (calibrate.py):
  - measured TCP capacity of the topology: about 86 Mbps (not the nominal 100)
  - OVS meters hold TCP within +/-3% at 10-80 Mbps when burst >= 10000 kbit;
    with burst 2000 kbit, h1 only reached 58% of a 20 Mbps target
  -> managed capacity C = 80 Mbps (below 86, so the meters, not the link,
     decide the shares), 5 hosts, static share 80 / 5 = 16 Mbps.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExperimentConfig:
    capacity_mbps: float = 80       # managed capacity C, shared by all hosts
    n_hosts: int = 5                # client hosts h1..h5
    meter_burst_kbit: int = 10_000  # OpenFlow meter burst size

    @property
    def static_share_mbps(self) -> float:
        """Equal share of C per host (Scenario B rate)."""
        return self.capacity_mbps / self.n_hosts

    @property
    def static_share_kbps(self) -> int:
        """Same share in kbit/s, the unit OpenFlow meters use."""
        return int(round(self.static_share_mbps * 1000))


CFG = ExperimentConfig()

# Module-level names for simple imports: `from config import CAPACITY_MBPS`.
CAPACITY_MBPS = CFG.capacity_mbps
N_HOSTS = CFG.n_hosts
METER_BURST_KBIT = CFG.meter_burst_kbit
STATIC_SHARE_MBPS = CFG.static_share_mbps


# ====================================================================== #
# Phase 3b - adaptive idle-bandwidth borrowing (controllers/adaptive.py)
# ====================================================================== #
# The adaptive controller keeps the same per-host meters as static_fair.py
# but changes their rates at run time: hosts that send nothing get a small
# floor, and the bandwidth they leave idle is split among the active hosts.
import os as _os  # noqa: E402  (private: only used to build the log paths)

# How often (seconds) the controller asks the switch for flow counters.
# Every poll is one measurement + one allocation decision.
POLL_INTERVAL_S = 1.0

# EWMA smoothing of the measured offered rate:
#     smoothed = alpha * new_sample + (1 - alpha) * previous_smoothed
# alpha = 0.5 gives the newest sample half the weight; older samples fade out
# by a factor 2 every poll. Smoothing removes jitter in the rate estimate.
EWMA_ALPHA = 0.5

# Which rate the active/idle test looks at: "raw" (this poll's sample) or
# "ewma" (the smoothed value).
#   We use "raw" because of how slowly an EWMA decays: a host that stops
#   sending at 38 Mbps shows 19, 9.5, 4.8, 2.4, 1.2, 0.6, 0.3 Mbps over the
#   next polls, so with alpha 0.5 it takes 7 polls to fall below the 0.5 Mbps
#   threshold and another 2 for IDLE_POLLS, i.e. ~9 s before its bandwidth is
#   released. A joining host is also delayed: its first sample covers only part
#   of a poll, and the EWMA halves it again. The IDLE_POLLS hysteresis
#   below already protects against a single noisy sample, so the raw rate is
#   safe to use. The EWMA is still computed and logged (offered_mbps) as
#   the demand estimate. Set "ewma" to reproduce the slower behaviour.
ACTIVITY_SIGNAL = "raw"

# A host whose offered rate exceeds this (Mbps) is "active" (it wants
# bandwidth). It becomes active on the first poll above the threshold.
ACTIVE_THRESHOLD_MBPS = 0.5

# It is declared idle only after this many consecutive polls below the
# threshold (hysteresis). A short pause, e.g. one quiet poll in
# the middle of a TCP transfer, therefore does not take its bandwidth away.
IDLE_POLLS = 3

# Rate (Mbps) every idle host keeps. It must be above ACTIVE_THRESHOLD_MBPS:
# a host that starts sending again is limited by its meter to the floor, so
# the controller can only see it wake up if the floor lets through more than
# the threshold. With floor <= threshold a woken host could never be detected.
IDLE_FLOOR_MBPS = 1.0

# A new meter rate is sent to the switch only if it differs from the rate
# currently installed by more than this fraction (5 %). This avoids
# needless meter updates for tiny changes.
REALLOC_MIN_CHANGE = 0.05

# Controller output (created fresh on every controller start).
_RESULTS_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                             "results")
ADAPTIVE_LOG_CSV = _os.path.join(_RESULTS_DIR, "adaptive_log.csv")        # one row per poll
ADAPTIVE_EVENTS_CSV = _os.path.join(_RESULTS_DIR, "adaptive_events.csv")  # one row per meter change

# Sanity checks: stop at import time if the parameters contradict each other.
assert ACTIVE_THRESHOLD_MBPS < IDLE_FLOOR_MBPS, (
    "threshold must be below the idle floor, or a throttled idle host that "
    "starts sending again can never be detected as active")
assert N_HOSTS * IDLE_FLOOR_MBPS < CAPACITY_MBPS, (
    "the idle floors alone must not use up the whole capacity")
assert ACTIVITY_SIGNAL in ("raw", "ewma")
assert 0 < EWMA_ALPHA <= 1

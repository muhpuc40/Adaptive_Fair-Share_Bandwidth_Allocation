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

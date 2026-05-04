from __future__ import annotations

import os
from pathlib import Path


def _read_meminfo_kb() -> tuple[int | None, int | None]:
    """Return (MemTotal, MemAvailable) in KiB, or (None, None) if unavailable."""
    total_kb: int | None = None
    avail_kb: int | None = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    total_kb = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kb = int(line.split()[1])
                if total_kb is not None and avail_kb is not None:
                    break
    except (OSError, ValueError, IndexError):
        return None, None
    return total_kb, avail_kb


def _cpu_temp_celsius() -> float | None:
    """Read SoC temperature from Linux sysfs (millidegrees); returns None if unavailable."""
    path = Path("/sys/class/thermal/thermal_zone0/temp")
    try:
        raw = int(path.read_text(encoding="utf-8").strip())
        return raw / 1000.0
    except (OSError, ValueError):
        return None


def format_system_report() -> str:
    """Return a multi-line status string for /sysinfo (loadavg, RAM, CPU temp where supported)."""
    lines: list[str] = ["🖥 System"]

    try:
        la1, la5, la15 = os.getloadavg()
        lines.append(f"Load (1/5/15 min): {la1:.2f}  {la5:.2f}  {la15:.2f}")
    except (AttributeError, OSError):
        lines.append("Load: n/a (needs Linux/Unix)")

    total_kb, avail_kb = _read_meminfo_kb()
    if total_kb is not None and avail_kb is not None and total_kb > 0:
        total_mib = total_kb / 1024
        avail_mib = avail_kb / 1024
        used_pct = 100.0 * (1.0 - (avail_kb / total_kb))
        lines.append(f"RAM: {avail_mib:.0f} MiB free / {total_mib:.0f} MiB total (~{used_pct:.0f}% in use)")
    else:
        lines.append("RAM: n/a")

    temp = _cpu_temp_celsius()
    if temp is not None:
        note = " (high)" if temp >= 70.0 else ""
        lines.append(f"SoC temp: {temp:.1f} °C{note}")
    else:
        lines.append("SoC temp: n/a")

    return "\n".join(lines)

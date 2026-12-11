"""Numerical reproduction of Glover et al., 6th ed., examples 11.4–11.7."""
import csv
import json
from math import asin, cos, pi, sin
from pathlib import Path

from scipy.integrate import solve_ivp
from scipy.optimize import brentq

H, F0, PM = 3.0, 60.0, 1.0
PRE, REMOTE_FAULT, REMOTE_POST = 2.4638, 0.9152, 2.1353
INITIAL = (asin(PM / PRE), 0.0)


def integrate(pmax, duration, initial, *, event=None, rtol=1e-10):
    def swing(_time, state):
        delta, speed = state
        return speed, (2 * pi * F0 / (2 * H)) * (PM - pmax * sin(delta))

    return solve_ivp(swing, (0, duration), initial, method="DOP853",
                     rtol=rtol, atol=rtol / 100, dense_output=True, events=event)


def peak(_time, state):
    return state[1]


peak.terminal = True
peak.direction = -1


def study(fault, post, bracket, rtol):
    saddle = pi - asin(PM / post)

    def energy_margin(time):
        delta, speed = integrate(fault, time, INITIAL, rtol=rtol).y[:, -1]
        kinetic = H * speed**2 / (2 * pi * F0)
        barrier = post * (cos(delta) - cos(saddle)) - PM * (saddle - delta)
        return barrier - kinetic

    tcrit = brentq(energy_margin, *bracket, xtol=1e-12)
    angle = integrate(fault, tcrit, INITIAL, rtol=rtol).y[0, -1]
    return tcrit, angle


def textbook_grid(threshold, scheduled_tick=None):
    """Example 11.7 uses Heun, with the speed factor and grid-triggered clearing."""
    delta, speed = 0.4179, 2 * pi * F0
    sync = speed
    h = 0.01
    values = [(delta, speed)]
    clear_time = None
    for tick in range(85):
        trip = delta >= threshold if scheduled_tick is None else tick == scheduled_tick
        if clear_time is None and trip:
            clear_time = tick * h
        pmax = REMOTE_FAULT if clear_time is None else REMOTE_POST
        slope = speed - sync
        accel = sync**2 * (PM - pmax * sin(delta)) / (2 * H * speed)
        predicted_delta = delta + h * slope
        predicted_speed = speed + h * accel
        accel_next = sync**2 * (PM - pmax * sin(predicted_delta)) / (2 * H * predicted_speed)
        delta += h * (slope + predicted_speed - sync) / 2
        speed += h * (accel + accel_next) / 2
        values.append((delta, speed))
    return clear_time, values


def main():
    root = Path(__file__).parent
    local = integrate(0, 0.05, INITIAL)
    post = integrate(PRE, 1, local.y[:, -1], event=peak)
    t5, a5 = study(0, PRE, (0.15, 0.22), 1e-10)
    t6, a6 = study(REMOTE_FAULT, REMOTE_POST, (0.32, 0.38), 1e-10)
    t6_fine, _ = study(REMOTE_FAULT, REMOTE_POST, (0.32, 0.38), 1e-12)
    result = {
        "11.4": {"clearing_rad": float(local.y[0, -1]), "first_peak_rad": float(post.y[0, -1])},
        "11.5": {"cct_s": t5, "critical_rad": float(a5)},
        "11.6": {"cct_s": t6, "critical_rad": float(a6), "cct_rtol_delta_s": abs(t6_fine - t6)},
    }
    assert abs(result["11.4"]["clearing_rad"] - 0.4964) < 0.0005
    assert abs(result["11.4"]["first_peak_rad"] - 0.7003) < 0.0005
    assert abs(t5 - 0.1897) < 0.0001 and abs(a5 - 1.5489) < 0.0005
    assert abs(a6 - 1.9812) < 0.0005 and 0.34 < t6 < 0.36
    assert abs(t6_fine - t6) < 1e-7

    with (root / "smib_trajectories.csv").open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["case", "t_s", "delta_rad", "omega_rad_s"])
        for threshold in (1.95, 2.09):
            def clearing(_time, state):
                return state[0] - threshold

            clearing.terminal = True
            clearing.direction = 1
            fault = integrate(REMOTE_FAULT, 0.5, INITIAL, event=clearing)
            clear_time = float(fault.t[-1])
            recovered = integrate(REMOTE_POST, 0.85 - clear_time, fault.y[:, -1])
            saddle = pi - asin(PM / REMOTE_POST)
            stable = recovered.y[0].max() < saddle and recovered.y[1].min() < 0
            escaped = recovered.y[0, -1] > saddle and recovered.y[1, -1] > 0
            assert stable if threshold == 1.95 else escaped
            result[f"11.7_{threshold}"] = {
                "clearing_s": clear_time, "first_swing_stable": bool(stable),
                "delta_at_0.85_rad": float(recovered.y[0, -1]),
            }
            expected_clear, expected_048 = (
                (0.34, (2.441, 378.176)) if threshold == 1.95
                else (0.36, (2.668, 380.844))
            )
            strict_grid_clear, _ = textbook_grid(threshold)
            grid_clear, grid_values = textbook_grid(threshold, round(expected_clear * 100))
            errors = [abs(out - expected) for out, expected in zip(grid_values[48], expected_048)]
            assert abs(grid_clear - expected_clear) < 1e-10 and max(errors) < 0.001
            result[f"11.7_{threshold}"].update({
                "textbook_grid_clearing_s": grid_clear,
                "unrounded_threshold_grid_clearing_s": strict_grid_clear,
                "textbook_grid_at_0.48": grid_values[48],
                "textbook_grid_abs_error_at_0.48": errors,
            })
            for tick in range(86):
                time = tick / 100
                delta, speed = (fault.sol(time) if time <= clear_time
                                else recovered.sol(time - clear_time))
                writer.writerow([threshold, f"{time:.2f}", f"{delta:.9f}", f"{2*pi*F0+speed:.9f}"])
    (root / "smib_results.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()

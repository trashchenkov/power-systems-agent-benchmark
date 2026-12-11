"""Reproduce Zhang, EE 653, slides 18–21 (single-phase constant PQ)."""
import cmath
import json
import math


def polar(value):
    return [abs(value), math.degrees(cmath.phase(value))]


def main():
    source = 7200
    z12, z23 = [(0.3 + 0.6j) * feet / 5280 for feet in (3000, 4000)]
    s2, s3 = 1500e3 + 750e3j, 900e3 + 500e3j
    old_v3 = i12 = i23 = 0j
    sweeps = []
    for _ in range(30):
        v2 = source - z12 * i12
        v3 = v2 - z23 * i23
        error = abs(v3 - old_v3) / source
        sweeps.append({"v2_v_deg": polar(v2), "v3_v_deg": polar(v3), "step_pu": error})
        if error < 1e-4:
            break
        old_v3 = v3
        i23 = (s3 / v3).conjugate()
        i12 = (s2 / v2).conjugate() + i23
    else:
        raise RuntimeError("Ladder iteration did not converge")
    # Independently evaluate the power equations at the returned voltages.
    power_error = max(
        abs(v2 * ((source - v2) / z12 - (v2 - v3) / z23).conjugate() - s2),
        abs(v3 * ((v2 - v3) / z23).conjugate() - s3),
    )
    observed = [polar(value) for value in (v2, v3, i12, i23)]
    published = [[7081.0, -0.68], [7019.3, -1.02], [383.4, -28.33], [146.7, -30.07]]
    delta = [[actual - ref for actual, ref in zip(a, b)] for a, b in zip(observed, published)]
    assert all(abs(mag) <= 0.1 and abs(angle) <= 0.01 for mag, angle in delta)
    assert power_error < 30, power_error
    print(json.dumps({"sweeps": sweeps, "i12_a_deg": observed[2], "i23_a_deg": observed[3],
                      "deltas_v_a_deg": delta, "max_power_residual_va": power_error}, indent=2))


if __name__ == "__main__":
    main()

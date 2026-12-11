"""Recalculate selected published settings and a published DFT response."""
import cmath
import math


def compare(label, calculated, published, tolerance):
    delta = calculated - published
    print(f"{label:31} {calculated:11.6f} {published:11.6f} {delta:+11.6f}")
    if abs(delta) > tolerance:
        raise ValueError(f"{label}: difference exceeds {tolerance}")


def bulychev_navolochny():
    # kVA and kV, so the resulting current is in A.
    loads = [(3000, 2.8), (2700, 2.54), (3500, 2.3), (2700, 2.7), (4500, 2.2)]
    voltage_base = 35
    to_high_side = 10 / voltage_base
    # §3.4.7–9: stage III for W1/W2/W33, stage II for W32.
    # Transformer/downstream relay times are boundary inputs.
    cases = [
        ("W32-II", loads[2:], 1.3, 8960, 100, [2], 416.5, 637, 6.4, 4.0, 2.5),
        ("W33-III", loads[:2] + [(1430, 1.2)], 1.2, 8500, 100, [6],
         280.3, 396, 4.0, 6.1, 6.5),
        ("W1-III", loads, 1.3, 11200, 200, [2, 6.5], 668.5, 1022, 5.1, 3.1, 7),
        ("W2-III", loads, 1.3, 12000, 200, [6, 2.5], 668.5, 1022, 5.1, 3.4, 6.5),
    ]
    for name, consumers, margin, fault, ct, downstream, restart_ref, pickup_ref, sec_ref, sensitivity_ref, delay_ref in cases:
        restart = sum(power * factor for power, factor in consumers) / (voltage_base * math.sqrt(3))
        pickup = margin * restart / 0.85
        sensitivity = fault * to_high_side / pickup
        delay = max(downstream) + 0.5
        compare(f"{name} restart A", restart, restart_ref, 0.5)
        compare(f"{name} pickup primary A", pickup, pickup_ref, 1.0)
        compare(f"{name} pickup secondary A", pickup / ct, sec_ref, 0.051)
        compare(f"{name} sensitivity", sensitivity, sensitivity_ref, 0.055)
        compare(f"{name} time s", delay, delay_ref, 1e-12)
        # Independent arithmetic check: solve the admissible pickup interval
        # from the published minimum sensitivity and the reset condition.
        upper = fault * to_high_side / 1.5
        if not pickup <= upper:
            raise ValueError(f"{name}: empty pickup interval")
        print(f"  published pickup minus strict reset bound: {pickup_ref - pickup:+.6f} A")

    cutoffs = [
        ("W32-I", 10300, 3530),
        ("W33-I", 9790, 3360),
        ("W33-II", 4460, 1530),
        ("W1-I", 12900, 4420),
        ("W2-I", 13800, 4730),
    ]
    for name, fault, pickup_ref in cutoffs:
        compare(f"{name} cutoff A", 1.2 * fault * to_high_side, pickup_ref, 5)
    for name, downstream_cutoff, fault, pickup_ref in [
        ("W1-II", 3360, 4980, 4030),
        ("W2-II", 3530, 5100, 4240),
    ]:
        minimum = 1.2 * max(fault * to_high_side, downstream_cutoff)
        compare(f"{name} cutoff A", minimum, pickup_ref, 5)
        print(f"  published cutoff minus strict bound: {pickup_ref - minimum:+.6f} A")
        compare(f"{name} time s", 0.1 + 0.4, 0.5, 1e-12)

    burden = 2 * 0.05 + 2 * 0.8 / 12.5**2 + 0.5 / 2.5**2 + 0.1
    compare("W1/W2 CT burden ohm", burden, 0.29, 0.005)
    compare("W1 CT limit factor", 1.1 * 4420 / 1000, 4.8, 0.065)
    compare("W2 CT limit factor", 1.1 * 4730 / 1000, 5.2, 0.005)


def rzasystems():
    ct = 27
    pickup = 1.5 * 1.1 / ct
    compare("Examples 1/2 pickup A", pickup, 0.061, 0.0005)
    compare("Example 1 sensitivity", 8.6 / (0.061 * ct), 5.22, 0.005)
    compare("Example 2 sensitivity", 4.5 / (0.061 * ct), 2.73, 0.005)
    impedance = 100 * ct / (1.5 * 1.1)
    compare("Example 2 pickup ohm", impedance, 1636, 0.5)
    compare("Example 2 Z sensitivity", impedance * 4.5 / (100 * ct), 2.73, 0.005)

    for name, partial, remainder, setting, minimum_ref, sensitivity_ref in [
        ("PS1", 0.30, 11.70, 0.005, 0.0044, 4.33),
        ("PS2", 0.66, 11.34, 0.010, 0.0098, 2.10),
    ]:
        minimum = 0.4 * partial / ct
        sensitivity = 0.05 * remainder / (ct * setting)
        compare(f"{name} minimum A", minimum, minimum_ref, 0.00005)
        compare(f"{name} sensitivity", sensitivity, sensitivity_ref, 0.005)
        if setting < minimum or sensitivity <= 1.5:
            raise ValueError(f"{name}: published setting is infeasible")
    ps1_delay = 0.5
    ps2_delay = ps1_delay + 0.5
    compare("PS2 time s", ps2_delay, 1, 1e-12)
    head_scale = 0.1 * 10.89 / ct
    head_max = 0.4 * 10.89 / ct
    head_min = 0.05 * 10.89 / ct
    head_dial = (ps2_delay + 0.5) * head_max / head_scale
    compare("L1 reference A", head_scale, 0.04, 0.005)
    compare("L1 max harmonic A", head_max, 0.16, 0.005)
    compare("L1 min harmonic A", head_min, 0.02, 0.005)
    compare("L1 time dial s", head_dial, 6, 1e-12)
    compare("L1 time at max s", head_dial * head_scale / head_max, 1.5, 1e-12)
    compare("L1 time at min s", head_dial * head_scale / head_min, 12, 1e-12)


def shneerson():
    n = 12
    print("q          discrete min/max       closed-form min/max")
    for q in (0, 0.75, 1, 1.25, 2, 2.5, 5.5, 9.5, 11):
        # A real sinusoid contains two complex exponentials. Over arbitrary
        # starting phase the two responses can align or oppose exactly.
        components = [
            abs(sum(cmath.exp(2j * math.pi * (sign * q - 1) * k / n) for k in range(n))) / n
            for sign in (1, -1)
        ]
        geometric = [
            1 if x % n == 0 else abs(math.sin(math.pi * x) / (n * math.sin(math.pi * x / n)))
            for x in (q - 1, -q - 1)
        ]
        direct = abs(components[0] - components[1]), sum(components)
        closed = abs(geometric[0] - geometric[1]), sum(geometric)
        if max(abs(x - y) for x, y in zip(direct, closed)) > 1e-12:
            raise ValueError(f"q={q}: direct sum and geometric form disagree")
        print(f"{q:5.2f}      {direct[0]:.6f} / {direct[1]:.6f}      {closed[0]:.6f} / {closed[1]:.6f}")


def makwana_bhalja():
    # Chapter 3, Appendix B. Geometry/series reactance only.
    line_x = 2 * math.pi * 50 * 1.05678e-3 * 300
    compare("Table 3.1 Xact at 80% ohm", 0.8 * line_x, 79.92, 0.25)
    # Recompute the reported error from the published apparent and true X.
    compare("Table 3.1 +20 deg error %", 100 * (39.45 / 79.92 - 1), -50.64, 0.01)
    compare("Table 3.1 -20 deg error %", 100 * (405.5 / 79.92 - 1), 407.3, 0.15)
    for measured, published in [(19.65, -1.75), (21.4, 7), (23.25, 16.25)]:
        compare("Table 2.1 RF error at 50% %", 100 * (measured / 20 - 1), published, 1e-12)


if __name__ == "__main__":
    print("Quantity                        Calculated   Published       Delta")
    bulychev_navolochny()
    rzasystems()
    makwana_bhalja()
    shneerson()

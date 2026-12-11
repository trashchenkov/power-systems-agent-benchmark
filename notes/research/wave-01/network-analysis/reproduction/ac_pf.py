"""Solve a balanced pi-network with one slack and any number of PV/PQ buses."""
import argparse
import json

import numpy as np
from scipy.optimize import brentq, root


def chapter6(case):
    nominal = solve(case)
    target = [-22.407, -0.597, -2.834, -4.548]
    buses = nominal["buses_vm_angle_p_q"]
    assert max(abs(row[1] - ref) for row, ref in zip(buses[1:], target)) < 0.002
    assert abs(buses[1][0] - 0.834) < 0.0005
    # J24 at flat start is -Im(Y24) when both magnitudes are unity.
    line24 = next(row for row in case["branches"] if row[:2] == [2, 4])
    nominal["initial_j24_pu_per_rad"] = (1 / complex(line24[2], line24[3])).imag

    def at_generation(p_mw):
        state = {**case, "buses": [list(row) for row in case["buses"]]}
        generator = state["buses"][2]
        generator[3] = p_mw / 100 - 0.8
        result = solve(state)
        return result

    bounds = []
    for pair, bracket in (([1, 5], (320, 520)), ([3, 4], (520, 1020))):
        def loading(p_mw):
            flows = at_generation(p_mw)["branches"]
            return next(flow["loading_pct"] for flow in flows if flow["from_to"] == pair)

        pg = brentq(lambda p_mw: loading(p_mw) - 100, *bracket)
        result = at_generation(pg)
        assert max(branch["loading_pct"] for branch in result["branches"]) <= 100 + 1e-7
        bounds.append({"pg3_mw": pg, "limiting_branch": pair,
                       "qg3_mvar": 100 * (result["buses_vm_angle_p_q"][2][3] + 0.4),
                       "vm3_pu": result["buses_vm_angle_p_q"][2][0]})
    q_limit_pg = brentq(lambda mw: at_generation(mw)["buses_vm_angle_p_q"][2][3] - 3.6, 520, 990)
    return {"example_6_11": nominal, "example_6_12_fixed_pv_loading_bounds": bounds,
            "pg3_mw_at_qmax_on_fixed_pv_curve": q_limit_pg}


def solve(case):
    # Bus records: [type, |V| initial/setpoint, angle_deg initial/setpoint, Pnet, Qnet].
    kinds, vm, degrees, p, q = map(np.array, zip(*case["buses"]))
    vm, angles = vm.astype(float), np.deg2rad(degrees.astype(float))
    specified = p.astype(float) + 1j * q.astype(float)
    nonslack = np.flatnonzero(kinds != "slack")
    pq = np.flatnonzero(kinds == "PQ")
    n_angles = len(nonslack)
    ybus = np.zeros((len(vm), len(vm)), dtype=complex)
    branches = []
    for start, end, r, x, b, limit in case["branches"]:
        i, j = start - 1, end - 1
        y = 1 / complex(r, x)
        shunt = 0.5j * b
        ybus[i, i] += y + shunt
        ybus[j, j] += y + shunt
        ybus[i, j] -= y
        ybus[j, i] -= y
        branches.append((i, j, y, shunt, limit))

    def voltage(state):
        vm[pq] = state[n_angles:]
        angles[nonslack] = state[:n_angles]
        return vm * np.exp(1j * angles)

    def mismatch(state):
        v = voltage(state)
        error = specified - v * (ybus @ v).conj()
        return np.r_[error[nonslack].real, error[pq].imag]

    initial = np.r_[angles[nonslack], vm[pq]]
    initial_error = mismatch(initial)
    # J is the derivative of calculated P; mismatch has the opposite sign.
    result = root(mismatch, initial, tol=1e-11)
    residual = np.max(np.abs(mismatch(result.x)))
    if not result.success or residual > 1e-8:
        raise RuntimeError(f"PF failed: {result.message}, mismatch {residual}")
    v = voltage(result.x)
    injection = v * (ybus @ v).conj()
    flows = []
    for i, j, y, shunt, limit in branches:
        s_from = v[i] * ((v[i] - v[j]) * y + shunt * v[i]).conjugate()
        s_to = v[j] * ((v[j] - v[i]) * y + shunt * v[j]).conjugate()
        flows.append({"from_to": [int(i + 1), int(j + 1)], "s_from_pq_pu": [s_from.real, s_from.imag],
                      "s_to_pq_pu": [s_to.real, s_to.imag], "loading_pct": 100 * max(abs(s_from), abs(s_to)) / limit})
    return {"jacobian_order": len(initial), "initial_delta_p_pu": initial_error[:n_angles].tolist(),
            "max_mismatch_pu": residual,
            "buses_vm_angle_p_q": np.column_stack((np.abs(v), np.rad2deg(np.angle(v)), injection.real, injection.imag)).tolist(),
            "branches": flows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("--chapter6", action="store_true", help="Check Glover 6.11 and repeat 6.12")
    args = parser.parse_args()
    with open(args.case, encoding="utf-8") as source:
        case = json.load(source)
    print(json.dumps(chapter6(case) if args.chapter6 else solve(case), indent=2))

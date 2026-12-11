"""Recompute Glover 7.4 and 9.3–9.5 from positive/negative/zero sequence paths."""
import json

import numpy as np


def pairs(values):
    return np.column_stack((np.abs(values), np.angle(values, deg=True))).tolist()


def fault_study():
    vf = 1.05
    xline = 20 / (138**2 / 100)
    corridor = 0.1 + xline + 0.1
    yline = 1 / (1j * corridor)
    zbus = np.linalg.inv(np.diag([1 / 0.15j, 1 / 0.20j])
                         + yline * np.array([[1, -1], [-1, 1]]))
    three_phase = {}
    for k in (0, 1):
        current = vf / zbus[k, k]
        post = vf - zbus[:, k] * current
        line_current = (post[1 - k] - post[k]) * yline
        three_phase[str(k + 1)] = {"fault_line_a_pu_deg": pairs(np.array([current, line_current])),
                                  "bus_v_pu_deg": pairs(post)}
    assert abs(three_phase["1"]["fault_line_a_pu_deg"][0][0] - 9.079) < 0.001
    assert abs(three_phase["2"]["fault_line_a_pu_deg"][0][0] - 7.558) < 0.001

    z0 = 1j * (0.10 + 3 * 0.05)
    z1 = zbus[1, 1]
    z2 = 1j / (1 / 0.21 + 1 / (0.17 + corridor))
    a = np.exp(2j * np.pi / 3)
    transform = np.array([[1, 1, 1], [1, a**2, a], [1, a, a**2]])
    es = np.array([0, vf, 0])
    z = np.diag([z0, z1, z2])
    phase_z = transform @ z @ np.linalg.inv(transform)
    i_slg = vf / (z0 + z1 + z2)
    i_ll = vf / (z1 + z2)
    i_llg = vf / (z1 + z0 * z2 / (z0 + z2))
    base_ka = 100 / (13.8 * np.sqrt(3))
    result = {}
    for name, sequence, constraints, published_ka in [
        ("AG", [i_slg] * 3, [[1, 0, 0]], [24.65, 0, 0]),
        ("BC", [0, i_ll, -i_ll], [[0, 1, -1]], [0, 26.74, 26.74]),
        ("BCG", [-i_llg * z2 / (z0 + z2), i_llg, -i_llg * z0 / (z0 + z2)],
         [[0, 1, 0], [0, 0, 1]], [0, 28.86, 28.86]),
    ]:
        i = transform @ sequence
        v = transform @ (es - z @ sequence)
        # Independently enforce the bolted fault as C Vabc = 0, Iabc = C.T lambda.
        c = np.array(constraints)
        phase_current = c.T @ np.linalg.solve(c @ phase_z @ c.T, c @ transform @ es)
        agreement = float(np.max(abs(i - phase_current)))
        assert agreement < 1e-10 and np.max(abs(c @ v)) < 1e-10
        delta = abs(i) * base_ka - published_ka
        assert np.max(abs(delta)) <= 0.01
        result[name] = {"i012_pu_deg": pairs(sequence), "iabc_ka_deg": pairs(i * base_ka),
                        "vabc_pu_deg": pairs(v), "delta_magnitude_ka": delta.tolist(),
                        "neutral_ka": abs(sum(i)) * base_ka, "phase_method_delta_pu": agreement}
        if name == "BCG":
            line_i012 = np.array(sequence) * [0, 0.2 / (0.15 + corridor + 0.2),
                                              0.21 / (0.17 + corridor + 0.21)]
            motor_i012 = sequence - line_i012
            result[name]["line_138kv_iabc_ka_deg"] = pairs(transform @ line_i012 * base_ka / 10)
            result[name]["motor_13_8kv_iabc_ka_deg"] = pairs(transform @ motor_i012 * base_ka)
    return {"z2bus_sequence_imag_pu": [z0.imag, z1.imag, z2.imag],
            "zbus_positive_imag_pu": zbus.imag.tolist(), "three_phase": three_phase,
            "unsymmetrical_bus_2": result}


if __name__ == "__main__":
    print(json.dumps(fault_study(), indent=2))

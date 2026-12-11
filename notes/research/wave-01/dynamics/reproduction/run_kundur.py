"""Replay and compare Cui et al., section V.C–D, using the ANDES 2.0 case."""
import argparse
import hashlib
import json
from pathlib import Path

import andes
import numpy as np
from scipy.optimize import linear_sum_assignment

CASE_HASH = "f725e03ba12d8207616f68acdd606bbd35e7c4a68f13e66d7db43925adac2ed8"
PAPER_HASH = "342da3b7b709841305ca8d5a6bb5cc45988435a99ae8cb5df4187065ae3831c0"


def verify(path, digest):
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected revision: {path}")


def figure9(path, times):
    import pymupdf

    verify(path, PAPER_HASH)
    # PDF page 8 (1-based), linear axes calibrated on tick marks.
    with pymupdf.open(path) as doc:
        curves = doc[7].get_drawings()
    out = []
    for index in (42, 43, 44, 45):
        segments = curves[index]["items"]
        assert len(segments) > 200 and all(item[0] == "l" for item in segments)
        points = np.array([tuple(segments[0][1]), *(tuple(s[2]) for s in segments)])
        sec = (points[:, 0] - 343.3606567) / 9.73283
        hz = 60 + (332.7896729 - points[:, 1]) / 286.34
        out.append(np.interp(times, sec, hz))
    return np.asarray(out).T


def simulate(case, cache, step):
    ss = andes.load(case, no_output=True, pycode_path=str(cache))
    assert ss.Toggle.dev.v == ["Line_8"] and list(ss.Toggle.t.v) == [2.0]
    assert ss.PFlow.run() and ss.EIG.run()
    cfg = ss.TDS.config
    cfg.tf, cfg.tstep, cfg.fixt, cfg.shrinkt = 20.0, step, 1, 0
    assert ss.TDS.run()
    ts = ss.dae.ts
    assert abs(ts.t[-1] - cfg.tf) < 1e-8
    return ss


def signals(ss, grid):
    ts = ss.dae.ts
    blocks = [ts.x[:, ss.GENROU.omega.a] * 60, ts.x[:, ss.GENROU.delta.a],
              ts.y[:, ss.Bus.v.a]]
    return np.column_stack([np.interp(grid, ts.t, y) for block in blocks for y in block.T])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--paper", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    assert andes.__version__ == "2.0.0"
    case = andes.get_case("kundur/kundur_full.xlsx")
    verify(case, CASE_HASH)
    ss = simulate(case, args.cache.resolve(), 1 / 30)
    fine = simulate(case, args.cache.resolve(), 1 / 120)
    grid = np.linspace(0, 19.9, 1991)
    sig, fine_sig = signals(ss, grid), signals(fine, grid)
    reference = figure9(args.paper, grid)
    # Skip the 100 ms interval around the discontinuity for the pointwise comparison.
    mask = (grid < 1.95) | (grid > 2.05)
    pair = sig[:, [0, 2]]
    error = pair[mask] - reference[mask, 2:]
    modes = ss.EIG.mu[ss.EIG.mu.imag > 0]
    table = np.array([-.192+4.221j, -.657+7.083j, -.653+6.832j])
    cost = abs(table[:, None] - modes[None, :])
    _, columns = linear_sum_assignment(cost)
    report = {
        "speed_tsat_max_abs_hz": np.max(abs(error), axis=0).tolist(),
        "speed_tsat_rmse_hz": np.sqrt(np.mean(error**2, axis=0)).tolist(),
        "speed_andes_paper_max_abs_hz": np.max(abs(pair[mask] - reference[mask, :2]), axis=0).tolist(),
        "speed_refinement_max_abs_hz": np.max(abs((sig-fine_sig)[mask, :4]), axis=0).tolist(),
        "initial_voltage_pu": sig[0, 8:].tolist(),
        "initial_delta_rad": sig[0, 4:8].tolist(),
        "local_modes_vs_ssat": [
            {"real": float(m.real), "imag": float(m.imag),
             "damping_pct": float(-100*m.real/abs(m)),
             "complex_abs_error_per_s": float(abs(m-ref))}
            for m, ref in zip(modes[columns], table)
        ],
    }
    # Research tolerances for the digitized speed signals, not source guarantees.
    assert max(report["speed_tsat_max_abs_hz"]) < 0.015
    assert max(report["speed_tsat_rmse_hz"]) < 0.005
    assert max(report["speed_andes_paper_max_abs_hz"]) < 0.003
    assert max(report["speed_refinement_max_abs_hz"]) < 0.002
    root = Path(__file__).parent
    (root / "kundur_results.json").write_text(json.dumps(report, indent=2) + "\n")
    names = (["t_s"] + [f"g{i}_hz" for i in range(1, 5)]
             + [f"g{i}_delta_rad" for i in range(1, 5)]
             + [f"bus{i}_v_pu" for i in range(1, 11)])
    np.savetxt(root / "kundur_trajectories.csv", np.column_stack((grid, sig)),
               delimiter=",", header=",".join(names), comments="", fmt="%.8f")


if __name__ == "__main__":
    main()

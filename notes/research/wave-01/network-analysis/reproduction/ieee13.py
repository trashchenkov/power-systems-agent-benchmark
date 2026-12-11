"""Compare the IEEE 2004 fixed-tap voltage report with two versions of LineCode 606."""
import argparse
import io
import json
import re
import zipfile
from pathlib import Path

import dss
import numpy as np


def references(archive):
    with zipfile.ZipFile(archive) as source:
        report = source.read("IEEE 13 Node Test Feeder.doc").decode("latin1")
    start = report.index("V O L T A G E   P R O F I L E")
    end = report.index("VOLTAGE REGULATOR DATA", start)
    for row in io.StringIO(report[start:end].replace("\r", "\n")):
        fields = row.split("|")
        bus = fields[0].strip().lower()
        if len(fields) < 4 or not (bus.isdigit() or bus == "rg60"):
            continue
        for phase, field in enumerate(fields[1:4], 1):
            match = re.search(r"([.\d]+)\s+at\s+(-?[.\d]+)", field)
            if match:
                yield bus, phase, *map(float, match.groups())


def run(model, archive, variant):
    ctx = dss.DSS.NewContext()
    ctx.AllowChangeDir = False
    ctx.Text.Command = f'compile "{model.resolve()}"'
    ctx.Text.Command = "set controlmode=off tolerance=1e-9 maxiterations=100"
    circuit = ctx.ActiveCircuit
    for phase, tap in enumerate((1.0625, 1.05, 1.06875), 1):
        ctx.Text.Command = f"edit transformer.reg{phase} taps=[1 {tap}]"
    if variant == "original":
        ctx.Text.Command = (
            "edit linecode.mtx606 rmatrix=(.7982 | .3192 .7891 | .2849 .3192 .7982) "
            "xmatrix=(.4463 | .0328 .4041 | -.0143 .0328 .4463) "
            "cmatrix=(257 | 0 257 | 0 0 257)"
        )
        # Reapplying the LineCode copies the revised primitive into the line.
        ctx.Text.Command = "edit line.692675 linecode=mtx606"
    circuit.Solution.Solve()
    if not circuit.Solution.Converged:
        raise RuntimeError("IEEE 13 OpenDSS PF did not converge")
    rows = []
    for bus, phase, ref_vm, ref_angle in references(archive):
        circuit.SetActiveBus(bus)
        index = list(circuit.ActiveBus.Nodes).index(phase)
        vm, angle = circuit.ActiveBus.puVmagAngle.reshape(-1, 2)[index]
        rows.append({"bus": bus, "phase": phase, "vm_pu": float(vm), "angle_deg": float(angle),
                     "delta_vm_pu": float(vm - ref_vm),
                     "delta_angle_deg": float((angle - ref_angle + 180) % 360 - 180)})
    assert len(rows) == 35, len(rows)
    return {"max_delta_vm_pu": max(abs(r["delta_vm_pu"]) for r in rows),
            "max_delta_angle_deg": max(abs(r["delta_angle_deg"]) for r in rows),
            "rmse_vm_pu": float(np.sqrt(np.mean([r["delta_vm_pu"]**2 for r in rows]))), "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps({variant: run(args.model, args.archive, variant)
                      for variant in ("original", "corrected")}, indent=2))

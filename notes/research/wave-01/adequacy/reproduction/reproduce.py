"""Independent arithmetic for USDA Exhibit D and published PRAS fixtures."""

import csv
import json
from fractions import Fraction as F
from itertools import product
from pathlib import Path


def distribution():
    customers = 1000
    active = previous = interruptions = customer_minutes = 0
    timeline = []
    with Path(__file__).with_name("rus_exhibit_d.csv").open(newline="") as stream:
        for row in csv.DictReader(stream):
            minute, new, restored = (int(row[key]) for key in row)
            assert minute >= previous and restored <= active and new >= 0
            area = active * (minute - previous)
            customer_minutes += area
            interruptions += new
            active += new - restored
            assert 0 <= active <= customers
            timeline.append([minute, active, area])
            previous = minute
    assert active == 0
    # Independent decomposition by completed interruption cohorts.
    assert customer_minutes == 500 * 45 + 300 * 60 + 800 * 20 + 200 * 120
    assert interruptions == 1800 and customer_minutes == 80500
    saidi = F(customer_minutes, customers)
    saifi = F(interruptions, customers)
    caidi = F(customer_minutes, interruptions)
    assert saidi == F("80.5") and saifi == F("1.8")
    assert abs(caidi - F("44.7")) <= F("0.05")
    return dict(customer_minutes=customer_minutes, interruptions=interruptions,
                saidi_min=float(saidi), saifi=float(saifi), caidi_min=float(caidi),
                timeline_min_active_area=timeline)


def availability_paths(hours):
    # The fixture has p(fail | up) = 0.1 and p(repair | down) = 0.9.
    # Both rows of the transition matrix therefore have p(up) = 0.9.
    for states in product((False, True), repeat=hours):
        up_hours = sum(states)
        yield states, F(9, 10) ** up_hours * F(1, 10) ** (hours - up_hours)


def adequacy(system, storage_enabled=True):
    # Independent reconstruction for these fixtures only. All steps are 1 h,
    # storage is initially empty, with 10 MW / 10 MWh and unit efficiencies.
    generation_a, generation_b, load_a, load_b, tie, storage = {
        1: (15, 15, [8], [9], 8, False),
        2: (10, 0, [8, 9], [0, 0], 0, True),
        3: (25, 0, [8, 9], [6, 7], 15, True),
    }[system]
    storage = storage and storage_enabled
    hours = len(load_a)
    paths = list(availability_paths(hours))
    inactive = [((False,) * hours, F(1))]
    results = {key: [F(0)] * hours for key in
               ("lolp", "eue_mwh", "soc_mwh", "lolp_a", "lolp_b", "eue_a_mwh", "eue_b_mwh")}
    weight_sum = F(0)
    for (a, pa), (b, pb), (line, pl), (online, ps) in product(
        paths, paths if generation_b else inactive, paths if tie else inactive,
        paths if storage else inactive,
    ):
        weight = pa * pb * pl * ps
        weight_sum += weight
        soc = 0
        for t in range(hours):
            margin_a = generation_a * a[t] - load_a[t]
            margin_b = generation_b * b[t] - load_b[t]
            limit = tie * line[t]
            flow_ab = min(limit, max(0, margin_a), max(0, -margin_b))
            flow_ba = min(limit, max(0, margin_b), max(0, -margin_a))
            margin_a += flow_ba - flow_ab
            margin_b += flow_ab - flow_ba
            if online[t]:
                if system == 2:
                    charge = min(10 - soc, max(0, margin_a))
                    discharge = min(soc, max(0, -margin_a))
                    margin_a += discharge - charge
                else:
                    surplus_to_b = min(max(0, limit - flow_ab), max(0, margin_a))
                    charge = min(10 - soc, surplus_to_b) if margin_b >= 0 else 0
                    discharge = min(soc, max(0, -margin_b))
                    margin_b += discharge
                    export = min(soc - discharge, limit, max(0, -margin_a))
                    margin_a += export
                    discharge += export
                soc += charge - discharge
            assert 0 <= soc <= 10
            loss_a, loss_b = max(0, -margin_a), max(0, -margin_b)
            for key, value in zip(results, (
                bool(loss_a + loss_b), loss_a + loss_b, soc,
                bool(loss_a), bool(loss_b), loss_a, loss_b,
            )):
                results[key][t] += weight * value
    assert weight_sum == 1
    return dict(results, lolh=sum(results["lolp"]), eue_total_mwh=sum(results["eue_mwh"]))


def verify_pras():
    references = {
        1: {"lolh": "0.19", "eue_total_mwh": "0.647",
            "eue_a_mwh": ["0.314"], "eue_b_mwh": ["0.333"]},
        2: {"lolh": "0.2", "eue_total_mwh": "1.5542",
            "lolp": ["0.1", "0.1"], "eue_mwh": ["0.8", "0.7542"],
            "soc_mwh": ["1.62", "2.2842"]},
        3: {"lolh": "0.320951", "eue_total_mwh": "3.179289",
            "lolp": ["0.19", "0.130951"], "eue_mwh": ["1.94", "1.239289"],
            "eue_a_mwh": ["0.8", "0.781902"], "eue_b_mwh": ["1.14", "0.457387"],
            "soc_mwh": ["6.561", "7.682202"]},
    }
    output = {}
    for system, expected in references.items():
        actual = adequacy(system)
        for key, value in expected.items():
            target = [F(item) for item in value] if isinstance(value, list) else F(value)
            assert actual[key] == target, (system, key, actual[key], target)
        output[f"pras_test_{system}"] = actual
    output["pras_test_2_without_storage_adaptation"] = adequacy(2, False)
    output["pras_test_3_without_storage_adaptation"] = adequacy(3, False)
    return output


if __name__ == "__main__":
    output = dict(rus_exhibit_d=distribution(), **verify_pras())
    print(json.dumps(output, default=float, indent=2, sort_keys=True))

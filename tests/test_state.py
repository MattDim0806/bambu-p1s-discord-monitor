import json
from pathlib import Path

from p1s_monitor.state import StateMerger

FULL = {
    "print": {
        "command": "push_status",
        "gcode_state": "RUNNING",
        "subtask_name": "benchy",
        "gcode_file": "plate_1.gcode",
        "gcode_start_time": "1700000000",
        "mc_percent": 42,
        "layer_num": 87,
        "total_layer_num": 210,
        "mc_remaining_time": 63,
        "nozzle_temper": 219.8,
        "nozzle_target_temper": 220,
        "bed_temper": 55.1,
        "bed_target_temper": 55,
        "print_error": 0,
    }
}


def test_full_report():
    status = StateMerger().apply(FULL)
    assert (status.gcode_state, status.job_name, status.start_time) == ("RUNNING", "benchy", "1700000000")
    assert (status.percent, status.layer, status.total_layers, status.remaining_min) == (42, 87, 210, 63)
    assert (status.nozzle, status.nozzle_target, status.bed, status.bed_target) == (219.8, 220, 55.1, 55)


def test_delta_keeps_old_fields():
    merger = StateMerger()
    merger.apply(FULL)
    status = merger.apply({"print": {"mc_percent": 43}})
    assert (status.percent, status.job_name, status.nozzle) == (43, "benchy", 219.8)


def test_falls_back_to_gcode_file():
    status = StateMerger().apply({"print": FULL["print"] | {"subtask_name": ""}})
    assert status.job_name == "plate_1.gcode"


def test_none_until_state_known():
    assert StateMerger().apply({"print": {"mc_percent": 5}}) is None


def test_ignores_non_status_reports():
    merger = StateMerger()
    before = merger.apply(FULL)
    for report in (
        {"info": {"command": "get_version"}},
        {"system": {"command": "ledctrl"}},
        {"print": {"command": "pause", "gcode_state": "BOGUS"}},
        {"print": "text"},
        [],
    ):
        assert merger.apply(report) is None
    assert merger.apply({"print": {}}) == before


def test_numeric_strings_and_bad_values():
    merger = StateMerger()
    merger.apply(FULL)
    status = merger.apply({"print": {"mc_percent": "50", "layer_num": "x", "bed_temper": None}})
    assert (status.percent, status.layer, status.bed) == (50, 87, 55.1)


def test_waits_for_full_report():
    merger = StateMerger()
    partial = {k: v for k, v in FULL["print"].items() if k != "nozzle_temper"}
    assert merger.apply({"print": partial}) is None
    assert merger.apply({"print": {"nozzle_temper": 200}}).nozzle == 200


def test_reset_requires_full_report_again():
    merger = StateMerger()
    merger.apply(FULL)
    merger.reset()
    assert merger.apply({"print": {"mc_percent": 43}}) is None
    assert merger.apply(FULL).percent == 42


def test_real_printer_sample():
    path = Path(__file__).parent / "fixtures" / "status_sample.json"
    status = StateMerger().apply(json.loads(path.read_text(encoding="utf-8")))
    assert (status.gcode_state, status.start_time, status.nozzle) == ("IDLE", "", 24.6875)

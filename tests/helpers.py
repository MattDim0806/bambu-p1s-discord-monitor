from p1s_monitor.state import PrinterStatus


def status(state="RUNNING", name="A", start="", **changes):
    values = dict(
        gcode_state=state, job_name=name, start_time=start, percent=42, layer=87, total_layers=210,
        remaining_min=63, nozzle=219.8, nozzle_target=220.0, bed=55.1, bed_target=55.0, print_error=0,
    )
    return PrinterStatus(**(values | changes))


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

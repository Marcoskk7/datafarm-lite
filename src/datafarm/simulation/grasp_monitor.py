"""Per-cycle world-Z follow check for a measured, sustained lift."""


class VerticalFollowMonitor:
    """Track displacement from the first lift sample across adjacent segments."""

    def __init__(self, *, max_deficit_m, initial_tcp_z_m, initial_object_z_m):
        self.max_deficit_m = max_deficit_m
        self.initial_tcp_z_m = initial_tcp_z_m
        self.initial_object_z_m = initial_object_z_m

    def measure(self, *, tcp_z_m, object_z_m):
        tcp_rise = tcp_z_m - self.initial_tcp_z_m
        object_rise = object_z_m - self.initial_object_z_m
        return tcp_rise - object_rise

    def exceeded(self, *, tcp_z_m, object_z_m, supported):
        """Return the measured deficit only for a clear, over-limit sample."""
        if supported is not False:
            return None
        deficit = self.measure(tcp_z_m=tcp_z_m, object_z_m=object_z_m)
        return deficit if deficit > self.max_deficit_m else None

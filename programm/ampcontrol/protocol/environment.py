# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Ports, pauses and shared connections. The simulator and the tests use other values."""


class Environment:
    def __init__(self):
        self.cvr_port = 45455
        self.cvr_answer_port = 45454
        self.ipd_port = 50675
        # Waiting time after commands that make the amplifier busy, determined at the amplifiers
        self.cvr_pause_s = 5.0
        self.ipd_pause_s = 3.0
        self.connect_cvr = None
        """Returns the connection to all CVRs. Their answers arrive at one fixed port."""
        self.ipd_listener = None
        """Hears the announcements of the IPDs. None in the simulator."""
        self.is_ending = False
        """The program ends: long jobs stop after the preset slot they are working at."""


environment = Environment()

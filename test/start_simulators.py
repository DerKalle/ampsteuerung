# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Two simulated CVRs and two IPDs: python3 start_simulators.py IPD_PORT,ANSWER_PORT,CVR_PORT

Prints every two seconds what a real amplifier must never get.
"""

import sys
import time

from sample_presets import cvr_settings, ipd_settings
from simulators import CvrSimulator, IpdSimulator, serve_cvr, serve_ipd


def main():
    ipd_port, answer_port, cvr_port = (int(port) for port in sys.argv[1].split(","))
    cvrs = {
        "127.0.0.1": CvrSimulator(cvr_settings(), name="CVR Rack links"),
        "127.0.0.2": CvrSimulator(cvr_settings(), name="CVR Rack rechts"),
    }
    ipds = {
        "127.0.0.3": IpdSimulator(ipd_settings(), name="IPD Delay"),
        "127.0.0.4": IpdSimulator(ipd_settings(), name="IPD Monitore"),
    }
    for ip, simulator in cvrs.items():
        serve_cvr(simulator, ip, cvr_port, answer_port)
    for ip, simulator in ipds.items():
        serve_ipd(simulator, ip, ipd_port)
    while True:
        violations = [simulator.violations for simulator in (*cvrs.values(), *ipds.values())]
        print(violations if any(violations) else "ok", flush=True)
        time.sleep(2)


if __name__ == "__main__":
    main()

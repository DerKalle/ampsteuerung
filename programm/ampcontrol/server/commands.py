# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""All commands of the page (POST requests). Every command gets the request as a dictionary."""

import time

from ..control.controller import finite_number
from ..errors import UserError
from ..formats.library import BACKUP_FORMAT
from ..protocol.ipd.observer import POWER_ON_COMMAND, STANDBY_COMMAND
from . import amp_actions, library, paths

_PRESENT_S = 5
_MUTE_MODES = ("vorher", "stumm", "preset")


class Commands:
    def __init__(self, app):
        self._app = app
        self._rig = app.rig
        self._jobs = app.jobs
        self._simple = self._list_simple_commands()
        self._answering = self._list_answering_commands()
        self._amp_jobs = self._list_amp_jobs()

    def _list_simple_commands(self):
        """Commands without a useful answer."""
        network = self._app.network
        controller = self._rig.controller
        return {
            "/setzen": self._set_value,
            "/power": self._switch_ipd,
            "/anlage/weg": self._remove_amp,
            "/anlage/ip": self._add_amp,
            "/netz": lambda r: network.switch(bool(r["an"])),
            "/gruppe/eq": lambda r: controller.change_group_eq(r["gruppe"], r),
            "/gruppe/gain": lambda r: controller.set_group_gain(r["gruppe"], r["wert"]),
            "/gruppe/balance": lambda r: controller.set_group_balance(r["gruppe"], r["wert"]),
            "/gruppe/eingang": lambda r: controller.enable_input_eq(r["gruppe"]),
            "/gruppe/mute": lambda r: controller.mute_group(r["gruppe"], bool(r["an"])),
            "/gruppe/name": lambda r: controller.rename_group(r["gruppe"], str(r["neu"])),
            "/gruppen": lambda r: controller.set_groups(r["gruppen"]),
            "/alles/stumm": lambda r: controller.mute_all() if r["an"] else controller.open_again(),
            "/sperre": lambda r: controller.set_keeps_own_values(bool(r["an"])),
            "/nachsenden": lambda r: controller.send_eq_again(),
            "/stand/speichern": lambda r: controller.save_state(r["name"]),
            "/pruefen": lambda r: library.check_preset(r["preset"]),
        }

    def _list_answering_commands(self):
        controller = self._rig.controller
        live = self._app.live
        return {
            "/stand/vergleich": lambda r: {"zeilen": controller.compare_state(r["name"])},
            "/stand/laden": self._load_state,
            "/undo": self._undo,
            "/anlage/suchen": self._search,
            "/bib/einlesen": library.import_zip,
            "/bib/laden": library.open_stored,
            "/bib/box": library.save_box,
            "/bib/speichern": library.save,
            "/speichern": library.download,
            "/laden": library.open_uploaded,
            "/messung/speichern": library.save_measurement,
            "/messung/loeschen": library.remove_measurement,
            "/neu": library.create_neutral,
            "/wandeln": library.convert,
            "/wandeln/preset": library.convert_preset,
            "/live/start": live.start,
            "/live/doc": live.read,
            "/live/setzen": live.write,
            "/live/ende": live.end,
            "/amps": self._start_search,
        }

    def _list_amp_jobs(self):
        return {
            "/amp/lesen": self._read,
            "/amp/namen": self._read_names,
            "/amp/platz": self._load_slot,
            "/amp/strom": self._switch_power,
            "/amp/geraet": self._change_device,
            "/amp/sichern": self._back_up,
            "/amp/zurueck": self._restore,
            "/amp/senden": self._send,
            "/amp/speichern": self._save_slot,
        }

    def run(self, path, request):
        """Returns the answer. Raises UserError with a text for the user."""
        if path in self._simple:
            self._simple[path](request)
            return {"ok": True}
        if path in self._answering:
            return self._answering[path](request)
        if path in self._amp_jobs:
            return self._start_amp_job(path, request)
        raise UserError("unbekannter Befehl")

    # ---------- Overview ----------

    def _require_amp(self, request):
        amp = self._rig.find_by_id(request.get("amp"))
        if not amp:
            raise UserError("Endstufe gibt es nicht")
        return amp

    @staticmethod
    def _require_free(amp):
        if amp.is_borrowed:
            raise UserError("An der Endstufe läuft gerade ein Auftrag aus dem Setup")

    def _set_value(self, request):
        self._require_free(self._require_amp(request))
        name = str(request.get("p"))
        if not name.startswith(("gain/", "mute/")):
            raise UserError("nur Pegel und Mute, EQ geht über die Gruppen oder das Setup")
        value = finite_number(request.get("wert"))
        self._rig.controller.set_value(request["amp"], name, value)

    def _switch_ipd(self, request):
        amp = self._require_amp(request)
        self._require_free(amp)
        if amp.amp_type != "IPD":
            raise UserError("Die CVR schaltet über einen Auftrag")
        amp.command = POWER_ON_COMMAND if request.get("an") else STANDBY_COMMAND

    def _remove_amp(self, request):
        amp = self._require_amp(request)
        if amp.last_seen and time.perf_counter() - amp.last_seen < _PRESENT_S:
            raise UserError("Diese Endstufe ist gerade da. Entfernen geht nur, wenn sie fehlt")
        self._rig.remove(amp)

    def _add_amp(self, request):
        self._rig.add_by_hand(*amp_actions.parse_address(request))

    def _search(self, _):
        self._rig.search()
        return {"ok": True, "fehler_suche": self._rig.search_fault}

    def _start_search(self, _):
        def search(report):
            report("Suche Amps im Netz", 0.3)
            self._rig.search_thoroughly()
            found = [
                {"amp": amp.amp_type, "ip": amp.ip, "name": self._rig.name_of(amp)}
                for amp in self._rig.amps
                if amp.last_seen
            ]
            fault = self._rig.search_fault
            return {"amps": found + ([{"fehler": fault}] if fault else [])}

        return self._jobs.start(search)

    # ---------- Undo and saved states ----------

    def _undo(self, request):
        text = self._rig.controller.undo(request.get("nr"), request.get("gefragt") or [])
        return {"ok": True, "text": text}

    def _load_state(self, request):
        """If the state is different now from what the page showed, it gets the new list."""
        new_lines = self._rig.controller.load_state(request["name"], request.get("zeilen"))
        return {"ok": True} if new_lines is None else {"ok": False, "zeilen": new_lines}

    # ---------- Jobs at one amplifier ----------

    def _start_amp_job(self, path, request):
        if self._app.live.is_live(request.get("ip")):
            raise UserError("Diese Endstufe ist gerade live im Setup. Bitte erst Live beenden.")
        address = amp_actions.parse_address(request)
        action, parameters, result_name = self._amp_jobs[path](request)

        def work(report):
            result = amp_actions.run(self._rig, address, action, report, **parameters)
            return {result_name: result} if result_name else result

        return self._jobs.start(work)

    # Each of these returns (action, its parameters, name of the result in the answer or None)

    @staticmethod
    def _read(_):
        return "read", {}, "preset"

    @staticmethod
    def _read_names(_):
        return "read_names", {}, "namen"

    @staticmethod
    def _load_slot(request):
        return "load", {"slot": int(request["platz"]), "mute": "stumm"}, None

    @staticmethod
    def _switch_power(request):
        turn_on = request.get("an")  # None: only read
        return "power", {"turn_on": None if turn_on is None else bool(turn_on)}, None

    @staticmethod
    def _change_device(request):
        parameters = {"name": request.get("name"), "lock": request.get("sperre")}
        return "device", parameters, None

    @staticmethod
    def _back_up(_):
        return "back_up", {"folder": str(paths.AMP_BACKUPS)}, None

    @staticmethod
    def _restore(request):
        backup = paths.read_json(paths.resolve(request["pfad"]))
        slots = [int(slot) for slot in request["plaetze"]]
        is_backup = backup.get("format") == BACKUP_FORMAT
        if not is_backup or not slots or any(str(slot) not in backup["plaetze"] for slot in slots):
            raise UserError("Bitte Plätze aus der Sicherung wählen")
        return "restore", {"backup": backup, "slots": slots}, None

    @staticmethod
    def _require_matching_preset(request):
        preset = request["preset"]
        if preset["amp"] != request["amp"]:
            raise UserError(
                f"Das ist ein {preset['amp']}-Preset, die Endstufe ist eine {request['amp']}. "
                "Bitte vorher umrechnen."
            )
        library.check_preset(preset)
        return preset

    def _send(self, request):
        preset = self._require_matching_preset(request)
        if request.get("mute") not in _MUTE_MODES:
            raise UserError("Mute-Auswahl fehlt")
        # Without this list, like from an older page, every risk is refused
        agreed = [str(risk) for risk in request.get("ja") or []]
        parameters = {"preset": preset, "mute": request["mute"], "agreed_risks": agreed}
        return "send", parameters, None

    def _save_slot(self, request):
        parameters = {
            "preset": self._require_matching_preset(request),
            "slot": int(request["platz"]),
            "name": str(request["name"]),
            "replaced_name": request.get("ueberschreiben"),
        }
        return "save", parameters, None

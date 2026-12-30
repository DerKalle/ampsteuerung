# Guidelines for contributors and coding agents

Ampsteuerung controls real power amplifiers. A wrong value can destroy loudspeakers, so correctness
and readability come before speed and cleverness. These rules apply to humans and AI agents alike.

## Language

- **Code is English:** names, comments, docstrings, test names, commit messages.
- **The user interface is German**, short, and understandable without prior knowledge. The same goes
  for `README.md`, `LIESMICH.txt` and `AENDERUNGEN.md`.
- Amplifiers are feminine in German texts: *die Endstufe, die CVR, die IPD*. Write *Endstufe* in
  sentences; *Amps* is fine as a short plural.
- Existing German names in protocol data, stored files and HTTP routes are part of a format. Do not
  rename them without a migration (see *Compatibility*).

## Clean code

- Use names that say what a thing is: `inputEqBypassed`, not `ea`. Single letters only for loop
  indices and well-known math (`q`, `f`, `x`/`y`).
- One function, one job. Aim for 30 lines or fewer; split at 50.
- One statement per line, at most 100 characters per line.
- Return early instead of nesting. No more than three levels of indentation in a function.
- No duplicated logic. Constants with a meaning get a name, including protocol codes and offsets.
- Comments explain *why*: hardware behaviour, measured facts, safety reasons. Do not repeat the code.
- Delete dead code. Never swallow an exception without a comment that says why it is safe.

## Structure

| Folder | Content |
|---|---|
| `programm` | the program, Python standard library only (3.8 or newer) |
| `programm/ampcontrol/formats` | preset files, checks and conversion between the amplifiers |
| `programm/ampcontrol/protocol` | packets, connections, device jobs, observation, recording |
| `programm/ampcontrol/control` | groups, undo, saved states |
| `programm/ampcontrol/server` | web server, jobs, preset library, access |
| `programm/ui` | styles and scripts of the user interface, no framework, no build step |
| `test` | tests with simulated amplifiers, `t_protocol.py` with a virtual clock |
| `web` | public demo and download page, built by `web/build.py`; never edit `web/neu` by hand. The workflow `upload.yml` brings it to the web server when a release is published |
| `pakete`, `android`, `flake.nix` | packaging |

- Protocol code, control logic and user interface stay separate.
- Every function the user can see must also work in the demo (`web/demo`).

## Safety rules for amplifiers

- Never send firmware, factory reset, "delete all", network or password commands.
- Back up a preset before overwriting it, and read values back after writing.
- Nothing may unmute an output or raise a level by itself. More than +6 dB asks the user first.
- One dialog per action. Actions that can be undone do not ask.
- Do not send malformed packets to an amplifier; test those cases against the simulator only.

## Compatibility

Groups, settings and the preset library of existing installations must keep working. A change to a
stored format needs a migration and a test that loads an old file.

## Before you open a pull request

```sh
ruff check . && ruff format --check .   # Python
npm ci && npm run lint                  # JavaScript, CSS, HTML
for t in test/t_*.py; do python3 "$t" || break; done
```

- The tests of the user interface need Playwright and Chrome, `t_demo.py` also `python3 web/build.py`.
- Do not switch off checks for single files or lines without a comment that says why.
- Keep refactoring and behaviour changes in separate commits.
- A bug fix comes with a test that fails without it.
- Never commit private presets, passwords, keys, e-mail, MAC or real IP addresses.
- Changes to the amplifier protocol are tested on a real amplifier before a release.

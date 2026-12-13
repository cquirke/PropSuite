# PropSuite — Team Propulsion Workbench

> ⚠️ **Version 0 — rough prototype (build 0.3).** A concept for the team to react to, not a finished tool.
> Expect bugs, placeholder values and first-order models. Nothing in it is validated, and no result should be used
> for a go/no-go decision. **Your feedback is the point of this release.**

PropSuite is the propulsion piece of our **digital twin**. CAD, Ansys, MATLAB and Excel stay where they are; PropSuite
is where their propulsion numbers meet our flight data, to answer one question: **how close did the motor we flew
come to the motor we predicted, and why?**

**Why:** everything in one place (motor, vehicle, every flight log, notes, assumptions in one project file) ·
propulsion vs flight performance with PASS/FAIL · observe and simulate the motor (openMotor engine built in,
OpenRocket import, what-if faults) · revisions tracked (every input tagged user / AI / placeholder) · easier roll-over
to new members (built-in tutor).

## What's in the repo
| Path | What it is |
|---|---|
| `propsuite/` | The app (includes the openMotor 0.6.2 engine in `propsuite/vendor/openmotor`) |
| `projects/demo_M2500T_Exodus_FLIGHT02.psproj` | Demo project: AeroTech M2500T (.ric), Exodus 2.5 (.ork) and the FLIGHT02 log, all embedded in one file |
| `setup.bat`, `PropSuite.bat`, `run_app.py`, `requirements*.txt` | Install and start |

## Install (Windows, about 10 minutes)
1. Install **Python 3.12 or newer** from [python.org](https://www.python.org/downloads/) — tick *"Add python.exe to PATH"*.
2. Get the code: green **Code** button → *Download ZIP* (unzip it), or clone the repo.
3. Double-click **`setup.bat`** once (creates a private `.venv` and installs everything; takes a few minutes).
4. Double-click **`PropSuite.bat`** to start.
5. Home → **Open demo project** (or File → Open → `projects/demo_M2500T_Exodus_FLIGHT02.psproj`).
   The demo opens as an untitled copy — use *Save As* to keep your own version.

Mac/Linux: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python run_app.py`

## Turn on the AI (free, optional)
Make a free key at **OpenRouter** (<https://openrouter.ai/keys>, recommended) or **Google Gemini**
(<https://aistudio.google.com/apikey>). In PropSuite: **Help → Preferences → AI provider**, paste the key,
**Test connection and list models**, **Save**.

Keys stay on your computer (`%APPDATA%\PropSuite\settings.json`), never in project files or the repo. **Never post a
key in a chat, an issue or a commit.** Free tiers have daily limits (OpenRouter: 50 requests/day). The AI explains,
reviews pages and drafts reports — **it can never change your inputs**, only point you to the field ("Take me there").

## Trying it out (30–45 minutes)
1. **Open demo project.** Did it load and run?
2. **Motor design & simulation:** M2500T thrust/pressure; change a core diameter, **Ctrl+R**; try **Import .ric**
   with one of your openMotor files. Do the numbers match openMotor?
3. **Flight logs & data quality:** FLIGHT02 altitude, velocity, events. Which flight-computer exports do we have?
4. **Trajectory & vehicle:** 1-DOF, RocketPy and OpenRocket vs the flight. Would you trust it?
5. **Propulsion assessment:** the scorecard says FAIL — grey italic inputs are placeholders nobody recorded. What
   tolerances should we use, and what should we record on launch day?
6. **Models** (nozzle, thermal, structural, vibration): useful now, or noise?
7. **Ask AI:** "Why does a BATES grain give a neutral thrust curve?", then "Change the throat diameter to 25 mm"
   (it should refuse and offer *Take me there*).
8. **View → Extended Report (AI-written):** AIAA or APA, then **Download** as Word.

Then answer, in a GitHub issue or the Teams thread:
**(1)** Would you use this, and for what? **(2)** Most confusing thing? **(3)** Anything wrong (physics, numbers,
terminology)? **(4)** The one feature that would make it worth using next semester? **(5)** A Phase 1 task you'd own?

## Plan
| Phase | Goal | Main tasks |
|---|---|---|
| **0 — Prototype** *(now)* | Show the workflow, get reactions | This build |
| **1 — Trust the numbers** | One past flight assessed end-to-end with real inputs, and the team agrees with the result | Collect all past flight logs + metadata; launch-day as-built checklist (grain masses, temperatures, pad conditions); verify Blue Raven / Featherweight imports on real files; certified thrust curves for motors we've flown; agree PASS/FAIL tolerances |
| **2 — Better simulation** | Predictions with uncertainty bands that bracket what we fly | Motor–trajectory coupling; Monte Carlo uncertainty; temperature conditioning; fault signatures vs flight data; check screening models against Ansys |
| **3 — Digital-twin hub and hand-off** | A new member goes from install to a flight assessment in one sitting | CAD mass/geometry import; Ansys loads/results; MATLAB scripts as plugins; Excel templates; guided lessons; installer |

Tasks stay small — one per person. Feedback on Version 0 decides the Phase 1 list.

## Known limitations (Version 0)
FLIGHT02's verdict is provisional (as-built data was never recorded) · the FLIGHT02 board has no time column (4 Hz is
estimated) · Blue Raven / Featherweight importers are untested on real exports · engineering models are
screening-level · plots stay SI in Imperial mode · AI output depends on the free model and must be reviewed.

## Licence
PropSuite includes **openMotor 0.6.2 motorlib** © Andrew Reilley and contributors
(<https://github.com/reilleya/openMotor>, GPL-3.0) in `propsuite/vendor/openmotor` — unchanged except that its
Cython perimeter routine is replaced by an equivalent NumPy version. PropSuite is therefore distributed under the
**GNU GPL v3** ([LICENSE](LICENSE)). The demo project contains team data (flight log, OpenRocket design): keep the
repository **private** to the team.

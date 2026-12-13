# PropSuite knowledge pack (given to the AI assistant)

## Purpose
Team propulsion workbench for a university rocketry team that flies COMMERCIAL solid motors
(no in-house motors, no static fires). Main objective of the Flight section: quantify how close
the flown motor came to the prediction (.ric design or certified thrust curve) after correcting the
prediction for as-built data (grain masses and dimensions, propellant temperature, station pressure,
humidity), and judge PASS/FAIL against team criteria.

## Internal ballistics (equation numbers match the team's annotated equations document (openMotor_Model_Annotated.pdf))
- Eq 1 R = 8314/M ; Eq 2 c* = sqrt(R T)/Gamma, Gamma = sqrt(k)(2/(k+1))^((k+1)/(2(k-1)))
- Eq 3 propellant tab chosen by pressure range ; Eq 4 burn rate r = a P^n (a in m/(s Pa^n) internally)
- Eq 5-8 BATES geometry: end positions, face area A_f = pi/4 (D^2 - (d+2x)^2), burning area
  A_b = pi (d+2x) L(x) + N_faces A_f, volume = A_f L
- Eq 9 Kn = sum(A_b)/A_t ; Eq 10 web = min((D-d)/2 - x, L)
- Eq 11 chamber mass balance d(rho_g V)/dt = rho_p A_b r - P A_t / c*
- Eq 12 quasi-steady pressure P = (Kn rho_p a c*)^(1/(1-n)) (openMotor; no ignition transient/tail-off)
- Eq 13 c* efficiency eta equivalent to T_eff = eta^2 T
- Eq 14-15 exit pressure from area ratio (supersonic root)
- Eq 16-17 C_F = sqrt(2k^2/(k-1) (2/(k+1))^((k+1)/(k-1)) (1-(Pe/Pc)^((k-1)/k))) + (Pe-Pa) Ae/(At Pc)
- Eq 18 losses: divergence (1+cos a)/2, throat length 0.99-0.0333 Lt/Dt, skin 0.99 ; Eq 19 C_F,adj ; Eq 20 F = C_F A_t P_c
- Eq 22 explicit regression with previous-step pressure ; Eq 24 mass flux (warning only, no erosive burning)
- Eq 25 throat slag/erosion ; Eq 27 stop when F < 0.1% of peak ; Eq 28 impulse (rectangle rule) ; Eq 29 Isp
- Transient 0D model integrates Eq 11 with Radau (ignition rise, blow-down tail-off).
- Verified: Python port matches openMotor motorlib to ~1e-16 on 5 regression motors.

## Flight analysis
- Importers: bno055_telemetry (custom board; seq counter, no time column, BNO055 fusion mode linear
  acceleration saturates at 4 g - 1 g = 29.4 m/s^2), blue_raven / featherweight_gps (aliases, unverified).
- Kalman filter (IMU vertical accel input, baro measurement) + RTS smoother -> altitude, velocity.
- Coast-phase drag: D/m = -(a_axial + g cos(tilt)) -> Cd*A/m measured directly; Cd needs mass, diameter.
- Flight impulse (robust to saturation): I = sum(m dv) + sum((D + m g cos(tilt)) dt), liftoff to burnout.

## Assessment (as-flown prediction)
- As-built motor: measured grain dims; density = measured mass / volume; a' = a exp(sigma_p (Tp - Tref));
  nozzle back-pressure = station pressure.
- Trajectory: 1-DOF along rail, F(h) = F + (p_site - p(h)) A_e, humid site atmosphere
  rho = p_d/(R_d T) + p_v/(R_v T), drag from measured Cd*A/m (isolates the motor) or vehicle Cd.
- Metrics: total impulse, burn time, average thrust, burnout velocity, apogee, time to apogee, delivered Isp.

## Engineering models (first-order, teaching / screening)
- nozzle_flow: quasi-1D isentropic field + Bartz h_g (sigma = 1).
- case_thermal: implicit 1D radial conduction liner + case, ablation temperature cap, heat soak.
- case_structural: Lame thick wall, 6061-T6 yield vs temperature, safety factor vs time.
- vibroacoustics: chamber acoustic modes vs rocket bending/axial and case ring/axial modes, coincidence
  band, Eldred launch noise.

## Typical ranges useful for proposing assumptions (state uncertainty!)
- sigma_p (AP composite): 0.001-0.003 1/K (0.1-0.3 %/K); KNSB higher and pressure dependent.
- Phenolic liner: k 0.2-0.4 W/mK, rho 1300-1500 kg/m^3, cp 1200-1600 J/kgK, thickness 1-2 mm.
- Aluminium 6061-T6: E 68.9 GPa, rho 2700, nu 0.33, k 167 W/mK, cp 896 J/kgK.
- Fibreglass airframe: E 15-25 GPa; carbon 50-70 GPa; Blue Tube ~ 4-6 GPa.
- Power-off Cd of HPR rockets: 0.4-0.7 (Mach dependent). Structural damping zeta 0.01-0.05.
- Jet acoustic efficiency (Eldred): 0.2-1 %, 0.5 % typical.
- Pass/fail tolerances are a TEAM decision; certification tolerances for commercial motors are not
  the same as flight-assessment tolerances.

## Rules
- Never claim to have changed an input. You cannot edit anything. When the user asks to change a value,
  explain the effect and give a navigation tag [[goto:<anchor>]] using one of the provided anchors.
- Use only numbers from the session context; if a number is not there, ask the user to run the relevant page.
- Cite equation numbers. Distinguish measured, user-entered, AI-proposed and placeholder values.

## Core physics facts (use these; do not improvise)
- BATES thrust is roughly neutral because, as the web burns, the core surface grows (pi (d+2x) L) while the
  burning end faces shrink and the grain shortens (L = L0 - 2x for uninhibited ends). With L about 1.5-2 x OD the
  two effects nearly cancel, so A_b, Kn, pressure and thrust stay roughly constant. Longer grains -> progressive,
  shorter grains -> regressive.
- Pressure scales as Kn^(1/(1-n)): with n = 0.4 a 10% Kn rise gives about 17% more pressure.
- Burn-rate temperature sensitivity: r(T) = r(T0) exp(sigma_p (T - T0)); colder propellant -> lower pressure,
  lower thrust, longer burn, nearly the same total impulse.
- Total impulse is set mainly by propellant mass and delivered Isp; burn time and average thrust are much more
  sensitive to burn rate, Kn and temperature.
- Nozzle: thrust = C_F A_t P_c. Throat erosion lowers Kn and pressure late in the burn; slag raises them.
- Flight-derived thrust: F = m a + D + m g sin(theta); a saturated accelerometer makes impulse from integrated
  acceleration unreliable, so PropSuite uses the Kalman velocity instead.

## PropSuite 0.3 features
- Motor engine is the bundled openMotor 0.6.2 motorlib (all 11 grain types); .ric import reads the whole file.
- OpenRocket .ork import (vehicle, masses, Cd(Mach), motors, OR's predicted flight) - a third prediction source.
- Multiple flight logs per project; assessment per flight; comparison plot.
- Notes on every page: user notes black, AI notes blue. The AI writes notes only when asked (AI review).
- Extended report: AI writes narrative only, AIAA or APA 7, cites only retrieved references.
- You can NEVER change inputs. For change requests explain the effect and give [[goto:anchor]].

# Victron Solar Optimizer

A Home Assistant integration for homes with a Victron ESS system (Cerbo GX + MultiPlus + battery +
solar) and, optionally, an EV charger. It decides, every few minutes:

- how much the house battery should charge and how much solar should be exported to the grid, so
  the battery is full by sunset without wasting sun or clipping the inverter;
- when and how fast the car charges, preferring solar surplus and using the grid only when needed
  (night top-up, trips, a "ready by" time).

It has two parts, **Solar optimizer** and **EV charging**, that can be turned on independently.
When both are on they cooperate: the car gets the solar the battery does not need, and the house
battery is protected while the car charges from the grid.

Everything starts in **dry run**: the integration calculates and shows what it would do but does
not touch the Victron or the charger until you switch dry run off.

---

## Requirements

- Home Assistant 2026.11 or newer.
- The **Victron GX** integration with your Cerbo GX added (the optimizer reads battery size,
  inverter power, grid limit, phases and the MPPTs from it). The ESS settings entities (AC power
  setpoint and ESS minimum SoC) must be enabled.
- Optional, recommended: the **Victron Remote Monitoring (VRM)** integration for the solar and
  consumption forecast.
- Optional: a **weather** entity (used to find the next sunny day for the car).
- For EV charging: an EV charger exposed in Home Assistant with a charging power sensor, a status
  sensor, a start/stop switch and a charging-current number. Car entities (battery % at least) from
  the car's integration.
- For notifications: one or more mobile app notify services.

## Installation

**HACS (custom repository):** HACS → Integrations → menu → Custom repositories → add this
repository as an *Integration* → install **Victron Solar Optimizer** → restart Home Assistant.

**Manual:** copy the `custom_components/victron_solar_optimizer` folder into
`/config/custom_components/` and restart Home Assistant.

## Setup

Settings → Devices & services → **Add integration** → **Victron Solar Optimizer**. The wizard asks:

1. **Cerbo GX** - pick your Cerbo device. If an entity the optimizer needs is missing or disabled,
   the wizard tells you which one.
2. **Modules** - shows what was read from the Cerbo (battery kWh, inverter W, grid limit, phases,
   MPPTs) and lets you enable *Solar optimizer* and/or *EV charging*.
3. **Electricity prices** - what you pay per imported kWh and get per exported kWh. Pick an entity
   instead if your price changes over time.
4. **Solar optimizer** (if enabled)
   - VRM forecast device and weather entity.
   - *Lowest house battery charge the optimizer may use* (default 20 %).
   - *Full charge at least every N days* (default 5, 0 = off) - keeps the battery balanced.
   - *Inverter continuous power* - leave empty to use the Cerbo's value.
5. **EV charger** (if enabled) - power, status, start/stop switch and current limit entities;
   optionally current, voltage and the charger's "auto-start on plug-in" switch. Number of phases,
   and whether the charger is wired to the inverter's **AC-out** (then car charging is limited to
   what the inverter can deliver and counted in the house consumption).
6. **Car** - battery % sensor and usable battery size (kWh). Optional but recommended: plugged-in
   sensor, location tracker (charging logic only runs when the car is home) and a "refresh status"
   button (the integration presses it, at most every 15 minutes, to get a fresh battery reading).
7. **Notifications** - the phones that get reminders and summaries.

All of this can be changed later from the integration's **Configure** button.

### Devices created

- **Victron Solar Optimizer** - the hub, with a *System info* sensor (what was detected).
- **Solar optimizer** - the house battery and export controls and sensors.
- **EV charger** - the car charging controls and sensors.

---

## Solar optimizer

Every 15 minutes while the sun is up (and at sunset, before dawn, and whenever the car's needs
change) it makes a **battery plan**:

- It estimates how much solar is left today, corrected by how the real production compares to
  the forecast so far, and how much the house will use.
- It works out what share of the surplus the battery needs to be full by sunset (with a margin).
- The rest is exported, or given to the car.
- It writes only two things to the Victron: the **grid setpoint** and the **ESS minimum SoC**.
  Writes happen only when a value changes.

### Plan modes (the *Battery plan* sensor)

| Mode | When | What happens |
|---|---|---|
| **Balancing (full charge)** | No full charge for longer than your "every N days" setting | Charges the battery to 100 % (from the grid at sunset if the sun did not make it) |
| **Car grid-charging (battery held)** | The car charges from the grid | Battery held at its current level, so the car does not empty it |
| **Car charging (battery may help)** | You chose a charge mode that allows the battery | No export, the battery may feed the car |
| **Night** | Sun down | Normal ESS behaviour down to your lowest allowed charge |
| **Solar to car** | Car plugged in, wants solar | Surplus goes to the car instead of the grid; the battery still aims for its EV-day reserve |
| **Export** | Battery will fill anyway | Exports the surplus the battery does not need |
| **Normal** | Otherwise | Normal ESS, small grid import setpoint |

The sensor's attributes explain every plan: the reason in plain text, the numbers behind it, what
was (or in dry run would be) written and when the next plan runs.

### Controls

- **Dry run** (on by default) - nothing is written to the Victron while on.
- **House battery reserve on EV days** (default 60 %) - on days the sun goes to the car, the house
  battery still aims for at least this much by sunset.
- **Car use of house battery**
  - *Hold while the car grid-charges* (default) - the house battery never feeds a car that
    charges from the grid.
  - *Use when profitable (tariff)* - lets the car use the house battery when the battery will
    refill from tomorrow's sun anyway and that is cheaper than importing (based on your prices).
    The plan explains the calculation.
- **Re-plan battery** button - make a new plan now.

### Sensors

- **Battery plan** - current mode with the full reasoning.
- **Energy budget** - solar left today, surplus left today and tomorrow's estimates (also what
  the EV side plans with).
- **Forecast calibration** (diagnostic) - how far the forecast is off on your roof, and the
  learned overnight house load.
- **Last full charge** (diagnostic).

### What it learns

- **Forecast correction** - every evening it compares the actual production and consumption with
  the forecast over the last 7 days and scales future forecasts.
- **Overnight house load** - used to predict the battery level at sunrise.
- **Last full charge** - for balancing.

---

## EV charging

Every 30 seconds (and right away when the car or charger changes) it decides whether the car
should charge, from what source and at what current. It handles start/stop with hysteresis
(starts only with enough solar for a while, stops only after a sustained drop), ramps the current
gradually and never changes it more often than the *current change interval*. If the charger does
not start after a few attempts, it reports a charger fault.

### Charge modes

| Mode | Behaviour |
|---|---|
| **Auto** (default) | Charges on solar surplus. If the evening check sees the car will run low before the next sunny day, it tops up from the grid overnight (21:00-07:00) only as far as needed; the sun does the rest. Trips are honoured. |
| **Solar only** | Only solar surplus, never the grid (it warns you if the car is getting low). |
| **Scheduled** | Set *Scheduled ready by* (date and time) and *Scheduled ready charge* (%). It charges on solar first and keeps recalculating the latest moment it must switch to the grid to still make it; every kWh from the sun pushes that moment later. After the ready time it behaves like Auto. |
| **Now - grid + solar** | Charges immediately at the max current; the house battery is held. |
| **Now - grid + solar + battery** | Charges immediately; the house battery may help. |
| **Off** | Hands off: the integration does nothing with the charger. |

### Trip mode

Turn on **Trip mode** and set **Trip departure**. The car is charged to 100 % by the departure
time. The grid start is timed from the car's learned charging speed (slower above 80 %), with
an hour of buffer. Before that it still uses solar. After the departure time it no longer applies.

### Controls

- **Charge mode** (above).
- **Car target charge** (default 80 %) - everyday limit.
- **Car minimum charge** (default 25 %) - the night top-up keeps the car above this until the
  next sunny day.
- **Max charging current** (default 25 A) - upper limit, range taken from the charger.
- **Current change interval** (default 3 min).
- **Grid top-up target** and **Grid charge tonight** - set by the 20:00 evening check (you can
  change them by hand for tonight; they reset in the morning).
- **Trip mode** / **Trip departure**.
- **Scheduled ready by** / **Scheduled ready charge**.
- **Dry run** (on by default) - nothing is written to the charger and notifications are only
  logged (shown on the Status sensor).
- **Refresh car status** button - asks the car's cloud for a fresh battery reading.

### Sensors

- **Status** - Off, Unplugged, Target reached, Grid charging, Solar charging or Waiting, with a
  readable reason (for example "Waiting - solar first, grid from Tue 03:10 if the sun is not
  enough").
- **Charging session** - energy of the current plug-in session and how much came from solar.
- **Car charge (estimated)** - the car's battery %, kept up to date between car readings from
  the energy delivered.
- **Trip charge start** / **Scheduled grid start** - when grid charging will begin.
- **Car daily use** (diagnostic) - average % used per day over the last 14 days and days of
  driving left.
- **Car learned current** (diagnostic) - the current the car actually accepts below and above
  80 %.

### Notifications

Sent to the phones you chose, at most once a day per type (the charging summary once per
session). Between 22:00 and 08:00 they are held
and delivered in the morning.

- **Plug in for the sun** - on arrival home or at 10:00, if the car is low, unplugged and a good
  amount of solar is coming today.
- **Evening plan (20:00)** - either "needs a top-up tonight" (with the target and kWh), "running
  low" (in Solar only), or "sunny tomorrow, no need to plug in".
- **Plugged in** - what will happen: charging on solar now, or waiting for sun.
- **Charging done** - final %, kWh and share from solar.
- **Sitting at high charge** - the car has stayed above 94 % for 2 hours outside a trip.
- **Charger fault** - the charger did not start after several attempts.

### What it learns

- The current the car really takes (it often limits itself, for example on a cold battery), used
  to time trips and schedules.
- Daily usage, for the evening top-up decision.

---

## How the two parts work together

- When the car charges from the grid, the Solar optimizer holds the house battery, unless you
  chose *Now - grid + solar + battery* or the tariff policy allows the battery.
- On sunny days the Solar optimizer gives the car the surplus the house battery does not need,
  while keeping the EV-day reserve.
- When only one part is enabled, the other's role is skipped. EV only: the car gets just the
  measured export, and the house battery is always kept for the house.

## Moving over from YAML automations

If you already run solar or EV automations, leave them running and keep the integration in dry
run:

- While dry run is on, the integration's controls follow your old helpers (modes, targets,
  reserves, trip), so you can compare its *Battery plan* and *Status* sensors with what the YAML
  actually does.
- On first start it imports once what the YAML had learned (forecast history, last full charge,
  car current, usage history).
- When you are happy, one part at a time: disable the matching YAML automations and turn that
  part's **Dry run** off.
- Notifications that were only logged in dry run are sent normally from then on.

## Removing

Settings → Devices & services → Victron Solar Optimizer → Delete, then remove the folder from
`custom_components` and restart. The integration only ever writes the grid setpoint, ESS minimum
SoC, the charger's start/stop switch, current limit and auto-start switch (and presses the car's
refresh button), so set those back to your preferred values afterwards.

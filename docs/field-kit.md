# GridWatch field kit: from code to first paying user

The software works on simulated data. Nothing here is proven until real devices run at real
sites and real people act on the output. This is the plan for the next 6-8 weeks.

---

## Week 1-2: prove the device at home

### Shopping list (prices are rough; check current listings)

| Item | Approx. price | Notes |
|---|---|---|
| ESP32 dev board (ESP32-WROOM-32) | Rs 350-500 | |
| PZEM-004T v3.0 (100A, with CT clamp) | Rs 700-1,000 | Must be **v3.0** (the firmware library needs it) |
| 5V 1A power supply (Hi-Link HLK-5M05 or a phone charger) | Rs 150-250 | |
| Small 18650 battery + TP4056 charger board (optional) | Rs 200-300 | Lets the ESP32 keep reporting **0 V** during cuts ("measured" evidence instead of "inferred") |
| ABS enclosure, 2A fuse + holder, wires | Rs 200-300 | |
| Electrician visit | Rs 300-500 | **Do not wire mains yourself** |
| **Total** | **~Rs 1,900-2,850** per first unit | Drops a lot at 10+ units |

### Steps

1. Arduino IDE: install the "esp32" board package (Espressif), plus the libraries "PZEM004Tv30" (Jakub Mandula) and "ArduinoJson" (v7).
2. Open `firmware/gridwatch_esp32.ino` and click Verify. **This has not been compiled yet.** Fix anything that fails before wiring.
3. Run the server (see README) on a laptop or a small cloud VM. Add a site and paste the token into the firmware.
4. Electrician mounts it **on the grid side, before the inverter changeover**.
5. Run it for 14 days.

### Checks: the device is ready only when all of these pass

- [ ] Readings arrive every minute; data coverage is above 95%.
- [ ] Switch off the main breaker for 5 min: an outage of about 4-5 min appears with evidence `device_reboot` (or `measured` with the battery).
- [ ] Switch off the Wi-Fi router for 5 min (power stays on): it shows as `no_data`, **not** as a power cut.
- [ ] Your readings match a cheap multimeter within about 2-3 V.
- [ ] Telegram alerts arrive for a cut and for its restoration.
- [ ] The complaint letter's numbers match the dashboard.
- [ ] You have 14 days of real voltage data from your own supply. This is your demo.

If the Wi-Fi-off test shows up as a power cut, **stop**. That would make every complaint unreliable.

---

## Week 2-4: talk to 15 potential users (no selling)

### Who to visit, in this order

1. Small workshops with motors (flour mills, welding, tailoring units, printing shops): they lose money on low voltage.
2. Shops with fridges or freezers (dairy, medical, kirana): low voltage burns compressors.
3. Housing society secretaries or RWAs: one decision covers many homes.
4. Clinics, cyber cafes, coaching centres.

Choose areas where you already know power is bad.

### Interview script (about 15 min)

Ask about the past, not their opinions about your idea. People are polite about ideas, but their past behaviour is honest.

1. "Tell me about the last time the power went or the voltage was bad here. When was it, and what happened?"
2. "What did it cost you? Lost sales, damaged equipment, diesel for the generator, staff sitting idle?"
3. "What did you do about it? Did you complain? To whom, and how?"
4. "What happened after you complained?" (Listen for: nothing, or a docket number and then silence.)
5. "Have you ever got compensation from the DISCOM?" (Most will say they didn't know it existed. Note that.)
6. "What do you use now to protect equipment? A stabiliser, an inverter? What did it cost?"
7. Only now show your 14-day home graph: "This is my own supply. Would a record like this for your shop be useful? What would you do with it?"
8. "If I installed one free for a month, would you let me? Can I put it on the board near your meter?"

**Write down exact words, not your summary of them.**

### Scoring each interview

| Signal | Weak | Strong |
|---|---|---|
| Pain | "Power is bad sometimes" | Names a specific cost: "my motor burnt last month, Rs 8,000" |
| Action | Never complained | Complained, went to the office, bought a stabiliser |
| Commitment | "Nice idea, let me know" | "Yes, install it Monday", gives their consumer number |

**Go / no-go after 15 interviews:**
- **Go**: at least 5 strong-pain answers AND at least 3 agree to a free install.
- **No-go**: fewer than 3 agree to an install. Change who you're targeting (try factories or RWAs) or change the offer before building anything more.

---

## Week 4-8: pilot with 3-5 sites

### Offer (keep it simple)

- Free device and service for 30 days. The device stays your property.
- They get: Telegram alerts, a weekly summary, and the complaint letter whenever they want it.
- You get: permission to use their **anonymised** data, and a 15-min feedback chat at day 30.

### Consent (needed under the DPDP Act 2023)

Get a short written or WhatsApp consent before installing, for example:
"I allow [your company] to install a voltage monitor at [address] for 30 days, to record
voltage and power-cut times, and to use this data, without my name or address, for analysis.
I can ask for removal of the device and my data at any time."

### What to measure during the pilot

- Do they open or react to alerts? (Telegram shows read status.)
- How many complaints were drafted, and how many were actually submitted?
- Did any complaint get a response, a fix, or compensation?
- At day 30: **"Would you pay Rs ___ a month to keep it?"** Ask with a real number (try Rs 199, 299 or 499) and note the answer.

### Pilot success = all of these

- [ ] At least 3 sites ran for 30 days with coverage above 90%.
- [ ] At least 1 complaint was submitted using GridWatch data and got a DISCOM response.
- [ ] At least 2 of 5 sites agree to pay to keep the device.

If you reach this, you have a business to build. If not, the interview notes will tell you why;
change the offer or the target users before writing more code.

---

## Things to check before charging money (not legal advice)

- Company registration (sole proprietorship is fine for a pilot; Pvt Ltd before raising funds).
- **BIS safety certification and WPC approval** before you *sell* devices. A rental/service model may differ; confirm with a consultant.
- Your state's **Standards of Performance** regulation: what compensation consumers can claim, how to claim it, and the time limits. Update `LOW_V`/`HIGH_V` and the complaint wording to match.
- GST registration once revenue crosses the threshold.

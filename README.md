# GridWatch

Power-quality monitoring for shops, small factories and housing societies in India.
A cheap sensor records the supply every minute. The server finds **power cuts, low voltage
and high voltage**, sends alerts, shows a dashboard, and drafts a **complaint letter with the
evidence** for the DISCOM (optionally rewritten in Hindi/other languages by an NVIDIA-hosted LLM).

## Status

| Part | State |
|---|---|
| Detection logic (outage / low / high / no-data) | Working, 10 automated tests |
| Server API, dashboard, complaint drafts | Working, run end-to-end on 30 days of simulated data |
| Alerts (Telegram) | Logic tested; real Telegram send not tested (needs your bot token) |
| NVIDIA LLM rewrite | Code path tested with a fake LLM; **not tested against the real API** (needs your key) |
| ESP32 firmware | **Not compiled or run on hardware yet** |

**Next steps (device test, user interviews, pilot): see [docs/field-kit.md](docs/field-kit.md).**

## Run it

```bash
pip install -r requirements.txt
python -m pytest -q                                   # tests
export GRIDWATCH_DB=gridwatch.db
python -m gridwatch.cli add-site --name "Sharma Kirana Store" --address "Shop 12, Sector 4" \
    --discom "Your DISCOM" --consumer-no "1234567890"   # prints the device token
uvicorn gridwatch.app:make --factory --port 8000
python -m gridwatch.simulator --url http://localhost:8000 --token <token> --days 30   # fake data
# open http://localhost:8000/sites/1?days=7
```

Optional environment variables:

| Variable | Purpose |
|---|---|
| `NVIDIA_API_KEY` | from build.nvidia.com. Without it, plain templates are used. |
| `NVIDIA_MODEL` | default `meta/llama-3.3-70b-instruct`. Some free accounts only get some models; change if you see 403. |
| `TELEGRAM_BOT_TOKEN` | plus `--telegram-chat-id` per site, for alerts |
| `GRIDWATCH_ADMIN_TOKEN` | protects dashboard/report pages (`?key=...`) |
| `LOW_V`, `HIGH_V` | default 207 / 253 V. **Set from your state's supply code.** |

## How outages are detected (and why it is conservative)

- **measured**: device reads ~0 V (needs the ESP32 on a small battery/UPS; PZEM itself is mains-powered).
- **device_reboot**: device went silent, then restarted -> it lost power. Counted as a power cut.
- **silence**: device went silent but did NOT restart -> probably Wi-Fi/internet. **Not** counted as a power cut.
- Inferred cuts start one minute after the last reading, so durations are slightly understated, never overstated.
- A low/high spell broken by a <2 min normal blip counts as one incident.

The LLM never calculates anything. It only rewords the letter, and its output is thrown away
(template used instead) if any key number is missing or changed.

## Hardware (per site, approx.)

- ESP32 dev board, PZEM-004T v3.0 with CT clamp, 5 V supply, enclosure, fuse. Roughly Rs 1,000-1,500 at prototype scale.
- **Install on the grid side, before the inverter changeover.** Otherwise you measure the inverter.
- Mains wiring must be done by a licensed electrician.
- Before *selling* devices: BIS safety certification and WPC approval for Wi-Fi; check current rules.

## Deploy

Any small Linux VM in an Indian region (AWS Mumbai, Azure Pune etc.). Put it behind HTTPS
(Caddy or Nginx + Let's Encrypt). Back up the SQLite file daily. Move to TimescaleDB past ~1,000 devices.

## Known limits

- Dashboard auth is a single shared key in the URL. Fine for a pilot, not for paying customers at scale.
- Alerts go out only via Telegram; WhatsApp needs a Meta WhatsApp Business account (add in `notify.py`).
- Complaint letter wording is generic; check it against your state's SoP regulations and claim forms.

1. Start the FastAPI backend

From the project root:
cd backend
python -m venv .venv

Activate the virtual environment:
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell
.venv\Scripts\Activate.ps1

Install the backend dependencies and start the API:
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

The API will be available at:

    API root: http://localhost:8000
    Swagger docs: http://localhost:8000/docs
    Device endpoint: POST http://localhost:8000/api/devices

2. Start the Next.js frontend

Open a second terminal from the project root:
cd frontend
npm install
npm run dev

Open http://localhost:3000.

The frontend proxies /api/* requests to http://localhost:8000 by default. To use another backend URL:
BACKEND_URL=http://localhost:8000 npm run dev

## 3. Auditing an external (live simulated) device

The external-device workflow does **not** use PostgreSQL. Registration, discovery,
binding and configuration collection all run without a database: the device record is
kept in Redis when it is reachable and in the API process otherwise, and the running
configuration is read live off the device with Netmiko over SSH.

On the landing page click **Configure External Device** and enter:

- **Device ID / Device Name / Vendor** — inventory details. The vendor picks the Netmiko
  driver and the config command (`cisco_ios` / `cisco_asa` / `fortinet` /
  `juniper_junos`, else `cisco_ios`).
- **Host / IP, Port, Username, Password** — where the device actually is.

Pramaan probes that address over SSH, shows what answered, and then pulls
`show running-config` (or the vendor equivalent) from it. Everything after collection —
normalization, matching, accept/reject, PDF — is the same code path as a standard device.

### If the simulated device runs on another machine

Use its LAN address directly, or forward the port to this machine and point Pramaan at
localhost:

    ssh -L 2201:<device-ip>:22 <user>@<machine-running-the-device>

Then enter host `127.0.0.1` and port `2201`.

### Built-in lab addresses

Leaving the connection fields empty is only supported by the API (not the UI): the
vendor string then resolves to the built-in lab addresses, which are overridable with
`EXTERNAL_LAB_<DEVICE>_<FIELD>` environment variables, e.g.

    EXTERNAL_LAB_CISCO_SWITCH_HOST=192.168.0.201
    EXTERNAL_LAB_CISCO_SWITCH_PORT=22
    EXTERNAL_LAB_CISCO_SWITCH_USERNAME=admin
    EXTERNAL_LAB_CISCO_SWITCH_PASSWORD=PramaanTest123

Device names: `CISCO_ROUTER`, `CISCO_SWITCH`, `CISCO_FIREWALL`, `FORTINET_FIREWALL`.

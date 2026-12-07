# Test backend-controlled filtering and telemetry

The gateway router is registered in the existing FastAPI app. For the first hardware test, start the gateway-only entry point below. It uses the same gateway routes as the full backend. Manual controls work during model startup and remain available if inference fails. Run one Uvicorn worker. Rules and versions persist in SQLite in the working directory. Device status and recent traffic windows live in memory.

## Run the backend

In `/home/mohit/Edgeids/EdgeIDS/Backend/.env`, set your fixed `EDGEIDS_GATEWAY_TOKEN` and `EDGEIDS_ADMIN_TOKEN` values once (`gateway.py` loads `.env` automatically via `python-dotenv`; keep `EDGEIDS_GATEWAY_TOKEN` unchanged to stay paired across restarts).

Then, in a Bash terminal on the backend machine, use the project environment:

```bash
cd /home/mohit/Edgeids/EdgeIDS/Backend
.venv/bin/python -m uvicorn gateway:app --host 0.0.0.0 --port 7000
```

Keep your tested LAN or TLS connection settings. For TLS, use an endpoint that forwards WebSockets to that listener. For an existing configured ngrok account, run `ngrok http 7000` in another terminal and copy the hostname from its HTTPS forwarding address. The ESP32 uses WSS on port 443, validates the server certificate, and needs internet time synchronization after boot.

## Pair the board

Flash the PlatformIO firmware. In the serial monitor at 115200, send one line, substituting the actual hostname and gateway token.

```text
pair YOUR-TLS-HOSTNAME YOUR-GATEWAY-TOKEN
```

The board saves pairing across reboots, restarts, and prints a backend acknowledgement when it applies the initial snapshot. Pair again if the hostname or gateway token changes.

## Verify Phase 3

1. Open `http://127.0.0.1:7000/docs` on the backend machine. Select **Authorize** and enter the admin token.
2. Run `GET /gateways/edgeids-01/status`. Look for `connected: true` and matching `version` and `applied_version`.
3. Enter `clients` in the ESP32 serial monitor. Use the laptop's MAC in `POST /gateways/edgeids-01/block` with the following body.

   ```json
   {"client_mac":"AA:BB:CC:DD:EE:FF","remote_ip":"1.1.1.1","seconds":90}
   ```

4. Check the version acknowledgement in status. Repeat the two-client connectivity test. The laptop should lose access to that IP while the phone retains access. Serial `rules` shows per-rule drops.
5. Use `POST /gateways/edgeids-01/unblock` with the same MAC and IP and omit `seconds`. Verify the laptop regains access. Existing serial rules are independent. Remove any overlapping serial rule before this test.
6. For a reconnect test, add a longer rule and restart the server with the same environment and database. The version should be acknowledged again, with only the remaining TTL.

## Verify Phase 4

Generate network traffic on a downstream device and refresh the status endpoint. Check that `received` increases, `latest.packet` shows the MAC, direction, endpoint addresses, IP protocol number, TTL, ports, IPv4 header length, IP packet length, TCP flag bitmask, and capture time in microseconds since boot. A blocked attempt carries `dropped: true`. TCP and UDP ports are zero when unavailable. A missing first fragment can prevent transport-header interpretation. The gateway queues up to 96 records and sends batches of up to 12. Queue overflow appears in `device_queue_loss`; `sequence_gaps` counts missing sequence numbers observed between received samples, including transmission loss. Counts reset on a new device boot.

The backend collects both directions of each connection. It scores one row per ten new packets. Capture time drives the calculations; the backend resets the flow after five idle seconds. IP lengths are converted to estimated Ethernet lengths, header bytes are accumulated and IAT uses microseconds. Covariance pairs incoming and outgoing lengths by order in each ten-packet group. The original dataset extractor has not been verified against a matched capture, so treat these live feature definitions as provisional.

## Phase 5 — Open the dashboard

1. Reflash the updated PlatformIO firmware for association reports and exact drop counters. Existing gateway pairing is retained. Older firmware still supports rule control and reports observed traffic.
2. Restart the backend using your tested listener and port. From `EdgeIDS/ids`, run `npm run dev` and open `http://localhost:3000`. The Next.js server forwards gateway requests to `http://127.0.0.1:7000` by default. If the backend is on another host, set `EDGEIDS_BACKEND_URL` before starting Next.js (before building in production).
3. Enter the existing admin token. Connect both clients. The gateway reports current associations and exact drop counts every three seconds. The activity totals count packets received by the backend. Missing telemetry can reduce those totals.
4. Select a device destination, click **Block IP**, and compare the requested and confirmed rule versions. Try the destination from both clients. Watch the packet drops on the blocked device's rule, then click **Unblock**. Serial rules must be removed through serial.

## Phase 6 — Test scoring before enabling enforcement

The server starts in **Observe only**. The worker checks the installed TFLite runtime against two saved reference predictions and applies the fitted binary scaler to each raw row. The status page reports startup failures. The existing full TensorFlow 2.19.0 installation passed on this machine.

Generate normal traffic from both devices. Confirm that the device, remote IP, and score appear. Record false alerts per device-hour on normal activity and separately review labeled test traffic. The saved dataset benchmark is 988 correct out of 1,000 with a score cutoff of 0.5. It does not measure live accuracy.

After validating live scores on the test network, select **Automatic blocks**, set the minimum score, consecutive windows and temporary rule duration, confirm validation, then select **Apply policy**. The defaults are 0.95, three windows of ten packets from the same connection, and 90 seconds. A lower score breaks the evidence streak. Gaps, reconnects and queue overflow invalidate pending evidence. Protected destinations are excluded. Gateway ACKs update the decision history with detection-to-confirmation time. Switching back to observation stops new automatic blocks. Existing temporary rules expire normally or can be removed manually. Restarting the backend resets the policy to observation; active rules persist in SQLite.

Run `.venv/bin/python -m unittest test_gateway_prevention` from the backend directory to exercise the real model with a simulated gateway, including manual controls, automatic temporary enforcement, expiry, protected IPs and packet loss. Check the same flow on hardware before using automatic enforcement outside the test network.

## Show port-scan rule alerts

The ESP32 dashboard checks outbound TCP connection attempts across flows for each client MAC. The rule panel shows the device, time, and observed pattern. A match generates an alert independently of the model score and blocking policy. These patterns can also occur during legitimate activity.

For a repeatable demo, start a separate loopback backend with synthetic gateway records. From the backend directory run:

```bash
.venv/bin/python demo_scan_alerts.py
```

From the frontend directory run:

```bash
EDGEIDS_BACKEND_URL=http://127.0.0.1:7011 npm run dev
```

Open the printed frontend URL at `/gateway` and enter `demo-admin`. Under **Intrusion prevention**, the demo shows a vertical port scan (several ports on one IP), a horizontal scan (several IPs on one port), and a mixed host/port sweep. Three other simulated clients produce model alerts from repeated TCP SYN records (192.168.4.11), a UDP burst (192.168.4.15), and an ICMP burst (192.168.4.16). The binary model reports a score. The protocol and example names describe the replay inputs. Look in the live packet feed and Recent detections. A score on a packet row covers the ten-packet window ending at that packet. The script sends metadata over loopback and never contacts the example destination IPs. Stop the demo and restart the frontend with its usual backend URL to return to live ESP32 data.

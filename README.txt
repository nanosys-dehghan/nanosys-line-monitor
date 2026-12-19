NanoSys Line Monitor · 0.1.1 preview
==================================
English UI. No external JavaScript, advertising, reports, call controls, audio,
recordings, incoming call numbers or credentials.

Preview on any computer
-----------------------
Extract the archive. Open Line-Monitor.html directly in a modern browser.
A yellow DEMO badge identifies the sample data. The file is not connected to
a PBX. Use the search field and status filter to try the interface.

Private live test
-----------------
Prerequisites: approved access to an Issabel/Asterisk host with Python 3.6+
and an OS account already authorized to read the Asterisk CLI socket. Do not
change socket permissions, add broad sudo rules, or use the preview as a
public service. No changes were made to any user PBX to produce this package.
1. Extract the release and run: bash install.sh --dry-run
   If the destination is correct, run: bash install.sh
   The installer copies only versioned files under ~/nanosys-line-monitor/0.1.1.
   It does not install system packages, change PBX files, or start a service.
   Edit the installed site.json and use actual identifiers. The sample
   values do not identify a real PBX. An extension entry must be a dynamic
   phone; for PJSIP, key is the AoR name (not necessarily the endpoint name).
2. On the PBX, run:
   cd ~/nanosys-line-monitor/0.1.1
   python3 line_monitor.py --config site.json
3. Use http://127.0.0.1:8765/ in a browser on the same host. For a headless PBX,
   use an existing, authorized SSH connection from a trusted workstation
   with a local loopback port forward; e.g., with your established SSH
   destination, ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 USER@PBX.
   Do not expose port 8765 on the LAN or internet.
4. To stop it, press Ctrl+C in the terminal running it. It installs no service
   or persistent changes, and does not reload Asterisk.

Status mapping
--------------
Extensions: contact/registration is separate from network reachability.
For a PJSIP dynamic AoR, contact presence represents registration, even if
OPTIONS cannot reach it. Do not map a statically configured AoR as a phone.
Static trunks: Reachable, Unreachable, Lagged, Not qualified or Unknown.
They do not register. Disabled qualify does not imply failure.
Registered trunks: registry_key must be an exact registration object
(PJSIP), or a unique host:port or username from sip show registry (chan_sip).
Missing, duplicate, malformed and stale observations are not called healthy.
No caller information, SIP contact URI, or CLI transcript is sent to the UI.
A reachable trunk does not prove that the media path works.

Only fixed reads are run: sip show peers, sip show registry,
pjsip show aors, pjsip show contacts, pjsip show registrations. No AMI, no
arbitrary CLI, no call jobs or writing PBX settings. The local process resets
its view to Unknown when observations are stale. A small cycle is shared
between browser clients; polling is every 10 seconds after each cycle.

Verification in this release
----------------------------
Parser and loopback endpoint tests use synthetic Asterisk CLI fixtures;
real Issabel integration and the live line mapping still need site acceptance.
Run tests in this folder: python3 test_line_monitor.py

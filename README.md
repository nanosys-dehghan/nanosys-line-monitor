# NanoSys Line Monitor

A small, English, read-only status panel for Asterisk / Issabel. It displays
extension registration and separates outbound trunk registration from static
trunk reachability. No call control, recordings or call history.

- **Offline preview:** download and open `Line-Monitor.html`. The **DEMO** badge
  means the data is synthetic.
- **Private installation:** download and extract a pinned release on Issabel.
  Run `bash install.sh --dry-run` and then `bash install.sh`. Fill in the real
  line identifiers in the installed `site.json`.
- **Run locally:** from the installed version folder, run
  `python3 line_monitor.py --config site.json`. Open the loopback address in
  the output. For a headless PBX, use an existing authorized SSH port forward.
- **Security:** use an account already authorized for the Asterisk CLI socket.
  Do not expose port 8765 publicly. No system service or PBX config is changed.

See [README.txt](README.txt) for prerequisites, process details and limitations.
Local tests: `python3 test_line_monitor.py` and `node test-ui.cjs`.

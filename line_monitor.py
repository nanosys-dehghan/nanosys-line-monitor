#!/usr/bin/env python3
"""NanoSys Line Monitor. Local, read-only Asterisk status."""
import argparse
import datetime as dt
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parent
CLI = {"peers": "sip show peers", "sipreg": "sip show registry",
       "aors": "pjsip show aors", "contacts": "pjsip show contacts",
       "pjsreg": "pjsip show registrations"}
BAD_TEXT = re.compile(r"No such command|Unable to connect|Permission denied|Connection refused", re.I)
PEER_END = re.compile(r"\b(\d{1,5})\s+(OK(?:\s*\(\d+\s*ms\))?|UNREACHABLE|UNKNOWN|LAGGED(?:\s*\(\d+\s*ms\))?|Unmonitored)(?:\s|$)", re.I)
REG_STATE = re.compile(r"(?<!\S)(Registered|Unregistered|Rejected|Request Sent|Auth\. Sent|No Authentication|Timeout|Failed|Stopped|Trying|Not Registered)(?!\S)", re.I)
CONTACT = re.compile(r"^\s*Contact:\s+(\S+)\s+(\S+)\s+(Avail|Unavail|NonQual|Unknown|Created|Removed)(?:\s|$)", re.I)
AOR = re.compile(r"^\s*Aor:\s+(\S+)(?:\s|$)")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@-]{0,119}\Z")


def validated(cfg):
    if not isinstance(cfg, dict) or set(cfg) != {"site", "lines"}:
        raise ValueError("config must contain exactly site and lines")
    label = cfg["site"]
    if not isinstance(label, str) or not label.strip() or len(label) > 100:
        raise ValueError("invalid site name")
    lines = cfg["lines"]
    if not isinstance(lines, list) or not 1 <= len(lines) <= 500:
        raise ValueError("1 to 500 explicitly mapped lines are required")
    seen = set()
    for x in lines:
        if not isinstance(x, dict) or not {"type","driver","key","label"} <= set(x) or set(x) - {"type","driver","key","label","mode","registry_key"}:
            raise ValueError("invalid line fields")
        if x["type"] not in ("extension", "trunk") or x["driver"] not in ("chan_sip", "PJSIP"):
            raise ValueError("invalid type or driver")
        for k in ("key","registry_key"):
            if k in x and (not isinstance(x[k], str) or not KEY.fullmatch(x[k])):
                raise ValueError("invalid key")
        if not isinstance(x["label"], str) or not x["label"].strip() or len(x["label"]) > 100:
            raise ValueError("invalid line label")
        if x["type"] == "trunk":
            if x.get("mode") not in ("static","registration") or (x["mode"] == "registration") != ("registry_key" in x):
                raise ValueError("trunks need static or registration mode; registration needs registry_key")
        elif "mode" in x or "registry_key" in x:
            raise ValueError("extensions must be mapped as dynamic phones")
        row = (x["type"],x["driver"],x["key"])
        if row in seen:
            raise ValueError("duplicate line")
        seen.add(row)
    return cfg


def parse_peers(text):
    if text is None or not re.search(r"Name/username\s+Host",text,re.I):
        return None
    data = {}
    for line in text.splitlines():
        p = line.split()
        m = PEER_END.search(line)
        if not m or len(p) < 3 or not line[:m.start()].strip():
            continue
        chunks = line[:m.start()].split()
        if len(chunks) < 2:
            continue
        key = chunks[0].split("/")[0]
        if key in data:
            data[key] = None
        else:
            data[key] = (chunks[1], "D" in chunks[2:], m.group(2).upper())
    return data


def parse_registries(text, pjs):
    if text is None:
        return None
    pattern = r"Registration/ServerURI" if pjs else r"\bHost\s+dnsmgr\s+Username\b"
    if not re.search(pattern,text,re.I) and not re.search(r"No objects found|^0 SIP registrations",text,re.I|re.M):
        return None
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("<"):
            continue
        # Search after the row keys; a username may itself be “Registered”.
        search = " ".join(parts[2:] if pjs else parts[4:])
        m = REG_STATE.search(search)
        if m:
            keys = {parts[0].split("/")[0]} if pjs else {parts[0],parts[2]}
            rows.append((keys,m.group(1).lower()))
    return rows


def parse_pjs(text_aor, text_contacts):
    if text_aor is None or text_contacts is None:
        return None
    if not re.search(r"\bAor:|No objects found|Objects found:",text_aor,re.I) or not re.search(r"\bContact:|No objects found|Objects found:",text_contacts,re.I):
        return None
    aors = {m.group(1) for l in text_aor.splitlines() for m in [AOR.match(l)] if m and not m.group(1).startswith("<")}
    contacts = {}
    for line in text_contacts.splitlines():
        m = CONTACT.match(line)
        if m and not m.group(1).startswith("<"):
            owner = m.group(1).split("/",1)[0].split(";@",1)[0]
            contacts.setdefault(owner,[]).append(m.group(3).lower())
    return aors, contacts


def state_for(x, peers, pjs, sipreg, pjsreg):
    key, p = x["key"], x["driver"] == "PJSIP"
    if x.get("mode") == "registration":
        reg = pjsreg if p else sipreg
        matches = [] if reg is None else [s for keys,s in reg if x["registry_key"] in keys]
        if len(matches) != 1:
            return "Unknown","Registration row not verified"
        s = matches[0]
        state = {"registered":"Registered", "unregistered":"Not registered", "not registered":"Not registered",
                 "rejected":"Rejected", "timeout":"Timed out", "failed":"Not registered", "stopped":"Not registered"}.get(s,"Registering")
        return state,"Outbound registration"
    ext = x["type"] == "extension"
    if p:
        if pjs is None or key not in pjs[0]:
            return "Unknown","AoR not verified"
        statuses = pjs[1].get(key,[])
        live = [s for s in statuses if s not in ("removed","created")]
        if ext:
            if not live:
                return ("Unknown","Contact state not settled") if statuses else ("Not registered","No contact")
            if "avail" in live:
                return "Registered","Contact reachable"
            if all(s == "unavail" for s in live):
                return "Registered","Contact not reachable"
            return "Registered","Contact present · no reachability result"
        if "avail" in live:
            return "Reachable","Static peer"
        if live and all(s == "unavail" for s in live):
            return "Unreachable","Static peer"
        if live and "nonqual" in live:
            return "Not qualified","Static peer · no OPTIONS result"
        return "Unknown","Static peer not verified"
    peer = None if peers is None else peers.get(key)
    if peer is None:
        return "Unknown","SIP peer not verified"
    host,dynamic,raw = peer
    ok = raw.startswith("OK")
    noanswer = raw in ("UNREACHABLE","UNKNOWN") or raw.startswith("LAGGED")
    rtt = re.search(r"\d+\s*MS",raw)
    if ext:
        if not dynamic:
            return "Unknown","Peer is not configured as a dynamic phone"
        if host.lower() in ("(unspecified)","0.0.0.0","(null)","::","-"):
            return "Not registered","No contact"
        return "Registered", "Contact reachable" if ok else "Contact not reachable" if noanswer else "Contact present · no reachability result"
    if dynamic:
        return "Unknown","Peer is not configured as static"
    if ok:
        return "Reachable","Static peer" + (" · "+rtt.group().lower() if rtt else "")
    if raw.startswith("LAGGED"):
        return "Lagged","Static peer · slow OPTIONS response"
    if raw == "UNREACHABLE":
        return "Unreachable","Static peer"
    if raw == "UNMONITORED":
        return "Not qualified","Static peer · no OPTIONS result"
    return "Unknown","Static peer not verified"


def rows_for(cfg, readings):
    models = (parse_peers(readings.get("peers")),
              parse_pjs(readings.get("aors"), readings.get("contacts")),
              parse_registries(readings.get("sipreg"),False),
              parse_registries(readings.get("pjsreg"),True))
    out = []
    for x in cfg["lines"]:
        s, d = state_for(x, *models)
        out.append(dict(type=x["type"],driver=x["driver"],key=x["key"],label=x["label"],state=s,detail=d))
    return out


class Collector:
    def __init__(self,cfg,asterisk):
        self.cfg,self.asterisk = cfg,asterisk
        self.snapshot = None
        self.keys = set()
        for x in cfg["lines"]:
            if x.get("mode") == "registration":
                self.keys.add("sipreg" if x["driver"] == "chan_sip" else "pjsreg")
            else:
                self.keys.update(["peers"] if x["driver"] == "chan_sip" else ["aors","contacts"])

    def read(self, key):
        if not self.asterisk:
            return None
        try:
            res=subprocess.run([self.asterisk,"-rx",CLI[key]], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE,timeout=2,encoding="utf-8",errors="replace")
        except (OSError,subprocess.TimeoutExpired):
            return None
        if res.returncode or BAD_TEXT.search(res.stdout+"\n"+res.stderr) or len(res.stdout)>2000000:
            return None
        return res.stdout

    def result(self, readings):
        rows=rows_for(self.cfg,readings)
        unknown=sum(x["state"]=="Unknown" for x in rows)
        health="unavailable" if not any(v is not None for v in readings.values()) else "partial" if unknown else "ok"
        return dict(mode="live",site=self.cfg["site"],health=health,rows=rows,
                    sampledAt=dt.datetime.now(dt.timezone.utc).isoformat())

    def run(self):
        while True:
            readings={key:self.read(key) for key in sorted(self.keys)}
            self.snapshot=(time.monotonic(),self.result(readings))
            time.sleep(10)

    def status(self):
        pair=self.snapshot
        return pair[1] if pair and time.monotonic()-pair[0]<32 else self.result({})


class LocalServer(HTTPServer):
    def get_request(self):
        sock, addr=super().get_request()
        sock.settimeout(4)
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port=self.server.server_port
        if self.headers.get_all("Host") not in (["127.0.0.1:"+str(port)],["localhost:"+str(port)]):
            self.send_error(403)
            return
        origin=self.headers.get("Origin")
        if (origin and origin not in ("http://127.0.0.1:"+str(port),"http://localhost:"+str(port))) or self.headers.get("Sec-Fetch-Site")=="cross-site":
            self.send_error(403)
            return
        if self.path=="/":
            data,ctype=self.server.html,"text/html; charset=utf-8"
        elif self.path=="/api/status":
            data,ctype=json.dumps(self.server.collector.status()).encode(),"application/json; charset=utf-8"
        else:
            self.send_error(404);return
        self.send_response(200)
        for k,v in (("Content-Type",ctype),("Content-Length",str(len(data))),("Cache-Control","no-store"),
                    ("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY"),
                    ("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
                    ("Referrer-Policy","no-referrer")):
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.send_error(405)

    def log_message(self, fmt, *args):
        pass


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",required=True,type=Path)
    parser.add_argument("--port",default=8765,type=int)
    args=parser.parse_args()
    if not 1024<=args.port<=65535:
        parser.error("port must be 1024 to 65535")
    with args.config.open(encoding="utf-8") as f:
        cfg=validated(json.load(f))
    path=shutil.which("asterisk") or ("/usr/sbin/asterisk" if Path("/usr/sbin/asterisk").is_file() else None)
    if not path:
        parser.error("Asterisk CLI not found; open Line-Monitor.html for offline demo")
    server=LocalServer(("127.0.0.1",args.port),Handler)
    server.html=(ROOT/"Line-Monitor.html").read_bytes()
    server.collector=Collector(cfg,path)
    threading.Thread(target=server.collector.run,daemon=True).start()
    print("Line Monitor: http://127.0.0.1:{} (local only)".format(args.port),flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__=="__main__":
    main()

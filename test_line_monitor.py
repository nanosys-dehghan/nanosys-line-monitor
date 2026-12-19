import http.client
import json
import threading
import time
import unittest
from line_monitor import Collector, Handler, LocalServer, rows_for, validated

FIX={
"peers": """Name/username             Host               Dyn Forcerport Comedia    ACL Port Status
202/202                   192.0.2.22           D  Yes        Yes         5060 OK (24 ms)
203/203                   (Unspecified)        D  Yes        Yes         0    UNKNOWN
provider-static           192.0.2.99              Yes        Yes         5060 OK (48 ms)
down-static               192.0.2.98              Yes        Yes         5060 UNREACHABLE
""",
"sipreg":"""Host                                    dnsmgr Username       Refresh State                Reg.Time
example.org:5060                        N      provider-user  105 Registered           Sun
bad.example.org:5060                    N      bad-user       105 Rejected
""",
"aors":"""      Aor:  <Aor..............................................> <MaxContact>
      Aor:  201                                                        1
      Aor:  204                                                        2
      Aor:  205                                                        1
""",
"contacts":"""  Contact:  <Aor/ContactUri..........................> <Hash....> <Status> <RTT(ms)..>
  Contact:  201/sip:201@192.0.2.21:5060                aaaa       Avail         9.000
  Contact:  205/sip:205@192.0.2.25:5060                bbbb       Unavail        nan
Objects found: 2
""",
"pjsreg":""" <Registration/ServerURI..............................>  <Auth..........>  <Status.......>
 provider-pj/sip:example.org                            provider-pj         Registered (exp. 109s)
 provider-pj-bad/sip:bad.example.org                     provider-bad        Rejected
Objects found: 2
"""
}


def line(typ,driver,key,mode=None,reg=None):
    v=dict(type=typ,driver=driver,key=key,label=key)
    if mode:v["mode"]=mode
    if reg:v["registry_key"]=reg
    return v


CFG=validated({"site":"Test PBX","lines":[
    line("extension","chan_sip","202"),line("extension","chan_sip","203"),
    line("extension","PJSIP","201"),line("extension","PJSIP","204"),line("extension","PJSIP","205"),
    line("trunk","chan_sip","provider-static","static"),line("trunk","chan_sip","down-static","static"),
    line("trunk","chan_sip","provider-sip","registration","provider-user"),
    line("trunk","PJSIP","provider-pj","registration","provider-pj"),
    line("trunk","PJSIP","provider-pj-bad","registration","provider-pj-bad"),
    line("trunk","PJSIP","unknown","static"),
]})


class Tests(unittest.TestCase):
    def test_driver_status(self):
        actual=[x["state"] for x in rows_for(CFG,FIX)]
        self.assertEqual(["Registered","Not registered","Registered","Not registered","Registered",
                          "Reachable","Unreachable","Registered","Registered","Rejected","Unknown"],actual)
    def test_closed_on_unavailable_ambiguous_or_malformed(self):
        self.assertTrue(all(x["state"]=="Unknown" for x in rows_for(CFG,{})))
        partial=dict(FIX,sipreg=FIX["sipreg"]+FIX["sipreg"].splitlines()[1]+"\n")
        self.assertEqual(rows_for(CFG,partial)[7]["state"],"Unknown")
        partial=dict(FIX,contacts="unrecognized output")
        self.assertEqual(rows_for(CFG,partial)[2]["state"],"Unknown")
    def test_safe_config(self):
        for k in ("x;reload","../../asterisk","a\ncore stop"):
            with self.assertRaises(ValueError):
                validated({"site":"Test","lines":[line("extension","PJSIP",k)]})
    def test_loopback_endpoint_and_permissions(self):
        c=Collector(CFG,None);c.snapshot=(time.monotonic(),c.result(FIX))
        server=LocalServer(("127.0.0.1",0),Handler)
        server.html=b"Line Monitor";server.collector=c
        th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
        p=server.server_port
        def fetch(method,url,headers=None):
            h=http.client.HTTPConnection("127.0.0.1",p,timeout=2)
            try:
                h.request(method,url,headers=headers or {})
                r=h.getresponse();return r.status,r.read()
            finally:h.close()
        try:
            self.assertEqual(fetch("GET","/"),(200,b"Line Monitor"))
            status,raw=fetch("GET","/api/status")
            self.assertEqual(status,200)
            self.assertEqual(json.loads(raw)["rows"][0]["state"],"Registered")
            self.assertNotIn(b"192.0.2.",raw)
            self.assertEqual(fetch("GET","/api/status",{"Host":"foreign.example"})[0],403)
            self.assertEqual(fetch("GET","/api/status",{"Origin":"https://foreign.example"})[0],403)
            self.assertEqual(fetch("POST","/api/status")[0],405)
            self.assertEqual(fetch("GET","/site.json")[0],404)
            c.snapshot=(time.monotonic()-40,c.result(FIX))
            self.assertEqual(json.loads(fetch("GET","/api/status")[1])["health"],"unavailable")
        finally:
            server.shutdown();server.server_close();th.join(2)


if __name__=="__main__":
    unittest.main(verbosity=2)

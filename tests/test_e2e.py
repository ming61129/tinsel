import copy, http.cookiejar, json, os, socket, subprocess, sys, tempfile, threading, time
import unittest, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import server as app

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]

class Client:
    def __init__(self,port):
        self.base=f"http://127.0.0.1:{port}"
        self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),urllib.request.ProxyHandler({}))
    def call(self,path,body=None,headers=None):
        h=dict(headers or {})
        data=None
        if body is not None:
            data=json.dumps(body).encode();h["Content-Type"]="application/json"
        req=urllib.request.Request(self.base+path,data=data,headers=h)
        try:
            r=self.opener.open(req,timeout=20)
        except urllib.error.HTTPError as e:
            r=e
        with r:
            raw=r.read()
            return r.status,(json.loads(raw) if "application/json" in r.headers.get("Content-Type","") else raw.decode())

class Gateway(BaseHTTPRequestHandler):
    calls=[]
    def log_message(self,*args):pass
    def reply(self,data,code=200):
        raw=json.dumps(data).encode()
        self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        Gateway.calls.append(("GET",self.path,dict(self.headers),None))
        base=f"http://127.0.0.1:{self.server.server_port}"
        if self.path=="/gateway/list":
            self.reply({"connections":[
                {"provider":"openrouter","gateway_base_url":base+"/gateway/openrouter/test","usage_snippet":base+"/gateway/openrouter/test/v1/chat/completions"},
                {"provider":"github","gateway_base_url":base+"/gateway/github/test"},
                {"provider":"box","gateway_base_url":base+"/gateway/box/test"}]})
        elif self.path.startswith("/gateway/github/test/repos/"):
            self.reply([{"number":7,"title":"Fix calendar labels"},{"number":8,"title":"A pull request","pull_request":{}}])
        elif self.path.startswith("/gateway/box/test/2.0/folders/0/items"):
            self.reply({"entries":[{"id":"42","type":"file","name":"notes.md","size":80}]})
        elif self.path=="/gateway/box/test/2.0/files/42/content":
            self.reply({"document":"Add: Read Box notes, 1 hour, due Friday"})
        else:self.reply({"error":"not found"},404)
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Gateway.calls.append(("POST",self.path,dict(self.headers),body))
        last=body["messages"][-1]
        user=next(m["content"] for m in reversed(body["messages"]) if m["role"]=="user")
        if "simulate outage" in user:
            return self.reply({"error":"unavailable"},503)
        if last["role"]=="tool":
            return self.reply({"choices":[{"message":{"role":"assistant","content":"I prepared two schedules for your review."}}]})
        if "Read Box notes" in user or "Box document" in user:
            ops=[{"op":"add_task","title":"Read Box notes","duration":60,"due_day":4}]
        else:
            ops=[{"op":"block","title":"Dentist","day":0,"start":"09:00","end":"12:00"},
                 {"op":"remember","text":"Keep Monday mornings free when possible."}]
        self.reply({"choices":[{"message":{"role":"assistant","content":None,"tool_calls":[
            {"id":"call_1","type":"function","function":{"name":"preview_changes","arguments":json.dumps({"operations":ops})}}
        ]}}]})

def assert_constraints(tc,plan):
    items=plan["items"]; by={i["id"]:i for i in items}
    for i in items:
        if i["kind"]!="task" or i["done"] or i["day"] is None:continue
        start=i["start"];end=start+i["duration"]
        tc.assertGreaterEqual(start,plan["prefs"]["start"])
        tc.assertLessEqual(end,plan["prefs"]["end"])
        tc.assertLessEqual(i["day"]*1440+end,i["deadline"])
        if not plan["prefs"]["weekend"]:tc.assertLess(i["day"],5)
        if plan["prefs"]["lunch"]:tc.assertFalse(start<780 and end>720)
        for other in items:
            if other["id"]!=i["id"]:tc.assertFalse(app.overlap(i,other),(i,other))
        for d in i["depends"]:
            dep=by[d]
            if not dep["done"]:
                tc.assertIsNotNone(dep["day"])
                tc.assertGreaterEqual(i["day"]*1440+start,dep["day"]*1440+dep["start"]+dep["duration"])

class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.gateway=ThreadingHTTPServer(("127.0.0.1",0),Gateway)
        threading.Thread(target=cls.gateway.serve_forever,daemon=True).start()
        cls.processes={}
        cls.ports={}
        cls.start("offline")
        cls.start("live")
    @classmethod
    def start(cls,name):
        port=free_port()
        env=dict(os.environ,PORT=str(port),HOST="127.0.0.1",
                 TINSEL_DB=str(Path(cls.tmp.name)/(name+".sqlite3")),
                 TINSEL_MODE="offline" if name=="offline" else "auto",
                 SPRITES_GATEWAY=f"http://127.0.0.1:{cls.gateway.server_port}/gateway",
                 TINSEL_OWNER_TOKEN="test-owner",
                 NO_PROXY="127.0.0.1,localhost",no_proxy="127.0.0.1,localhost")
        p=subprocess.Popen([sys.executable,str(ROOT/"server.py")],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        cls.processes[name]=p;cls.ports[name]=port
        for _ in range(100):
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/health",timeout=.2):return
            except OSError:time.sleep(.05)
        raise RuntimeError("Server did not start")
    @classmethod
    def stop(cls,name):
        p=cls.processes.pop(name)
        p.terminate()
        out=p.communicate(timeout=5)[0]
        if "Traceback" in out:print(out)
    @classmethod
    def tearDownClass(cls):
        for name in list(cls.processes):cls.stop(name)
        cls.gateway.shutdown();cls.gateway.server_close();cls.tmp.cleanup()

    def client(self,mode="offline"):
        c=Client(self.ports[mode]);self.assertEqual(c.call("/api/state")[0],200);return c

    def test_01_offline_workflow_and_isolation(self):
        c=self.client();other=self.client()
        initial=c.call("/api/state")[1]
        code,r=c.call("/api/chat",{"message":"Block Monday 09:00-12:00 for travel"})
        self.assertEqual(code,200,r)
        p=r["proposal"]
        self.assertEqual(p["alternatives"]["stable"]["moved"],2)
        self.assertEqual(c.call("/api/state")[1]["plan"],initial["plan"])
        for a in p["alternatives"].values():assert_constraints(self,a["plan"])
        code,applied=c.call("/api/apply",{"id":p["id"],"strategy":"earliest","label":"Travel"})
        self.assertEqual(code,200)
        self.assertEqual(applied["state"]["version"],2)
        self.assertEqual(other.call("/api/state")[1]["version"],1)
        self.assertEqual(c.call("/api/apply",{"id":p["id"]})[0],409)
        code,cal=c.call("/api/export.ics")
        self.assertEqual(code,200);self.assertIn("BEGIN:VCALENDAR",cal);self.assertIn("SUMMARY:Travel",cal)
        self.assertEqual(c.call("/api/undo",{"version":2})[1]["state"]["plan"],initial["plan"])

    def test_02_dependencies_and_impossible_tasks(self):
        c=self.client()
        code,r=c.call("/api/chat",{"message":"Add: Record video, 2 hours, due Thursday, high; Add: Publish video, 30 minutes, due Friday, after Record video"})
        self.assertEqual(code,200,r)
        plan=r["proposal"]["alternatives"]["stable"]["plan"]
        a=next(i for i in plan["items"] if i["title"]=="Record video")
        b=next(i for i in plan["items"] if i["title"]=="Publish video")
        self.assertEqual(b["depends"],[a["id"]])
        assert_constraints(self,plan)
        code,r=c.call("/api/preview",{"operations":[{"op":"add_task","title":"Impossible","duration":480,"due_day":0,"due":"10:00"}]})
        self.assertEqual(code,200)
        self.assertEqual(r["proposal"]["alternatives"]["stable"]["unscheduled"],1)
        code,r=c.call("/api/preview",{"operations":[{"op":"block","day":9,"title":"Bad","start":"09:00","end":"10:00"}]})
        self.assertEqual(code,400)
        s=app.seed();a,b=[i for i in s["items"] if i["kind"]=="task"][:2]
        a["depends"]=[b["id"]];b["depends"]=[a["id"]]
        with self.assertRaises(app.Problem):app.schedule(s)

    def test_03_stale_preview_import_and_security(self):
        c=self.client()
        _,one=c.call("/api/preview",{"operations":[{"op":"remember","text":"Protect Fridays"}]})
        _,two=c.call("/api/import-document",{"text":"# Notes\n- Add: Read feedback, 1 hour, due Friday"})
        self.assertEqual(c.call("/api/apply",{"id":two["proposal"]["id"]})[0],200)
        self.assertEqual(c.call("/api/apply",{"id":one["proposal"]["id"]})[0],409)
        _,three=c.call("/api/preview",{"operations":[{"op":"remember","text":"Protect Fridays"}]})
        code,r=c.call("/api/apply",{"id":three["proposal"]["id"]})
        self.assertIn("Protect Fridays",r["state"]["plan"]["memories"])
        self.assertEqual(c.call("/api/reset",{},{"Origin":"https://evil.example"})[0],403)
        self.assertEqual(c.call("/../server.py")[0],404)
        self.assertEqual(c.call("/api/chat",{"message":"Do something incomprehensible"})[0],400)

    def test_04_live_connectors(self):
        c=self.client("live")
        self.assertEqual(c.call("/api/state")[1]["status"]["engine"],"openrouter")
        code,r=c.call("/api/chat",{"message":"The dentist took my Monday morning"})
        self.assertEqual(code,200,r);self.assertIsNotNone(r["proposal"])
        self.assertEqual(r["state"]["chat"][-1]["engine"],"openrouter")
        code,r=c.call("/api/apply",{"id":r["proposal"]["id"],"strategy":"stable"})
        self.assertEqual(code,200)
        self.assertTrue(r["state"]["plan"]["memories"])
        self.assertEqual(c.call("/api/github",{"repo":"acme/project"})[0],403)
        self.assertEqual(c.call("/api/box")[0],403)
        auth={"X-Tinsel-Owner":"test-owner"}
        code,g=c.call("/api/github",{"repo":"acme/project"},auth)
        self.assertEqual(code,200,g)
        added=g["proposal"]["alternatives"]["stable"]["changes"]
        self.assertTrue(any("Fix calendar labels" in x["title"] for x in added))
        self.assertFalse(any("A pull request" in x["title"] for x in added))
        self.assertEqual(c.call("/api/box",headers=auth)[1]["files"][0]["id"],"42")
        code,b=c.call("/api/import-document",{"source":"box","id":"42"},auth)
        self.assertEqual(code,200,b);self.assertIsNotNone(b["proposal"])
        self.assertFalse(any(k.lower()=="authorization" for call in Gateway.calls for k in call[2]))
        code,r=c.call("/api/chat",{"message":"simulate outage"})
        self.assertEqual(code,400)
        code,r=c.call("/api/chat",{"message":"Block Friday 16:00-17:00 for call"})
        self.assertEqual(code,200,r)

    def test_05_restart_persistence(self):
        c=self.client("live")
        _,r=c.call("/api/preview",{"operations":[{"op":"clear"},{"op":"remember","text":"Persistent memory"}]})
        _,saved=c.call("/api/apply",{"id":r["proposal"]["id"]})
        self.stop("live");self.start("live")
        c.base=f"http://127.0.0.1:{self.ports['live']}"
        code,restored=c.call("/api/state")
        self.assertEqual(code,200)
        self.assertEqual(restored["plan"],saved["state"]["plan"])
        self.assertEqual(restored["history"],saved["state"]["history"])

if __name__=="__main__":
    unittest.main(verbosity=2)

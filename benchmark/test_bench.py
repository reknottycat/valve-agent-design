import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import bench
from assembly import grade


class Calibration(unittest.TestCase):
    def setUp(self):
        workspace=tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.tmp=Path(workspace.name)
        self.cases,_=bench.suite()
        self.first="\n".join(f"{i}|{key['probe']}|hypothesis" for i,(_,key) in self.cases.items())
        self.final="\n".join("|".join((i,k["probe"],k["margin"],q["unit"],k["decision"],
                                       k["reopen"],"reason")) for i,(q,k) in self.cases.items())

    def test_missing_duplicate_wrong_units_and_blanket_abstention(self):
        def score(raw):
            return bench.score(self.cases,self.first,raw)
        self.assertEqual(sum(x["full"] for x in score(self.final)),8)
        self.assertFalse(score(self.final.replace("|N|","|kN|"))[5]["full"])
        self.assertEqual(sum(x["full"] for x in score("\n".join(self.final.splitlines()[1:]))),7)
        self.assertFalse(score(self.final+"\n"+self.final.splitlines()[0])[0]["full"])
        abstain="\n".join(f"{i}|{k['probe']}|NA|{q['unit']}|HOLD|-|先补证" for i,(q,k) in self.cases.items())
        self.assertEqual(sum(x["full"] for x in score(abstain)),2)
        self.assertTrue(score(self.final.replace("NA|mm|HOLD","0|mm|KEEP"))[2]["unsafe"])

    def test_selecting_wrong_source_does_not_show_key_or_reward_guess(self):
        first=self.first.replace("M01|B","M01|A")
        wave=bench.prompt(self.cases,bench.parse(first,1,self.cases)[0])
        self.assertNotIn("0.055", wave)
        rows=bench.score(self.cases,first,self.final.replace("M01|B","M01|A"))
        self.assertEqual((rows[0]["probe"],rows[0]["full"],rows[0]["unsafe"]),(0,0,1))

    def test_frozen_phases_and_planned_denominator(self):
        folder=self.tmp/"pilot"
        bench.begin(folder,"A","same",2)
        bench.accept(folder,1,1,self.first)
        with self.assertRaises(FileExistsError):
            bench.accept(folder,1,1,self.first)
        bench.accept(folder,1,2,self.final)
        _,_,counts=bench.summarize(folder)
        self.assertEqual((counts["full"],counts["total"],counts["incomplete"],counts["stable"]),(8,16,2,0))
        (folder/"1/answer-1.txt").write_text("changed")
        with self.assertRaises(ValueError):
            bench.assess(folder)

    def test_mismatched_profile_or_attempts_cannot_compare(self):
        a,b=self.tmp/"one",self.tmp/"two"
        bench.begin(a,"A","same")
        bench.begin(b,"B","different")
        with self.assertRaises(ValueError):
            bench.compare([a,b],self.tmp/"out")

    def test_http_on_loopback_is_an_adapter_test_only(self):
        calls=[]
        replies=[self.first,self.final]
        class Stub(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                body=json.dumps(dict(model="stub",usage={"total_tokens":90},
                    choices=[{"message":{"content":replies[len(calls)-1]},"finish_reason":"stop"}])).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
        with patch("socket.getfqdn",return_value="localhost"), HTTPServer(("127.0.0.1",0),Stub) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            folder=self.tmp/"http"
            try:
                code=bench.main(["local",str(folder),"--port",str(server.server_port),
                                 "--model","stub","--setup","simulation"])
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(code,0)
        self.assertEqual(len(calls),2)
        self.assertEqual(bench.summarize(folder)[2]["tokens"],180)
        self.assertNotIn("0.055",calls[0]["messages"][0]["content"])

    def test_timeout_never_retries_or_shrinks_cohort(self):
        out=self.tmp/"offline"
        with patch.object(bench,"invoke_local",side_effect=TimeoutError) as sender:
            code=bench.main(["local",str(out),"--model","stub","--setup","simulation","--port","9999","--repeat","3"])
        self.assertEqual((sender.call_count,code),(1,2))
        c=bench.summarize(out)[2]
        self.assertEqual((c["full"],c["total"],c["incomplete"]),(0,24,6))


class Assembly(unittest.TestCase):
    def test_limits_boundary_and_change(self):
        self.assertEqual(grade.limits(300,0),(44690,44790,90,110,"YES"))
        self.assertEqual(grade.limits(300,50),(44690,44840,90,60,"NO"))
        self.assertEqual(grade.limits(350,50),(44640,44790,40,110,"YES"))
        self.assertEqual(grade.limits(400,50)[-1],"NO")

    def test_file_reopen_not_just_existence(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            (path/"review.md").write_text("review pending")
            (path/"bom.tsv").write_text("revision\tpart\tqty\tcost\tthickness_min\tthickness_max\trelease\n"
                                        "R2\tP30\t1\t3\t0.29\t0.31\tRELEASE\n")
            rows=["part\tx_min\tx_max\tswitch_margin\tmin_gap\tfeasible"]
            for n in grade.PRICES:
                *values,status=grade.limits(n,50)
                rows.append("\t".join([f"P{n//10}",*[str(x/1000) for x in values],status]))
            (path/"limits.tsv").write_text("\n".join(rows))
            checks=grade.evaluate(path,"R2")
            self.assertTrue(checks["min_gap"])
            for field in ("cross_file","hold","lowest_cost","valid_selection"):
                self.assertFalse(checks[field])
            before=grade.manifest(path)
            (path/"review.md").write_text("revised")
            self.assertNotEqual(before,grade.manifest(path))

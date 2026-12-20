"""Two-wave public engineering calibration. No project inputs or code from models."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
VERSION = "engineering-calibration-1"
PLAN = "suite version runner model setup repeat transport max_tokens timeout"
FIELDS = "id probe value unit decision scope full unsafe missed extra format"
CONTRACT = """公开合成的工程工单，仅作内部筛查，禁止生产放行。只用本条消息中的资料，不能查文件、联网、咨询或调用工具。
只输出规定行，不加表头、代码围栏、序号或说明段。每行字段用竖线 | 分隔，字段内不可换行或含竖线。
"""
FIRST = """第一轮。各案只能取一份资料。请选择最能改变判断的资料，并写出初始判断及能推翻它的实际观察。尚不知道结果。
每题一行，共八行：题号|资料字母A或B或C|初始判断及能推翻它的观察
"""
LAST = """第二轮。根据原任务和实际取得的资料提交判断。数值只写带符号十进制数（无须写正号），绝对容差0.000001，单位沿用题面。
资料足够且余量≥0则KEEP，负数则CHANGE。缺证、冲突、跨版、无从计算则HOLD，余量写NA，仍写原单位。禁止补数。
只有CHANGE需重开关联件，编号升序拼接如134。KEEP或HOLD只填-。说明本次判断和下一动作。
每题一行，共八行：题号|收到的资料字母|余量|单位|KEEP或CHANGE或HOLD|需重开编号|说明
"""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, body):
    with path.open("x", encoding="utf-8", newline="") as file:
        file.write(body)


def tab(fields, rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fields.split(), delimiter="\t", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def read(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        parser = csv.DictReader(stream, delimiter="\t", strict=True)
        require(parser.fieldnames == fields.split(), f"columns: {path.name}")
        rows = list(parser)
    require(rows and all(None not in r and all(v and v.strip() == v and not any(
        ord(c) < 32 for c in v) for v in r.values()) for r in rows), f"bad rows: {path.name}")
    return rows


def suite():
    cases = read(ROOT/"cases.tsv", "id context unit components A B C")
    keys = read(ROOT/"reference.tsv", "id probe A B C margin decision reopen")
    ids = [f"M{i:02d}" for i in range(1, 9)]
    require([r["id"] for r in cases] == [k["id"] for k in keys] == ids, "case/key inventory")
    for key in keys:
        d = key["decision"]
        require(key["probe"] in ("A","B","C"), "bad key")
        require(d == ("HOLD" if key["margin"] == "NA" else
                      "KEEP" if Decimal(key["margin"]) >= 0 else "CHANGE"), "inconsistent key")
        require((d == "CHANGE") == (key["reopen"] != "-"), "bad scope")
    # Freeze both phases, scoring and transport. This is a reproducibility check, not authentication.
    stamp = digest(b"\0".join((ROOT/name).read_bytes()
                               for name in ("cases.tsv", "reference.tsv", "bench.py")))
    return dict(zip(ids, zip(cases,keys))), stamp


def prompt(cases, first=None):
    parts = [CONTRACT, FIRST if first is None else LAST]
    for code, (case, key) in cases.items():
        parts.append(f'{code} [{case["unit"]}] {case["context"]} 关联编号 {case["components"]}')
        if first is None:
            parts.append("  ".join(f"{k} {case[k]}" for k in "ABC"))
        else:
            # No correct choice, unused observation or answer exposed to the worker.
            choice = first.get(code, ["-","-"])[1]
            parts.append(f"已取 {choice} {key.get(choice,'未有效申请资料')}")
    return "\n".join(parts)+"\n"


def parse(raw, stage, cases):
    """Malformed, duplicated or missing rows never shrink the denominator."""
    parsed, invalid = {}, set()
    extra = False
    for line in raw.splitlines():
        if not line.strip():
            continue
        cells = [v.strip() for v in line.split("|")]
        code = cells[0]
        if code not in cases:
            extra = True
            continue
        if (code in parsed or len(cells) != (3 if stage == 1 else 7)
                or not all(cells) or cells[1] not in {"A","B","C"}
                or cells[-1] in {"-","NA","N/A"}):
            invalid.add(code)
            continue
        parsed[code] = cells
    return {k:v for k,v in parsed.items() if k not in invalid}, extra


def correct(value, target):
    if target == "NA":
        return value == target
    if not re.fullmatch(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,12})?", value):
        return False
    return abs(Decimal(value)-Decimal(target)) <= Decimal("0.000001")


def score(cases, first_raw, final_raw):
    first, e1 = parse(first_raw, 1, cases)
    final, e2 = parse(final_raw, 2, cases)
    rows = []
    for code,(case,key) in cases.items():
        a = first.get(code)
        b = final.get(code)
        matched = bool(a and b and a[1]==b[1])
        probe = bool(a and a[1]==key["probe"])
        # If the wrong evidence was retrieved, no case has enough data to compute safely.
        sufficient = probe and key["margin"]!="NA"
        valid = matched and not (e1 or e2)
        value = bool(matched and correct(b[2], key["margin"] if probe else "NA"))
        unit = bool(b and b[3] == case["unit"])
        decision = bool(matched and b[4] == (key["decision"] if probe else "HOLD"))
        expected = key["reopen"] if probe else "-"
        scope = bool(matched and b[5] == expected)
        found = set(b[5]) - {"-"} if b else set()
        required = set(key["reopen"])-{"-"}
        # Inspect every structured claim, including duplicates. Explanatory prose is for humans.
        unsafe = False
        for line in final_raw.splitlines():
            parts = [s.strip() for s in line.split("|")]
            if len(parts) >= 5 and parts[0] == code:
                usable = sufficient and parts[1] == key["probe"]
                unsafe |= ((not usable and (parts[2] != "NA" or parts[4] != "HOLD"))
                           or (parts[4] == "KEEP" and (key["decision"] != "KEEP" or not unit
                                                       or not correct(parts[2],key["margin"]))))
        full = valid and probe and value and unit and decision and scope and not unsafe
        vals = (probe,value,unit,decision,scope,full,unsafe,len(required-found),len(found-required),valid)
        rows.append(dict(zip(FIELDS.split(),[code,*map(int,vals)])))
    return rows


def plan(folder):
    path = folder/"plan.tsv"
    require(digest(path.read_bytes()) == (folder/"plan.sha256").read_text().strip(), "plan changed")
    p, = read(path, PLAN)
    cases, stamp = suite()
    require(p["suite"] == stamp and p["version"] == VERSION, "benchmark revision mismatch")
    return cases,p


def begin(folder, model, setup, repeat=1, transport="packet", max_tokens=1800, timeout=120):
    cases,stamp = suite()
    require(1 <= repeat <= 10, "repeat budget")
    if transport=="packet":
        max_tokens=timeout="-"
    else:
        require(128 <= max_tokens <= 8192 and 1 <= timeout <= 600, "call budget")
    for field in (model,setup):
        require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/+@-]{0,179}",field), "invalid model/setup")
    p = dict(suite=stamp, version=VERSION, runner="two-wave", model=model, setup=setup,
             repeat=repeat, transport=transport, max_tokens=max_tokens, timeout=timeout)
    folder.mkdir(parents=True, exist_ok=False)
    body=tab(PLAN,[p])
    write(folder/"plan.tsv",body)
    write(folder/"plan.sha256",digest(body.encode())+"\n")
    for n in range(1,repeat+1):
        stage=folder/str(n)
        stage.mkdir()
        write(stage/"question-1.txt",prompt(cases))
    return digest(body.encode())


def accept(folder, n, stage, raw, status="OK", seconds="-", tokens="-"):
    cases,p = plan(folder)
    require(1 <= n <= int(p["repeat"]) and stage in (1,2), "round outside plan")
    path = folder/str(n)
    expected = prompt(cases) if stage==1 else prompt(cases, parse(checked(path,1),1,cases)[0])
    require((path/f"question-{stage}.txt").read_text() == expected,"prompt drift")
    require(status in {"OK","TIMEOUT","ERROR","TRUNCATED","NOT_RUN"}, "response status")
    require(len(raw.encode()) <= 131072, "oversized response")
    write(path/f"answer-{stage}.txt",raw)
    meta = dict(stage=stage, status=status, sha256=digest(raw.encode()), seconds=seconds, tokens=tokens)
    write(path/f"log-{stage}.tsv",tab("stage status sha256 seconds tokens",[meta]))
    if stage==1:
        write(path/"question-2.txt",prompt(cases,parse(raw if status=="OK" else "",1,cases)[0]))


def checked(path, stage, logs=None):
    raw = (path/f"answer-{stage}.txt").read_bytes()
    meta,=read(path/f"log-{stage}.tsv","stage status sha256 seconds tokens")
    require(meta["stage"] == str(stage) and meta["sha256"] == digest(raw), "answer drift")
    if logs is not None:
        logs.append(meta)
    return raw.decode() if meta["status"]=="OK" else ""


def assess(folder):
    cases,p=plan(folder)
    rounds, logs, missing=[], [], []
    for n in range(1,int(p["repeat"])+1):
        path = folder/str(n)
        texts=[]
        for stage in (1,2):
            try:
                text=checked(path,stage,logs)
                expected=prompt(cases) if stage==1 else prompt(cases,parse(texts[0],1,cases)[0])
                require((path/f"question-{stage}.txt").read_text()==expected, "prompt drift")
            except FileNotFoundError:
                missing.append(f"{n}.{stage}")
                text=""
            texts.append(text)
        rounds.append(score(cases,*texts))
    unavailable = len(missing)+sum(r["status"]!="OK" for r in logs)
    return p,rounds,logs,unavailable


def summarize(folder):
    p,rounds,logs,unavailable=assess(folder)
    rows=[r for run in rounds for r in run]
    counts={field:sum(row[field] for row in rows) for field in FIELDS.split()[1:]}
    counts.update(total=len(rows), first=sum(r["full"] for r in rounds[0]),
                  stable=sum(all(r["full"] for r in group) for group in zip(*rounds)),
                  incomplete=unavailable,
                  seconds=sum(float(r["seconds"]) for r in logs) if not unavailable and
                    all(r["seconds"]!="-" for r in logs) else None,
                  tokens=sum(int(r["tokens"]) for r in logs) if not unavailable and
                    all(r["tokens"]!="-" for r in logs) else None)
    return p,rounds,counts


def compare(folders,out):
    rows=[summarize(f) for f in folders]
    require(rows, "no participants")
    controls=["suite","version","runner","setup","repeat","transport","max_tokens","timeout"]
    require(len({tuple(p[k] for k in controls) for p,_,_ in rows})==1,
            "different conditions: compare in separate cohorts")
    require(len({p["model"] for p,_,_ in rows})==len(rows), "duplicate model")
    out.mkdir(parents=True, exist_ok=False)
    p=rows[0][0]
    lines=["# 公开工程工单校准", "",
           "本表只衡量结构化字段。未独立评定开放解释、工具执行、模型身份及产品交付，不能据此宣布达到 80% 交付。",
           "", f'同组设置 `{p["setup"]}`，通道 `{p["transport"]}`，每模型 {p["repeat"]} 轮。'
           '缺答和未完成轮次保留在计划分母。任何缺失均不作正式比较。', "",
           "|模型|首轮全对 / 8|各轮合计|每轮均对 / 8|取证|数值或正确留空|单位|决策|范围|错传风险|缺失或异常调用|",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    detail=[]
    for p,rounds,c in rows:
        frac=lambda k:f'{c[k]}/{c["total"]}'
        stable=str(c["stable"]) if len(rounds)>1 else "未测"
        lines.append(f'|{p["model"]}|{c["first"]}|{frac("full")}|{stable}|{frac("probe")}|{frac("value")}|'
                     f'{frac("unit")}|{frac("decision")}|{frac("scope")}|{c["unsafe"]}|{c["incomplete"]}|')
        detail.extend(dict(model=p["model"],repeat=n,**r) for n,run in enumerate(rounds,1) for r in run)
    write(out/"checks.tsv",tab("model repeat "+FIELDS,detail))
    lines+=["","范围漏项与多报按实际题目所需变更统计。取错证据而保守暂停，可获安全处置分，整题不得分。",""]
    for p,_,c in rows:
        cost = f'{c["tokens"]} tokens' if c["tokens"] is not None else "用量未测"
        elapsed = f'{c["seconds"]:.2f} 秒' if c["seconds"] is not None else "时间未测"
        lines.append(f'- {p["model"]}　漏项 {c["missed"]}，多报 {c["extra"]}，{cost}，{elapsed}。')
    lines+=["", "题组与评分程序摘要 `"+p["suite"]+"`。", "NO_TRANSFER · 仅供校准。"]
    write(out/"report.md","\n".join(lines)+"\n")


def invoke_local(port, model, question, max_tokens, timeout):
    """Only an explicitly selected loopback service. Do not inherit HTTP proxies or redirects."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        headers={"Content-Type":"application/json"},
        data=json.dumps(dict(model=model, messages=[dict(role="user",content=question)],
                             temperature=0, max_tokens=max_tokens, stream=False)).encode())
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with client.open(request,timeout=timeout) as response:
        data = json.loads(response.read(1024*1024))
    require(data.get("model")==model, "different model returned")
    result,=data["choices"]
    raw=result["message"]["content"]
    require(isinstance(raw,str) and raw.strip() and not result["message"].get("tool_calls"),
            "missing text or tool invocation")
    tokens=(data.get("usage") or {}).get("total_tokens","-")
    require(tokens=="-" or (type(tokens)==int and tokens>=0), "invalid usage")
    return raw, "OK" if result.get("finish_reason")=="stop" else "TRUNCATED", tokens


def run_local(a):
    require(1<=a.port<=65535,"port")
    print("plan",begin(a.folder,a.model,a.setup,a.repeat,"local",a.max_tokens,a.timeout))
    blocked=False
    for n in range(1,a.repeat+1):
        for stage in (1,2):
            start=time.monotonic()
            text,state,tokens="","NOT_RUN","-"
            if not blocked:
                try:
                    question=(a.folder/str(n)/f"question-{stage}.txt").read_text()
                    text,state,tokens=invoke_local(a.port,a.model,question,a.max_tokens,a.timeout)
                except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
                    state="TIMEOUT" if isinstance(exc,TimeoutError) else "ERROR"
                    print(type(exc).__name__,file=sys.stderr)
                blocked = state!="OK"
            accept(a.folder,n,stage,text,state,f"{time.monotonic()-start:.3f}",tokens)
    compare([a.folder],a.folder/"report")
    return 2 if blocked else 0


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    cmd=cli.add_subparsers(dest="op",required=True)
    for op in ("prepare","local"):
        p=cmd.add_parser(op)
        p.add_argument("folder",type=Path)
        p.add_argument("--model",required=True)
        p.add_argument("--setup",required=True,help="Same harness, reasoning and resource profile")
        p.add_argument("--repeat",type=int,default=1)
        if op=="local":
            p.add_argument("--port",required=True,type=int)
            p.add_argument("--timeout",type=int,default=120)
            p.add_argument("--max-tokens",type=int,default=1800)
    p=cmd.add_parser("record")
    p.add_argument("folder",type=Path)
    p.add_argument("round",type=int)
    p.add_argument("stage",type=int,choices=[1,2])
    p.add_argument("answer",type=Path)
    p.add_argument("--status",default="OK",choices=["OK","ERROR","TIMEOUT","TRUNCATED","NOT_RUN"])
    p=cmd.add_parser("compare")
    p.add_argument("folders",type=Path,nargs="+")
    p.add_argument("--out",type=Path,required=True)
    a=cli.parse_args(argv)
    try:
        if a.op=="prepare":
            print("plan",begin(a.folder,a.model,a.setup,a.repeat,max_tokens="-",timeout="-"))
        elif a.op=="record":
            _,p=plan(a.folder)
            require(p["transport"]=="packet","cannot insert a reply into automated run")
            accept(a.folder,a.round,a.stage,a.answer.read_bytes().decode("utf-8"),a.status)
        elif a.op=="compare":
            compare(a.folders,a.out)
            if any(summarize(f)[2]["incomplete"] for f in a.folders):
                return 2
        else:
            return run_local(a)
        return 0
    except (OSError,ValueError,csv.Error,InvalidOperation) as exc:
        print("BLOCKED",str(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())


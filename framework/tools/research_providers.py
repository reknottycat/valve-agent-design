"""Optional transports for the research worker, separate from the offline verifier.

Automatic research uses only public method vocabulary. The public vocabulary and URLs below are fixed
code, never copied from a task, file, model response or search result.
"""
import json
import subprocess
import shutil
import os
import tempfile
from pathlib import Path
from html.parser import HTMLParser
import re
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

from research_trace import require

MAX_RESPONSE = 2*1024*1024
PHRASES = {
    "screw_motion": "power screw lead angle torque self locking and backdrive",
    "relaxation": "under relaxation numerical solution",
    "convergence": "iterative convergence",
    "flow": "internal flow fluid mechanics",
    "flux_balance": "finite volume local flux conservation",
    "pressure": "pressure drop",
    "measurement": "measurement uncertainty",
    "vibration": "vibration dynamics",
    "verification": "engineering model assumptions, independent verification and validation",
    "reaction": "signed support reactions, unilateral contact and force and moment balance",
    "clearance": "signed clearance versus nonnegative separation and intersection",
    "geometry": "dimensional tolerances",
    "constraint": "kinematic constraints",
    "load": "mechanical load deflection",
    "rotation": "rotating machinery bearings",
    "heat": "thermal expansion",
    "seal": "seal leakage",
    "exposure": "fluid compatibility immersion",
    "fastener": "bolted joints preload",
    "durability": "fatigue and wear",
    "electric": "electrical machines",
    "material": "materials properties",
    "manufacture": "machining fixture design",
    "cutting": "machining toolpath planning",
    "access": "tool accessibility collision detection",
    "inspection": "dimensional inspection",
    "circular_sampling": "circular feature sampling measurement uncertainty",
}
NOTES = "https://doc.cfd.direct/notes/cfd-general-principles/under-relaxation"
ITERATION = "https://www.grc.nasa.gov/www/wind/valid/tutorial/iterconv.html"
CIRCLE = ("https://www.nist.gov/publications/estimation-measurement-uncertainty-"
          "small-circular-features-measured-coordinate")
CROSSREF = "https://api.crossref.org/works?"


def select(tags):
    """Choose one named text or a literature search, with a closed outbound vocabulary."""
    if ordered(tags)[:1]==["circular_sampling"]:
        return "TEXT", CIRCLE
    if "relaxation" in tags and set(tags) & {"pressure", "flow", "convergence"}:
        return "TEXT", NOTES
    if "convergence" in tags and set(tags) & {"pressure", "flow"}:
        return "TEXT", ITERATION
    ranked = ordered(tags)
    if ranked[:1] not in (["inspection"],["flux_balance"],["screw_motion"]) and {"manufacture","cutting","access"} <= set(ranked):
        ranked = ["cutting", "access", "manufacture"]
    subjects = [PHRASES[k] for k in ranked]
    if not subjects:
        return None
    return "LEAD", CROSSREF + urlencode({"query.bibliographic":" ".join(subjects[:3]),
                       "rows":4, "select":"title,DOI,issued", "filter":"type:journal-article"})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script","style","nav","footer","noscript","svg"}:
            self.hidden += 1
        if tag in {"p","li","h1","h2","h3","br","div"}:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script","style","nav","footer","noscript","svg"}:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.chunks.append(data)


def decode(kind, body):
    if kind == "TEXT":
        plain = Plain()
        plain.feed(body.decode("utf8"))
        return [" ".join(s.split()) for s in "".join(plain.chunks).splitlines() if s.strip()]
    require(kind=="LEAD","INVALID_RESPONSE_KIND")
    items = json.loads(body)["message"]["items"]
    require(isinstance(items,list),"INVALID_METADATA_LIST")
    out = []
    for item in items[:4]:
        require(isinstance(item,dict),"INVALID_METADATA_RECORD")
        doi = item.get("DOI","")
        title = item.get("title",[])
        if (isinstance(doi,str) and re.fullmatch(r"10\.\d{4,9}/[a-zA-Z0-9._()/;:+-]+",doi)
                and isinstance(title,list) and title and isinstance(title[0],str) and title[0].strip()):
            out.append("https://doi.org/" + doi + " " + " ".join(title[0].split())[:220])
    return out


def retrieve(tags):
    kind, url = select(tags)
    req = Request(url, headers={"User-Agent":"WF001-reference-check/1.0", "Accept-Encoding":"identity"})
    with build_opener(NoRedirect()).open(req, timeout=12) as res:
        require(res.status == 200 and res.geturl()==url, "UNEXPECTED_RESPONSE")
        require(res.headers.get_content_type() in ({"text/html","application/xhtml+xml"} if kind=="TEXT"
                                                  else {"application/json","application/vnd.crossref-api-message+json"}),
                "UNEXPECTED_CONTENT_TYPE")
        body = res.read(MAX_RESPONSE+1)
    require(0 < len(body) <= MAX_RESPONSE, "PUBLIC_SIZE")
    return kind, url, body


METHOD = {
    "screw_motion": "区分螺旋传动的导程、旋向、转角与轴移约束，以及摩擦和负载对驱动与反驱的影响。",
    "": "",
    "manufacture": "讨论主动选刀与整套夹持、工序余料和运动验证。如何用已知干涉和畅通路线核实仿真能力？优先服从项目指定平台，未指定时先开源，按缺口补原厂与商业候选。不假定已有设备或授权，不给机床参数。",
    "inspection": "讨论审图、标注和实际量测的可行性。找出尺寸合格而功能失效的可能，指出能排除此情形的证据。",
    "fluid": "讨论稳态数值求解的变量更新与可观测量。哪些证据能区分表面平稳与真正收敛？",
    "flux": "讨论有限体积法的局部守恒、网格和边界。怎样选择独立于待解释误差的比较尺度，区分局部集中与因果解释？",
    "materials": "讨论替换材料的等效性与服役条件，指出最小可比试验。",
}

def ordered(tags):
    """Respect ranked task concepts instead of the alphabetical/index order."""
    seq = sorted(tags) if isinstance(tags,(set,frozenset)) else tags
    return list(dict.fromkeys(k for k in seq if k in PHRASES))


def method_question(tags):
    ranked = ordered(tags)
    require(ranked,"NO_SAFE_CONCEPTS")
    templates = {"screw_motion":"screw_motion","flux_balance":"flux","cutting":"manufacture","manufacture":"manufacture","inspection":"inspection","relaxation":"fluid",
                 "convergence":"fluid","material":"materials","exposure":"materials"}
    template=next((templates[k] for k in ranked if k in templates),"")
    return ("研究主题 " + ", ".join(PHRASES[k] for k in ranked[:5]) +
            "。" + METHOD[template] + "作为工程方法复核者，提出两种竞争解释，各给一个能推翻它的最小观测。"
            "指出容易忽略的相邻部件或边界条件。仅给中文方法建议，300字以内。"
            "不提供据称的标准、数值、审批或放行结论。不访网、不调用工具、不读取文件或上下文、不另行委派。")


def codex_opinion(tags):
    """Use the current Codex ChatGPT sign-in, with no provider or key fallback.

    Never send a path, input, number, URL, user text, file or search result.
    Do not expose parent credentials to child processes or enable cloud jobs.
    """
    return _codex_call(method_question(tags))


def recovery_opinion(tags, *, challenge=False, reviewed=False):
    """Never interpolate case data, prior replies, paths or free-form error messages."""
    topic = ordered(tags) or ["verification"]
    stage = ("交付在复核中反复退回。请核对指标定义、实际检验对象与边界反例。"
             if reviewed else "派工执行多次未成功。请区分工具故障、输入缺失和方法失效。")
    aim = ("此前诊断未解决问题。换一条独立验证路线，从相反假设找会推翻修改的观测，"
           "给出不宜继续重试的条件。" if challenge else
           "请独立诊断，按区分能力选择一个与直接重试不同的验证方法，说明何时应停下补证。")
    return _codex_call(stage + aim + method_question(topic))


def _codex_call(question):
    exe=shutil.which("codex")
    require(exe and Path(exe).is_absolute(),"CODEX_NOT_FOUND")
    env={k:os.environ[k] for k in ("HOME","USER","PATH","CODEX_HOME","LANG","LC_ALL",
                                    "TMPDIR","SYSTEMROOT","USERPROFILE") if k in os.environ}
    with tempfile.TemporaryDirectory(prefix="engineering-opinion-") as tmp:
        def call(args, seconds, data=None):
            return subprocess.run([exe,*args],input=data,capture_output=True,text=True,env=env,
                                  cwd=tmp, timeout=seconds,encoding="utf8")
        auth=call(["login","status"],12)
        require(auth.returncode==0 and (auth.stdout+auth.stderr).strip()=="Logged in using ChatGPT",
                "CODEX_CHATGPT_SIGNIN_UNAVAILABLE")
        version=call(["--version"],12)
        require(version.returncode==0 and re.fullmatch(r"codex-cli [\w.-]+",version.stdout.strip()),
                "UNKNOWN_CODEX_CLIENT")
        args=["--no-daemon","-a","never","exec","--ignore-user-config","--ephemeral",
              "--skip-git-repo-check","--sandbox","read-only","--json","--color","never",
              "-c",'web_search="disabled"',"-c","project_doc_max_bytes=0"]
        for feature in ("shell_tool","plugins","memories","hooks","apps","multi_agent_v2"):
            args.extend(["--disable",feature])
        response=call(args+["-"],120,question)
        require(response.returncode==0,"CODEX_CALL_EXIT_"+str(response.returncode))
        require(len(response.stdout)<512000,"OVERSIZE_RESPONSE")
        events=[json.loads(line) for line in response.stdout.splitlines() if line.strip()]
    require(events and all(isinstance(e,dict) for e in events)
            and events[-1].get("type")=="turn.completed","INCOMPLETE_TURN")
    require(all(e.get("item",{}).get("type") in {"reasoning","agent_message"}
                for e in events if e.get("type") in {"item.started","item.completed"}),"UNEXPECTED_TOOL_USE")
    require(all(e.get("type") not in {"error","turn.failed"} for e in events),"CODEX_FAILED")
    items=[e["item"] for e in events if e.get("type")=="item.completed"]
    require(all(x["type"] in {"reasoning","agent_message"} for x in items),"UNEXPECTED_TOOL_USE")
    messages=[x.get("text","").strip() for x in items if x["type"]=="agent_message"]
    require(messages and 8<=len(messages[-1])<=5000,"NO_MODEL_REPLY")
    run,=[e["thread_id"] for e in events if e["type"]=="thread.started"]
    require(re.fullmatch(r"[a-zA-Z0-9_-]{8,100}",run),"MISSING_CALL_ID")
    return question,version.stdout.strip()+" / ChatGPT / "+run,messages[-1]

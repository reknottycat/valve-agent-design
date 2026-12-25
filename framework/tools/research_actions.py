"""WF-001: run bounded research once after the first proposal is sealed.

No proposal, approval or solver side effects. Keep excerpts and model output
outside the trusted case. A receipt is a record of work, not an engineering vote.
"""
import csv
from datetime import datetime, timezone
import subprocess
from pathlib import Path
import re
from types import SimpleNamespace

import research_consult as ledger
import research_sources as sources
import research_scope as scope
import research_providers as providers
import research_originals as originals
from research_trace import require, cited
from http.client import HTTPException

HEADER = "id\tnode\tmethod\tstatus\torigin\tsha256\tlocation\tversion\tnote"
KINDS = {"PASSAGE", "TEXT", "LEAD", "OPINION", "PROFILE"}
OPINION_ONLY = "OPINION_ONLY NO_AUTO_RESEARCH REQUIRES_ADJUDICATION"


def table(path):
    with path.open(encoding="utf8") as f:
        return list(csv.DictReader(f, delimiter="\t", strict=True))


def questions(folder, supplied, subject):
    """Reuse the SR index if present. Stop only the affected questions."""
    case = folder/"case"
    tasks = {r["id"]:r for r in sorted(table(case/"tasks.tsv"),key=lambda r:r["priority"])}
    initial = {r["id"]:r for r in table(case/"first.tsv")}
    gated = {}
    if any(b"\tgap\tstate\tsource\t" in raw.split(b"\n",1)[0] for _,raw in supplied):
        import scientific_research as sr
        index = "\t".join(sr.INDEX.split()).encode()
        seen=set()
        for _,raw in supplied:
            if raw.split(b"\n",1)[0].strip()!=index:
                continue
            for r in sr.rows(raw.decode(), sr.INDEX):
                key = r["issue"]
                require(r["id"] not in seen,"DUPLICATE_REQUEST")
                seen.add(r["id"])
                require(key in tasks, "UNKNOWN_RESEARCH_TASK")
                state = sr.gap_action(r)
                if any(r[k] in ("-", "?") for k in sr.SCOPE.split()):
                    state = "UNVERIFIED_SCOPE"
                if state=="covered":
                    good = any(p.name==Path(r["source"]).name and sources.sha(b)==r["sha256"]
                               and len(r["phrase"].strip())>=4 and b.decode().count(r["phrase"])==1
                               for p,b in supplied)
                    state = "REUSE_EVIDENCE" if good else "UNVERIFIED_COVERAGE"
                gated.setdefault(key, []).append(state)
    queries, decisions = [], []
    for key, task in tasks.items():
        if subject.startswith("issue-") and key != subject[6:]:
            continue
        r = initial[key]
        body = " ".join((r["anchor"],r["claim"],task["condition"],task["observation"],task["opposite"]))
        states = gated.get(key, [])
        # A supplied index bounds the questions to be looked up. It never
        # establishes the truth of a claim or supersedes an original reading.
        if not states:
            if gated:
                states = ["OUTSIDE_INDEX"]
            elif re.search(r"只能(?:通过|靠|依靠)?(?:同版)?(?:实测|台架|测量)|仅(?:能|可)由实测|实测专属", body):
                states = ["NEEDS_MEASUREMENT"]
            elif re.search(r"(?:原件|版本|来源|标准)(?:相互|仍有|存在)?冲突(?:未解|未消除|待裁决)",body):
                states = ["BLOCKED_CONFLICT"]
            else:
                states = ["search"]
        if "search" in states and not any(s.startswith(("BLOCKED","UNVERIFIED")) for s in states):
            queries.append((key,body))
        decisions.append((key, ",".join(states),task["decision"],task["opposite"]))
    require(decisions,"NO_ISSUE")
    return queries, decisions


def safe_error(exc):
    if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_0-9]{3,60}",str(exc)):
        return str(exc)
    return type(exc).__name__


def observation_node(report,queries):
    """Attach measurements only to an unambiguous question about the metric.

    The longest question is not a proxy for the meaning of a measurement.
    Multiple distinct metrics or ties can require explicit main-line review.
    """
    import io
    metrics={r["metric"] for r in csv.DictReader(io.StringIO("\n".join(report)),delimiter="\t")}
    aliases={"temp":"heat","temperature":"heat","delta_t_c":"heat","temperature_c":"heat",
             "torque":"fastener","deflection":"load","stress":"load","pressure":"pressure",
             "delta_p":"pressure","dp":"pressure","flow":"flow","velocity":"flow",
             "residual":"convergence","current":"electric","leakage":"seal","rpm":"rotation"}
    assignments=set()
    for metric in metrics:
        tags=sources.concepts(metric)
        name=metric.casefold()
        tags.update(v for k,v in aliases.items() if name==k or name.startswith(k+"_"))
        ranked=[(len(tags & sources.concepts(body)),node) for node,body in queries]
        best=max((score for score,_ in ranked),default=0)
        chosen=[node for score,node in ranked if score>0 and score==best]
        if len(chosen)!=1:
            return "-"
        assignments.add(chosen[0])
    return next(iter(assignments)) if len(assignments)==1 else "-"


def operate(root, folder, i, command, **data):
    return ledger.operation(root,folder,SimpleNamespace(command=command,round=i,consult=None,**data))


def owner(wf, folder, i):
    wf.check_case(folder)
    cfg = ledger.info(folder)
    require(cfg["mode"]=="auto" and cfg["state"]=="REQUESTED" and 1<=i<=ledger.CAP, "NOT_REQUESTED")
    directory = ledger.home(wf.ROOT,cfg["key"])
    subject,version,path=(directory/f"r{i}.tsv").read_text().rstrip("\n").split("\t")
    require(path==str(folder.resolve()) and version==cfg["version"],"NOT_ROUND_OWNER")
    pin = (folder/"first.pin").read_text().strip()
    wf.audit(folder,"first",pin,True)
    return directory, subject, pin


def stamp(path):
    return sources.sha(path.read_bytes())


def receipt_state(directory, i, rows, *, excerpt="-", summary="-",
                  reason="ROUND_RECEIPT", state=None):
    """Name the receipt state of a round in the quota ledger.

    The ledger lives next to the round markers in the shared Git area. It only
    accounts: a state says what came back, never that the answer is true.
    A NO_MATCH row becomes SEARCHED_NO_NEW only after a real search consumed
    LOOKUP_RESERVED and produced the sealed receipt; reservations, reuse and
    empty row sets stay AWAITING_PREVIOUS or UNCLASSIFIED, never SEARCHED_NO_NEW.
    """
    budget = ledger.budget
    if budget is None:
        return
    if state is None:
        mapped = (r if isinstance(r, dict) else dict(zip(HEADER.split("\t"), r)) for r in rows)
        state = budget.round_state(budget.result_state(r) for r in mapped)
    else:
        state = getattr(budget, str(state), str(state))
    budget.record(directory, decision_key=directory.name, round=i, state=state,
                  reason=reason, excerpt_sha=excerpt, summary_sha=summary,
                  decision_impact="-")


def manifest(out):
    return "".join(f"{stamp(p)}  {p.name}\n" for p in sorted(out.iterdir()) if p.name!="receipt.sha256")


def prioritize(wf, folder, queries, decisions):
    """Narrow, never expand, SR's allowed questions. Ignore unsealed advice."""
    if not (folder/"decision.sha256").exists():
        return queries,decisions,None
    projection=folder/"decision-first.tsv"
    require(wf.decisions(folder,"first")==projection.read_text(),"DECISION_DRIFT")
    candidates=table(projection)
    reasons={}
    for r in candidates:
        reasons.setdefault(r["node"],set()).add(r["next"])
    # A missing input or permission for an experiment does not itself switch
    # off research. Only explicitly non-discriminating comparisons spend no call.
    stop={n for n,v in reasons.items() if v<={"STOP_LOW_VALUE","STOP_SAME_PREDICTION"}}
    queries=[(n,b) for n,b in queries if n not in stop]
    decisions=[(n,"NO_CONTRAST" if n in stop and state=="search" else state,d,o)
               for n,state,d,o in decisions]
    focus=next((r["node"] for r in candidates if r["order"] in {"FIRST_REVIEW","PARALLEL"}
                and r["node"] in dict(queries)),None)
    return queries,decisions,focus


def early_reply_pin(folder,i,directory,pin):
    """Bind the pre-existing reply to this sealed question. An auto reply uses the same .reply format."""
    automatic = [directory/f"r{i}.{suffix}" for suffix in ("attempt","research","returned")]
    require(not any(p.exists() or p.is_symlink() for p in [*automatic,folder/f"research-{i}"]),
            "OPINION_RESEARCH_CONFLICT")
    receipt = directory/f"r{i}.reply"
    note = folder/f"opinion-{i}.md"
    require(receipt.is_file() and note.is_file() and not receipt.is_symlink() and not note.is_symlink(),
            "OPINION_DRIFT")
    opinion = stamp(note)
    require(receipt.read_text()==opinion,"OPINION_DRIFT")
    return ledger.key("\n".join((pin,stamp(directory/f"r{i}.tsv"),stamp(folder/f"question-{i}.md"),
                                  opinion)).encode())


def _usable(text, source=""):
    """A searchable body must survive the same content and token filters as find()."""
    lines = text.splitlines()
    if Path(source).suffix.lower() in {".csv", ".tsv"}:
        lines = lines[1:]
    return any(not scope.CONTENTS.search(line) and sources.tokens(line) for line in lines)


def _local_documents(index):
    docs, problems, checked = [], [], {}
    for entry, body in sources.documents(index):
        parent = entry.get("original", "-")
        if parent != "-" and parent not in checked:
            with Path(parent).open("rb") as raw:
                reason = originals.media_issue(parent, raw.read(1024))
            checked[parent] = reason
            if reason:
                problems.append((parent, entry["original_sha256"], reason))
        if not checked.get(parent) and _usable(body, entry["source"]):
            docs.append((entry, body))
    return docs, problems


def _scope_receipt(folder, out, queries):
    """Seal the actual searched terms and only unambiguous simulation-task links.

    A simulation task can opt in with id <branch>__<parameter>, its plan condition
    and the requested query in observation. These are existing sealed task fields.
    A general investigation is valid but cannot stop an unbound simulation gap.
    """
    with (out/"queries.tsv").open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("node", "text"))
        writer.writerows(queries)
    if not (folder/"simulation-plan.tsv").is_file():
        return
    fields = "branch revision condition parameter unit required_for".split()
    needs = {}
    for need in table(folder/"simulation-plan.tsv"):
        node = need["branch"] + "__" + need["parameter"]
        needs.setdefault(node, []).append(need)
    tasks = {task["id"]: task for task in table(folder/"case/tasks.tsv")}
    with (out/"gap-queries.tsv").open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow([*fields, "node", "query"])
        for node, text in queries:
            if len(needs.get(node, [])) != 1:
                continue
            need, = needs[node]
            task = tasks[node]
            term = task["observation"].strip()
            if (task["condition"] == need["condition"] and term and term in text
                    and need["required_for"] == "design"):
                writer.writerow([*(need[k] for k in fields), node, term])


def _local_query(index_sha, queries):
    return "local " + index_sha + " " + sources.sha(repr(queries).encode())


def perform(wf, folder, i, *, new=None):
    """Consume only remaining slots from the shared ledger. No automatic retries.

    Real-search boundary: operate(..., "lookup", query=...) only books a slot.
    Only a new LOOKUP_RESERVED opens the bounded search step; the rows it
    produces are sealed with results.tsv/receipt.sha256 and verified against
    originals and line ranges before the round receipt is recorded. A reused or
    refused booking never turns into a search result; a pre-registered original
    is still read and sha-checked before its passages are searched.
    """
    directory, subject, pin = owner(wf,folder,i)
    attempt = directory/f"r{i}.attempt"
    early = directory/f"r{i}.opinion-first"
    if attempt.exists() or early.exists():
        return "ALREADY_ATTEMPTED"
    if (directory/f"r{i}.reply").exists():
        ledger.atom(early,early_reply_pin(folder,i,directory,pin))
        return "ALREADY_ATTEMPTED"
    supplied = list(wf.attachments((folder/"case/main.md").read_bytes().decode()))
    queries, decisions = questions(folder,supplied,subject)
    queries,decisions,primary=prioritize(wf,folder,queries,decisions)
    if new is not None:
        require(subject=="evidence-"+sources.sha(new), "NEW_EVIDENCE_DRIFT")
    ledger.atom(attempt,pin)
    out = folder/f"research-{i}"
    out.mkdir()
    ledger.atom(out/"plan.tsv","node\tstate\tdecision\topposite\n"+"".join(
        "\t".join(row)+"\n" for row in decisions))
    versions = [Path(m.__file__) for m in (sources,scope,providers,originals,ledger)] + [Path(__file__)]
    if ledger.budget is not None:
        versions.append(Path(ledger.budget.__file__))
    ledger.atom(out/"worker.sha256","".join(f"{stamp(p)}  {p.name}\n" for p in versions))
    ledger.atom(out/"started.utc",datetime.now(timezone.utc).isoformat()+"\n")
    rows = []
    def add(key, method, status, origin="-", digest="-", location="-", version="-", note="-"):
        row = (f"R{i}-E{len(rows)+1}",key,method,status,origin,digest,location,version,note)
        rows.append([" ".join(str(x).split()) if j==8 else str(x) for j,x in enumerate(row)])
        require(not any(re.search(r"[\n\r\t]",v) for v in rows[-1]),"INVALID_RECEIPT_VALUE")

    bookings = {}

    def bounded(key,method,run,query=None):
        if query:
            status = operate(wf.ROOT,folder,i,"lookup",query=query)
            if not status.startswith("LOOKUP_RESERVED"):
                # Booking/reuse/limit is recorded as its own row; no search
                # runs and nothing here can become NO_MATCH/SEARCHED_NO_NEW.
                add(key,method,status)
                return
            slot = int(status.split()[1].split("/")[0])
            bookings[method] = f"lookup-{i}-{slot}.txt"
        try:
            run()
        except (OSError,ValueError,TypeError,SyntaxError,KeyError,IndexError,csv.Error,
                AttributeError, ArithmeticError, subprocess.SubprocessError, HTTPException) as exc:
            add(key,method,"BLOCKED",note=safe_error(exc))

    view = folder/"case/conditions.tsv"
    reader = None
    if (view.exists() and not new and subject.startswith("input-") and
            (folder/"case/assumptions.sha256").is_file()):
        import assumption_audit as aa
        reader=aa.check_return(folder/"case",not wf.user_stops((folder/"request.md").read_text(),"model"))
        if reader=="SELF":
            reader=None
    if not queries:
        add("-", "scope", "NO_LOOKUP", note="See plan.tsv, preserve main review")
    else:
        focus = primary or queries[0][0]
        request=(folder/"request.md").read_text()
        # Local search still spans all admissible questions. The single
        # bounded outside call must address the selected question.
        # A named follow-up is scoped to its sealed task. Keep the complete
        # request for channel permissions, never for importing sibling topics.
        context = "" if subject.startswith("issue-") else request
        tags=scope.topics(context,[(focus,dict(queries)[focus])] if primary else queries)
        if not tags and "material" in context.casefold():
            tags=["material"]
        ledger.atom(out/"topics.txt"," ".join(tags)+"\n")
        public_disabled=wf.user_stops(request,"public")
        model_disabled=wf.user_stops(request,"model")
        # Measure a counterexample from supplied traces before spending any lookup.
        inputs = [(Path("evidence.tsv"), new)] if new is not None else supplied
        def numeric():
            for n,(_,raw) in enumerate(inputs):
                report = sources.observations(raw)
                if report:
                    name = f"observations-{n}.tsv"
                    (out/name).write_bytes(raw)
                    ledger.atom(out/f"profile-{n}.tsv","\n".join(report)+"\n")
                    add(observation_node(report,queries),"observations","PROFILE",name,sources.sha(raw),
                        f"profile-{n}.tsv","ordinal-v1","Compare full and last fifth ranges, no acceptance threshold")
        bounded(focus,"observations",numeric)
        if new is not None and not rows:
            add(focus,"observations","UNSTRUCTURED",note="New material requires an explicit main review")
        if new is not None:
            # Additional measurements do not warrant an identical generic search.
            add(focus,"scope","NEW_MATERIAL_ONLY",note="Reassess locally. No repeated external call.")
        if new is None:
            library = directory.parent/"library.tsv"
            cards = directory.parent/"methods.sha256"
            if library.is_file() or cards.exists():
                def local():
                    # An optional methods index shares the existing local lookup.
                    # Keep its provenance and failures separate from source passages.
                    if cards.exists():
                        try:
                            ref,hits = sources.method_cards(directory.parent,queries)
                            if hits:
                                path,token = ref
                                (out/"methods.tsv").write_bytes(sources.raw(path))
                                for _,line,key,r in hits:
                                    add(key,"method-card","LEAD","methods.tsv",token,
                                        f"{line}-{line}",r["revision"],r["id"]+" · "+r["structure"]+
                                        " · "+r["exclude"]+" · CANDIDATE NO_TRANSFER")
                            else:
                                add(focus,"method-card","CACHE_ONLY_MISS")
                        except (OSError,ValueError,UnicodeError) as exc:
                            add(focus,"method-card","BLOCKED",note=safe_error(exc))
                    if not library.is_file():
                        add(focus,"local","NO_LIBRARY")
                        return
                    original=sources.raw(library)
                    require(sources.sha(original)==lib_pin,"LIBRARY_CHANGED")
                    (out/"library.tsv").write_bytes(original)
                    docs, problems = _local_documents(out/"library.tsv")
                    for parent, digest, reason in problems:
                        add(focus, "local", "BLOCKED", parent, digest, note=reason)
                    if not docs and problems:
                        return
                    require(docs, "MISSING_ORIGINAL")
                    hits = scope.find(queries, docs, topics=tags)
                    if not hits and not problems:
                        add(focus, "local", "NO_MATCH", "library.tsv", lib_pin, bookings["local"])
                    for _,key,doc,lo,hi,matched,words in hits:
                        add(key,"local","PASSAGE",doc["source"],doc["sha256"],f"{lo}-{hi}",
                            doc["revision"]," ".join((matched+words)[:12]))
                try:
                    lib_pin=sources.sha(sources.raw(library)) if library.is_file() else "methods-only"
                except (OSError,ValueError) as exc:
                    add(focus,"local","BLOCKED",note=safe_error(exc))
                else:
                    bounded(focus,"local",local,_local_query(lib_pin, queries))
            else:
                add(focus,"local","NO_LIBRARY")
            choice = providers.select(tags)
            if not public_disabled and choice:
                cached=None
                conflict=False
                if choice[0]=="TEXT":
                    try:
                        cached=originals.retrieve(directory.parent,choice[1])
                    except (OSError,ValueError,TypeError,KeyError,csv.Error) as exc:
                        conflict=safe_error(exc)=="SNAPSHOT_VERSION_CONFLICT"
                        add(focus,"original","BLOCKED",note=safe_error(exc))
                def public():
                    if cached:
                        kind,url=choice
                        raw,version,record=cached
                        (out/"original.tsv").write_bytes(record)
                        method="original"
                    else:
                        kind,url,raw = providers.retrieve(tags)
                        version="retrieved"
                        method="public"
                    (out/"public.raw").write_bytes(raw)
                    lines = providers.decode(kind,raw)
                    ledger.atom(out/"public.txt","\n".join(lines)+"\n")
                    require(lines,"NO_PUBLIC_TEXT")
                    origin = {"source":url,"sha256":sources.sha(raw),"revision":"retrieved"}
                    if kind=="LEAD":
                        add(focus,"public","LEAD",url,origin["sha256"],"1-"+str(len(lines)),
                            "retrieved","Bibliographic metadata only")
                        return
                    hits = scope.find(queries,[(origin,"\n".join(lines))],1)
                    if not hits:
                        require(_usable("\n".join(lines)), "NO_PUBLIC_TEXT")
                        # A cached original is reused without a lookup ticket. Its
                        # absence of hits cannot certify a new search.
                        if cached:
                            add(focus, method, "CACHE_ONLY_MISS", url, origin["sha256"], version=version)
                        else:
                            add(focus, method, "NO_MATCH", url, origin["sha256"], bookings[method], version)
                    for _,key,_,lo,hi,matched,_ in hits:
                        add(key,method,"TEXT",url,origin["sha256"],f"{lo}-{hi}",
                            version," ".join(matched))
                if not conflict:
                    bounded(focus,"original" if cached else "public",public,None if cached else "public "+choice[1])
            else:
                add(focus,"public","USER_DISABLED" if public_disabled else "NO_SAFE_QUERY")

            if reader:
                # The host already obtained a source-only view in this round.
                # Keep the lookup budget and do not ask a second generic question.
                pass
            elif not model_disabled and tags:
                def opinion():
                    question=providers.method_question(tags)
                    ledger.atom(out/"method.txt",question+"\n")
                    q,actual,answer=providers.codex_opinion(tags)
                    require(q==question,"CHANGED_TOPIC")
                    ledger.atom(out/"advice.txt",answer+"\n")
                    add(focus,"model","OPINION","advice.txt",stamp(out/"advice.txt"),"all",actual,
                        "Codex internal method review, not independent approval")
                bounded(focus,"model",opinion)
            else:
                add(focus,"model","USER_DISABLED" if model_disabled else "NO_SAFE_QUERY")
    if reader:
        pick,=[r["id"] for r in table(folder/"case/first.tsv") if r["kind"]=="pick"]
        ledger.atom(out/"advice.txt",view.read_text())
        add(pick,"source-review","OPINION","advice.txt",stamp(out/"advice.txt"),"all",reader,
            "Host-reported reader. Check the individual dispositions, not a signature.")
    has_miss = any(r[3] == "NO_MATCH" for r in rows)
    if has_miss:
        _scope_receipt(folder, out, queries)
    ledger.atom(out/"results.tsv",HEADER+"\n"+"".join("\t".join(row)+"\n" for row in rows))
    ledger.atom(out/"receipt.sha256",manifest(out))
    ledger.atom(directory/f"r{i}.research",stamp(out/"receipt.sha256"))
    if any(r[3] in KINDS for r in rows):
        ledger.atom(directory/f"r{i}.returned",stamp(out/"receipt.sha256"))
    if any(r[3]=="OPINION" for r in rows):
        result = operate(wf.ROOT,folder,i,"reply",opinion=out/"advice.txt",author=reader or "Codex internal method review")
        require(result=="OPINION_RECORDED","OPINION_UNRECORDED")
    if has_miss:
        try:
            checked = verified_results(folder, i, directory, pin)
        except (OSError, ValueError, IndexError, KeyError, csv.Error) as exc:
            receipt_state(directory, i, [], reason=safe_error(exc), state=ledger.receipt_problem(exc))
            raise
    receipt_state(directory, i, checked if has_miss else rows,
                  excerpt=stamp(out/"results.tsv"), summary=stamp(out/"receipt.sha256"))
    return " ".join(r[0]+"/"+r[2]+"="+r[3] for r in rows)


def _verify_miss(row, out, directory, i):
    """Recheck the exact slot and sealed originals offline. Never reserve or retry."""
    method = row["method"]
    require(method in ("local", "public") and directory is not None, "MISSING_RECEIPT")
    locations = {f"lookup-{i}-{j}.txt": directory/f"r{i}.lookup{j}"
                 for j in range(1, ledger.LOOKUPS+1)}
    name = row["location"]
    require(name in locations, "MISSING_RECEIPT")
    query, ticket = out.parent/name, locations[name]
    for path in (query, ticket, out/"queries.tsv"):
        require(path.is_file() and not path.is_symlink(), "MISSING_RECEIPT")
    terms = [(r["node"], r["text"]) for r in table(out/"queries.tsv")]
    require(terms and all(n and t and t.strip() for n,t in terms)
            and row["node"] in dict(terms), "MISSING_RECEIPT")
    if method == "local":
        index = out/"library.tsv"
        require(row["origin"] == "library.tsv" and stamp(index) == row["sha256"], "INDEX_DRIFT")
        expected = _local_query(row["sha256"], terms)
        docs, problems = _local_documents(index)
        require(docs and not problems, "MISSING_ORIGINAL")
    else:
        expected = "public " + row["origin"]
        raw = (out/"public.raw").read_bytes()
        require(sources.sha(raw) == row["sha256"], "SOURCE_DRIFT")
        lines = providers.decode("TEXT", raw)
        require(lines == (out/"public.txt").read_text().splitlines(), "DECODE_DRIFT")
        require(_usable("\n".join(lines)), "MISSING_ORIGINAL")
    expected = " ".join(expected.casefold().split())
    require(query.read_text() == expected + "\n" and ticket.read_text() == sources.sha(expected.encode()),
            "LOOKUP_DRIFT")


def check_item(row, out, verified_originals, *, directory=None, i=None):
    """Confirm source and location still exist. Contents are untrusted evidence."""
    status = row["status"]
    if status == "NO_MATCH":
        return _verify_miss(row, out, directory, i)
    if status not in KINDS:
        return
    if status=="PASSAGE":
        data = sources.raw(Path(row["origin"]))
        entry, = [r for r in table(out/"library.tsv") if r["source"]==row["origin"]]
        require(entry["sha256"]==row["sha256"] and entry["revision"]==row["version"],"INDEX_DRIFT")
        if entry.get("original","-")!="-":
            original=Path(entry["original"])
            expected=entry["original_sha256"]
            if (original,expected) not in verified_originals:
                require(original.is_file() and original.stat().st_size<=sources.MAX_TOTAL,"MISSING_ORIGINAL")
                import hashlib
                with original.open("rb") as f:
                    require(not originals.media_issue(original,f.read(1024)),"UNSUPPORTED_ORIGINAL")
                    f.seek(0)
                    require(hashlib.file_digest(f,"sha256").hexdigest()==expected,"ORIGINAL_DRIFT")
                verified_originals.add((original,expected))
        lines = data.decode().splitlines()
    elif status=="LEAD" and row["method"]=="method-card":
        require(row["origin"]=="methods.tsv", "METHOD_ORIGIN")
        data=sources.raw(out/"methods.tsv")
        lines=data.decode("utf-8-sig").splitlines()
    elif status in {"TEXT", "LEAD"}:
        data = (out/"public.raw").read_bytes()
        if row["method"]=="original":
            meta,=table(out/"original.tsv")
            require((meta["origin"],meta["sha256"],meta["edition"])==
                    (row["origin"],row["sha256"],row["version"]),"SNAPSHOT_BINDING")
            require(stamp(Path(meta["file"]))==row["sha256"],"ORIGINAL_DRIFT")
        lines = providers.decode(status,data)
        require(lines==(out/"public.txt").read_text().splitlines(),"DECODE_DRIFT")
    else:
        require(Path(row["origin"]).name==row["origin"],"INVALID_ARTIFACT")
        data = (out/row["origin"]).read_bytes()
        if status=="PROFILE":
            loc = row["location"]
            require(Path(loc).name==loc and sources.observations(data)==(out/loc).read_text().splitlines(),
                    "STATISTIC_DRIFT")
        lines = None
    require(sources.sha(data)==row["sha256"],"SOURCE_DRIFT")
    if lines is not None:
        a,b = map(int,row["location"].split("-"))
        require(1<=a<=b<=len(lines),"NO_LOCATION")


def review(wf,folder,i):
    directory,_,pin = owner(wf,folder,i)
    return review_return(folder,i,directory,pin)


def draft_links(folder):
    """Give concrete citations before a draft is frozen. Never infer a decision."""
    case=folder/"case"
    note=case/"later.md"
    draft=note.read_text() if note.is_file() else ""
    targets={}
    for i in range(1,ledger.CAP+1):
        out=folder/f"research-{i}"
        if not out.exists():
            continue
        require((out/"receipt.sha256").read_text()==manifest(out),"RESULT_DRIFT")
        for row in table(out/"results.tsv"):
            if row["status"] in KINDS:
                require(re.fullmatch(rf"R{i}-E\d+",row["id"]),"BAD_CITATION")
                targets.setdefault(row["node"],[]).append("["+row["id"]+"]")
    result=[]
    for node,tags in targets.items():
        lines=[line for line in draft.splitlines() if all(t in line for t in tags)]
        state="CHECK_ANCHOR"
        if any(draft.count(t)!=1 for t in tags):
            state="MISSING_OR_DUPLICATE"
        elif not lines:
            state="CHECK_SHARED_ANCHOR"
        result.append((node," ".join(tags),state))
    return result


def reuse(wf,folder):
    """Check the owner's actual returned bytes. No lookup, reply or new opinion."""
    cfg=ledger.info(folder)
    require(cfg["state"]=="REUSE" and cfg["mode"]=="auto","NOT_REUSE")
    old=Path(cfg["previous"])
    require(old.is_absolute() and wf.prior_identity(old)==cfg["key"],"REUSE_KEY_DRIFT")
    prior=ledger.info(old)
    require(prior["version"]==cfg["version"] and prior["round"]==cfg["round"],"REUSE_VERSION_DRIFT")
    i=int(prior["round"])
    index=ledger.home(wf.ROOT,cfg["key"])
    if not (old/"update.pin").is_file() or not any(
            (index/f"r{i}.{kind}").is_file() for kind in ("research","opinion-first")):
        return "PRIOR_NOT_VERIFIED"
    if (old/"start.sha256").read_text()!=wf.manifest(old):
        raise ValueError("PRIOR_INPUT_DRIFT")
    if (old/"decision.sha256").exists() and (old/"decision.sha256").read_text()!=wf.implementation(wf.DECIDER):
        return "PRIOR_VERSION_REVIEW"
    for stage in ("first","impact","update"):
        wf.audit(old,stage,(old/(stage+".pin")).read_text().strip(),False)
        wf.verify_decisions(old,stage)
    current=(folder/"case/first.tsv").read_bytes()
    if current!=(old/"case/first.tsv").read_bytes() or not (folder/"case/tasks.tsv").is_file() or (
            folder/"case/tasks.tsv").read_bytes()!=(old/"case/tasks.tsv").read_bytes():
        return "PRIOR_SCOPE_REVIEW"
    prev,now=old/"case/trials.tsv",folder/"case/trials.tsv"
    if prev.exists()!=now.exists() or (prev.exists() and prev.read_bytes()!=now.read_bytes()):
        return "PRIOR_SCOPE_REVIEW"
    supplied=list(wf.attachments((folder/"case/main.md").read_bytes().decode()))
    queries,_=questions(folder,supplied,"input-")
    pin=(old/"first.pin").read_text().strip()
    return review_return(old,i,index,pin,questions_now=queries)


def verified_results(folder,i,directory,pin):
    """Read sealed output before a follow-up, reuse or adjudication. No calls or writes."""
    out = folder/f"research-{i}"
    receipt = directory/f"r{i}.research"
    early = directory/f"r{i}.opinion-first"
    only = early.is_file()
    if only:
        require(not early.is_symlink() and early.read_text()==early_reply_pin(folder,i,directory,pin),
                "OPINION_BINDING_DRIFT")
    else:
        attempt = directory/f"r{i}.attempt"
        require(receipt.is_file() and attempt.is_file() and attempt.read_text()==pin,"MISSING_RECEIPT")
        require(receipt.read_text()==stamp(out/"receipt.sha256") and
                (out/"receipt.sha256").read_text()==manifest(out),"RESULT_DRIFT")
    charged = 0
    if ledger.budget is not None:
        charged = next((int(r["lookup_used"]) for r in ledger.budget.read(directory)
                        if r["round"] == str(i)), 0)
    for j in range(1,ledger.LOOKUPS+1):
        lookup = directory/f"r{i}.lookup{j}"
        file = folder/f"lookup-{i}-{j}.txt"
        if j <= charged or file.exists() or lookup.exists():
            require(file.is_file() and lookup.is_file() and not file.is_symlink()
                    and not lookup.is_symlink(), "MISSING_RECEIPT")
            raw = file.read_text().strip()
            require(raw and lookup.read_text()==sources.sha(raw.encode()), "LOOKUP_DRIFT")
    if only:
        return None
    results = table(out/"results.tsv")
    require(results and list(results[0])==HEADER.split("\t"),"INVALID_RESULTS")
    for n, row in enumerate(results):
        if row["status"] == "NO_MATCH":
            check_item(row, out, set(), directory=directory, i=i)
            results[n] = ledger.CheckedMiss(row)
    returned = directory/f"r{i}.returned"
    if any(r["status"] in KINDS for r in results):
        require(returned.is_file(), "MISSING_RECEIPT")
        require(returned.read_text()==receipt.read_text(), "RETURN_DRIFT")
    else:
        require(not returned.exists(), "RETURN_DRIFT")
    return results


def verify_item(row, folder, i, directory, verified_originals):
    out = folder/f"research-{i}"
    if not isinstance(row, ledger.CheckedMiss):
        check_item(row, out, verified_originals, directory=directory, i=i)
    if row["status"]=="OPINION":
        if row["method"]=="source-review":
            require((out/"advice.txt").read_bytes()==(folder/"case/conditions.tsv").read_bytes(),
                    "SOURCE_REVIEW_DRIFT")
        advice = folder/f"opinion-{i}.md"
        require((directory/f"r{i}.reply").read_text()==stamp(advice) and
                advice.read_text().endswith((out/"advice.txt").read_text()),"OPINION_DRIFT")


def review_return(folder,i,directory,pin,questions_now=None):
    out = folder/f"research-{i}"
    try:
        results = verified_results(folder,i,directory,pin)
    except (OSError,ValueError,KeyError,IndexError,csv.Error) as exc:
        receipt_state(directory, i, [], reason=safe_error(exc), state=ledger.receipt_problem(exc))
        raise
    if results is None:
        if ledger.budget is not None:
            ledger.budget.record(directory, decision_key=directory.name, round=i, reverified=True,
                                 state=ledger.budget.ANSWERED, reason="OPINION_REVERIFIED")
        return OPINION_ONLY
    case = folder/"case"
    later = (case/"later.md").read_text()
    decisions = {r["id"]:r for r in table(case/"update.tsv")}
    notes = []
    problems = []
    verified_originals=set()
    for row in results:
        key,row_id = row["node"],row["id"]
        state = row["status"]
        if state in KINDS:
            try:
                verify_item(row,folder,i,directory,verified_originals)
                if state=="PROFILE" and questions_now is not None:
                    profile=(out/row["location"]).read_text().splitlines()
                    new=observation_node(profile,questions_now)
                    if new!=key:
                        notes.append(f"{row_id}/{key}=PROFILE_REVIEW_ASSIGNMENT_{new}")
                        continue
                if state=="PROFILE" and key=="-":
                    notes.append(f"{row_id}/-={state}_PENDING_ASSIGNMENT")
                    continue
                decision = decisions[key]
                tag = "["+row_id+"]"
                anchor = decision["anchor"]
                linked = (cited(anchor,later) and later.count(tag)==1 and
                          any(tag in line and anchor in line for line in later.splitlines()))
                state += ("_LINKED_"+decision["action"] if linked else "_PENDING_DECISION")
            except (OSError,ValueError,KeyError,IndexError,csv.Error) as exc:
                problems.append((ledger.receipt_problem(exc), safe_error(exc)))
                state = "BLOCKED_"+safe_error(exc)
        notes.append(f"{row_id}/{key}={state}")
    # A successful replay does not turn an empty or blocked round into an answer.
    if problems and ledger.budget is not None:
        state = ledger.budget.round_state(s for s, _ in problems)
        reason = next(r for s, r in problems if s == state)
        receipt_state(directory, i, [], reason=reason, state=state)
    elif ledger.budget is not None:
        budget = ledger.budget
        budget.record(directory, decision_key=directory.name, round=i, reverified=True,
                      state=budget.round_state(budget.result_state(r) for r in results),
                      reason="ORIGINAL_REVERIFIED", excerpt_sha=stamp(out/"results.tsv"),
                      summary_sha=stamp(out/"receipt.sha256"))
    return " ".join(notes)

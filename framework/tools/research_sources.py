"""Retrieval over approved original texts, after first-stage sealing only.

A library is a local allow-list, not a crawler. No shell, model or public search
receives any library paths, queries derived from private text or document bytes.
"""
import csv
import hashlib
import math
import re
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from research_trace import require

MAX_BYTES = 4 * 1024 * 1024
MAX_TOTAL = 96 * 1024 * 1024
MAX_DOCS = 1024
TEXT = {".txt", ".md", ".tsv", ".csv", ".c", ".cpp", ".h", ".rst"}
HEADER = ("source", "sha256", "revision")
# This bilingual vocabulary expands short queries, it never prescribes a
# component chain, engineering limit, source location or expected conclusion.
VOCAB = {
    "relaxation": "松弛 under-relaxation relaxation relax relaxfactor previter",
    "pressure": "压力 差压 压差 压降 压强 pressure pressurecorrector",
    "convergence": "收敛 残差 迭代 convergence residual tolerance iteration",
    "flow": "流量 流动 流体 流速 水流 回流 流道 flow flux velocity turbulence",
    "measurement": "测量 测压 取压 仪表 测孔 传感器 measurement transducer sensor calibration",
    "vibration": "振动 振荡 波动 共振 动态 瞬态 vibration oscillation resonance transient",
    "heat": "温度 热胀 膨胀 温升 热态 受热 升温 导热 temperature thermal expansion heat",
    "constraint": "约束 限位 支撑 支承 支点 定位 constraint restraint support retention",
    "load": "承载 受力 载荷 力矩 重力 挠度 弯矩 load deflection stress moment",
    "rotation": "轴承 轴颈 轴向 径向 转速 偏心 转子 bearing shaft radial eccentricity rotor",
    "geometry": "间隙 过盈 配合 公差 直径 间距 同轴 装配 尺寸 容积 余量 空间 dimensional volume dimensions assembly tolerance interference clearance fit diameter",
    "seal": "泄漏 密封 压缩率 垫片 形圈 seal seals sealing leakage gasket gland squeeze compression",
    "durability": "疲劳 磨损 疲劳寿命 腐蚀 老化 fatigue wear corrosion life durability",
    "material": "材料 牌号 合金 试样 热处理 硬度 供方 material materials alloy hardness elastomer compound rubber",
    "manufacture": "工艺 铸造 加工 毛坯 夹具 制造 装夹 机加工 刀柄 工序 工序卡 进刀 工装 machining casting manufacture fixture fixtures clamping workholding",
    "cutting": "镗削 切削 进给 镗孔 镗刀 铣削 钻削 刀具 刀杆 车削 刀路 刀头 铰孔 镗孔 悬伸 milling cutting boring toolpath drilling cutter overhang turning reaming",
    "access": "可达 碰撞 干涉 伸入 退出 路径 行程 进退 运动 剩余余量 approach collision reach accessibility swept",
    "inspection": "审图 基准 标注 尺寸 检验 尺寸链 图纸 料表 inspection datum dimension drawing",
    "exposure": "介质 浸泡 液体 清洗 溶剂 相容性 溶胀 添加剂 润滑剂 immersion compatibility solvent exposure fluid swell swelling",
    "fastener": "螺栓 预紧 夹紧 螺纹 螺母 拧紧 扭矩 fastener bolt preload thread torque",
    "electric": "电流 绕组 功率 绝缘 电阻 winding electric insulation resistance current",
}
TOKEN = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{2,}|[\u3400-\u9fff]{2,}")
STOP = set("需要 进行 情况 可能 影响 研究 确认 未定 资料 设计 是否 验证 复核 检查 条件 给出 变化 实际 and of the that this with for from not are when".split())


# Distinguish a power screw from a clamp fastener or thread cutting.
SCREW = re.compile(r"丝[杠杆]|螺旋副|螺旋配合|螺旋传动|传动螺纹|\b(?:power|ball|lead)[ -]?screws?\b|\bscrew mates?\b",re.I)
LEAD = re.compile(r"螺纹|导程|螺杆|螺母|\b(?:screw|thread|lead)\b",re.I)
MOTION = re.compile(r"转角|旋转位移|自锁|反驱|回驱|倒驱|手轮传动|升降力矩|\b(?:self[ -]?locking|back[ -]?driv\w*|rotation|angular displacement)\b",re.I)


def screw_motion(text):
    return bool(SCREW.search(text) or (LEAD.search(text) and MOTION.search(text)))


def sha(body):
    return hashlib.sha256(body).hexdigest()


def tokens(text):
    words = set()
    for word in TOKEN.findall(text[:65536]):
        if word[0].isascii():
            words.add(word.lower())
            words.update(w.lower() for w in re.split(r"[_\s]+|(?<=[a-z])(?=[A-Z])", word) if len(w) > 2)
        else:
            words.update(word[i:i+2] for i in range(len(word)-1))
    return words - STOP


def concepts(text):
    low = text.casefold()
    words = tokens(text)
    return {name for name, terms in VOCAB.items() if any(
        term in words if term.isascii() else term in low for term in terms.split())}


def topics(request, queries):
    """Prefer the actual subject and recurring method concepts over incidental words."""
    explicit = concepts(request)
    counts=Counter(tag for _,text in queries for tag in concepts(text))
    broad={"constraint","load","inspection","geometry","pressure","heat","flow","measurement"}
    return sorted(set(counts)|explicit,
                  key=lambda k:(-(4*(k in explicit)+min(counts[k],4)+2*(k not in broad)), k))


def raw(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_BYTES, "INVALID_LIBRARY_SOURCE")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES+1)
    require(len(data) <= MAX_BYTES and b"\x00" not in data, "INVALID_LIBRARY_BYTES")
    data.decode("utf8")
    return data


def catalog(root, target, version):
    """One explicit, local registration. Do not index the working tree or blind material."""
    require(version.strip() and not re.search(r"[\t\r\n]", version), "LIBRARY_VERSION")
    require(root.is_dir() and not root.is_symlink(), "LIBRARY_DIRECTORY")
    root = root.resolve()
    rows = []
    size = 0
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() not in TEXT or any(n.startswith(".") for n in p.relative_to(root).parts):
            continue
        require(not p.is_symlink() and p.resolve().is_relative_to(root), "LIBRARY_ESCAPE")
        data = raw(p)
        size += len(data)
        require(len(rows) < MAX_DOCS and size <= MAX_TOTAL, "LIBRARY_LIMIT")
        require(not re.search(r"[\t\r\n]", str(p)), "LIBRARY_FILENAME")
        rows.append((str(p), sha(data), version))
    require(rows, "EMPTY_LIBRARY")
    with target.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows)
    return len(rows)


def documents(index):
    """Revalidate bytes before any use. Do not follow references inside the text."""
    if index is None:
        return
    require(not index.is_symlink() and index.stat().st_size<=MAX_BYTES,"INVALID_INDEX")
    originals = set()
    with index.open(encoding="utf8") as file:
        reader = csv.DictReader(file, delimiter="\t")
        require(tuple(reader.fieldnames or ()) in (HEADER, HEADER+("original","original_sha256")), "BAD_LIBRARY")
        total = 0
        for i, row in enumerate(reader):
            require(None not in row and all(row.values()), "BAD_ENTRY")
            if row.get("original","-")!="-":
                original = Path(row["original"])
                pair = (original,row["original_sha256"])
                require(original.is_absolute() and original.resolve()==original and
                        original.is_file() and original.stat().st_size<=MAX_TOTAL,"ORIGINAL_PATH")
                if pair not in originals:
                    total+=original.stat().st_size
                    require(total<=MAX_TOTAL,"ORIGINAL_LIMIT")
                    with original.open("rb") as src:
                        require(hashlib.file_digest(src,"sha256").hexdigest()==pair[1],"ORIGINAL_DRIFT")
                    originals.add(pair)
            path = Path(row["source"])
            require(path.is_absolute() and path.resolve() == path, "LIBRARY_PATH")
            data = raw(path)
            total += len(data)
            require(i < MAX_DOCS and total <= MAX_TOTAL, "LIBRARY_LIMIT")
            require(sha(data) == row["sha256"], "LIBRARY_DRIFT " + path.name)
            yield row, data.decode("utf8")


def find_passages(queries, documents, limit=4, *, topics=()):
    """Select diverse, line-addressable passages for open questions. Scores are not confidence."""
    search = [(k, tokens(text), concepts(text)) for k, text in queries]
    drive = {k for k, text in queries if screw_motion(text)} if "screw_motion" in topics else set()
    # Generic "pressure", "torque", "dimensions" or "ease of machining" in an
    # unrelated handbook do not establish relevance to a cutting operation.
    machining = "cutting" in topics and "manufacture" in topics
    tool_context = re.compile(
        r"刀具|刀杆|刀柄|刀头|刀路|装夹|工装|夹持|夹具|镗削|镗孔|车削|铰孔|进给|悬伸|切削|排屑|"
        r"\b(?:boring bars?|toolpaths?|fixtures?|chucks?|tool ?holders?|workholding|"
        r"clamping|cutting (?:forces?|edges?|tools?|data)|overhangs?|chip (?:control|evacuation)|"
        r"retract(?:ing|ion)?|tool access(?:ibility)?)\b", re.I)
    passages = []
    df = Counter()
    for row, text in documents:
        lines = text.splitlines()
        for i in range(0, len(lines), 4):
            chunk = lines[i:i+8]
            value = " ".join(chunk)
            if machining and not tool_context.search(value):
                continue
            words = tokens(value)
            if not words:
                continue
            tags = concepts(value)
            is_drive = bool(drive) and screw_motion(value)
            overlaps = [(k, wanted & words, focus & tags) for k, wanted, focus in search
                        if k not in drive or is_drive]
            overlaps = [m for m in overlaps if len(m[2])>=2 or (m[2] and m[1]) or len(m[1])>=3]
            if not overlaps:
                continue
            require(len(passages)<50000, "TOO_MANY_PASSAGES")
            df.update(words)
            df.update("@"+t for t in tags)
            passages.append((row, i+1, i+len(chunk), overlaps, len(words)))
    candidates = []
    for row, lo, hi, matches, size in passages:
        for node, same, tags in matches:
            weight = sum(math.log1p(len(passages)/df[w]) for w in sorted(same))
            specific = sum(math.log1p(len(passages)/df["@"+t]) for t in sorted(tags))
            priority = 3 * len(tags) + specific + min(weight, 20) / (1 + size / 160)
            candidates.append((priority, node, row, lo, hi, sorted(tags), sorted(same)))
    # Prefer different sources and open questions to repeating the same hit.
    selected = []
    while candidates and len(selected)<limit:
        chosen = max(candidates, key=lambda x:x[0] / (1+sum(s[1]==x[1] for s in selected)))
        selected.append(chosen)
        candidates = [x for x in candidates if x[2]["sha256"] != chosen[2]["sha256"]]
    return selected


def group_key(row):
    labels=[k for k in row if k in {"series","revision","condition"}]
    label=" | ".join(k+"="+row[k] for k in labels) or "-"
    require(len(label)<=160 and label.isprintable() and
            all("|" not in row[k] for k in labels), "OBSERVATION_LABEL")
    return label


def observations(data):
    """Check time ordering and scale sensitivity, without an acceptance threshold.

    Only profile a complete numeric observation table with an explicit ordinal.
    No interpolation, physical inference, pooling of versions or cross-unit sums.
    """
    import io
    from statistics import fmean
    raw_header = data[:4096].split(b"\n", 1)[0].strip().split(b"\t")
    axes = [a for a in raw_header if a in (b"step", b"iteration", b"sample_no")]
    if not axes:
        return []
    require(len(axes) == 1 and len(data) <= MAX_BYTES, "OBSERVATION_FORMAT")
    source = csv.DictReader(io.StringIO(data.decode("utf8")), delimiter="\t", strict=True)
    names = source.fieldnames
    axis = axes[0].decode()
    labels = {"series", "revision", "condition"}
    fields = [k for k in names if k != axis and k not in labels]
    require(len(names)==len(set(names)) and 1 <= len(fields) <= 32 and
            all(re.fullmatch(r"[\w.-]{1,64}", n) for n in names), "OBSERVATION_COLUMNS")
    groups = {}
    for i, row in enumerate(source):
        require(i < 100000 and None not in row and all(row.values()), "OBSERVATION_ROWS")
        label = group_key(row)
        seq = groups.setdefault(label, [])
        n = int(row[axis])
        values = [float(row[k]) for k in fields]
        require(len(groups) <= 16 and (not seq or n == seq[-1][0]+1), "OBSERVATION_GAP")
        require(all(map(math.isfinite, values)), "NONFINITE_OBSERVATION")
        seq.append((n, values))
    result = ["series\tmetric\tfirst\tlast\tn\tmean\tmin\tmax\trange\tlast_fifth_range\tfirst_to_last_fifth_mean_change"]
    require(groups, "NO_OBSERVATIONS")
    for group, seq in groups.items():
        w = len(seq)//5
        require(w >= 2, "SHORT_OBSERVATION")
        for j, field in enumerate(fields):
            a = [values[j] for _,values in seq]
            out = [fmean(a),min(a),max(a),max(a)-min(a),max(a[-w:])-min(a[-w:]),fmean(a[-w:])-fmean(a[:w])]
            require(all(map(math.isfinite, out)), "NONFINITE_STATISTIC")
            result.append("\t".join([group,field,str(seq[0][0]),str(seq[-1][0]),str(len(seq)),
                                     *(format(x, ".14g") for x in out)]))
    return result



def register(path, items):
    """Explicitly register selected trees. Each item is (folder, version, optional raw parent)."""
    from tempfile import TemporaryDirectory
    rows = []
    seen = set()
    with TemporaryDirectory() as name:
        for n,(root,version,parent) in enumerate(items):
            original = digest = "-"
            if parent:
                require(parent.is_file() and parent.stat().st_size <= MAX_TOTAL, "ORIGINAL_LIMIT")
                original = str(parent.resolve())
                with parent.open("rb") as f:
                    digest=hashlib.file_digest(f,"sha256").hexdigest()
            candidate=Path(name)/f"batch{n}.tsv"
            catalog(root,candidate,version)
            for row,_ in documents(candidate):
                require(row["source"] not in seen,"DUPLICATE_SOURCE")
                seen.add(row["source"])
                rows.append((*row.values(),original,digest))
        preview=Path(name)/"preview.tsv"
        with preview.open("x",encoding="utf8",newline="") as f:
            writer=csv.writer(f,delimiter="\t",lineterminator="\n")
            writer.writerow((*HEADER,"original","original_sha256"))
            writer.writerows(rows)
        require(rows and len(rows)==sum(1 for _ in documents(preview)), "EMPTY_REGISTRY")
        with path.open("xb") as f:
            f.write(preview.read_bytes())
    return len(rows)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Register trusted text sources in a new local index.")
    parser.add_argument("target",type=Path)
    parser.add_argument("--library",nargs=3,action="append",required=True,
                        metavar=("TEXT_DIRECTORY","REVISION","ORIGINAL_OR_DASH"))
    args=parser.parse_args()
    groups=[(Path(root),v,None if p=="-" else Path(p)) for root,v,p in args.library]
    print("REGISTERED",register(args.target,groups),sha(args.target.read_bytes()))


def _method_weight(tag, query):
    # Avoid "UT" in output, "RT" in support and "Ra" in bracket.
    if re.fullmatch("[a-z]{2,3}",tag):
        return len(tag)**2 if re.search(r"(?<![a-z0-9])"+tag+r"(?![a-z])",query) else 0
    if tag in query:
        return len(tag)**2
    # A whole short CJK query may be the head noun of a qualified tag.
    # Keep these weaker leads below a full tag match.
    if re.fullmatch(r"[一-鿿]{4,}",query) and tag.endswith(query):
        return len(query)
    return 0


def method_cards(directory, queries, *, limit=4):
    """Local candidate methods in the *same* bounded lookup as the original texts.

    The installer supplies only non-executable text. Exact tags are leads for
    refutation, never a license to import a handbook value or a clause.
    """
    pin = directory / "methods.sha256"
    if not pin.exists() and not pin.is_symlink():
        return None, []
    digest = raw(pin).decode().strip()
    require(re.fullmatch("[0-9a-f]{64}", digest), "METHOD_PIN")
    path = directory / ("methods-" + digest + ".tsv")
    data = raw(path)
    require(sha(data) == digest, "METHOD_DRIFT")
    fields = "id structure keywords application exclude inputs method counterexample verification source revision locator url sha256 rights status".split()
    lines = data.decode("utf-8-sig").splitlines()
    require(len(lines)>1 and lines[0].split("\t")==fields, "METHOD_COLUMNS")
    hits, seen = [], set()
    for index, line in enumerate(lines[1:], 2):
        cols = line.split("\t")
        require(len(cols)==len(fields) and all(c.strip() for c in cols), "METHOD_ROW")
        r = dict(zip(fields, cols))
        require(r["id"] not in seen and r["status"] == "CANDIDATE" and
                re.fullmatch("[0-9a-f]{64}", r["sha256"]), "METHOD_SCOPE")
        seen.add(r["id"])
        words = {t.strip().casefold() for t in r["keywords"].split("|") if len(t.strip())>=2}
        choices = [(sum(_method_weight(w,q.casefold().strip()) for w in words), key) for key,q in queries]
        score, node = max(choices, default=(0,"-"))
        if score:
            hits.append((-score, index, node, r))
    return (path,digest), sorted(hits)[:limit]

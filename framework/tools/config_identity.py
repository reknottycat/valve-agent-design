"""Read-only identity and reference checks for configuration graphs.

The register declares what belongs in a configuration. These checks establish
which files and revisions its links actually bind, without opening a CAD session.
"""
from pathlib import Path
from unicodedata import normalize

import revision_links


_ROLES = {
    "PartRevision": ("model",),
    "AssemblyOccurrence": ("assembly",),
    "DrawingLink": ("native", "pdf"),
}
_SUFFIX_ROLE = {
    ".sldprt": "model", ".ipt": "model", ".catpart": "model",
    ".sldasm": "assembly", ".iam": "assembly", ".catproduct": "assembly",
    ".slddrw": "native", ".idw": "native", ".catdrawing": "native",
    ".dwg": "native", ".dxf": "native", ".pdf": "pdf",
}
_DOCUMENTS = {".tsv", ".csv", ".json", ".xlsx", ".docx", ".md", ".txt",
              ".html", ".png", ".jpg", ".jpeg", ".zip"}
_PART_LINKS = {"AssemblyOccurrence", "DrawingLink", "BOMRow", "ProcessInspectionLink"}


def _key(name):
    # A differently cased or decomposed basename can collide on the CAD host.
    return normalize("NFC", name).casefold()


def _files(nodes, root, emit):
    """Hash every distinct file, including evidence without a current consumer."""
    root = Path(root).resolve()
    by_path = {}
    verified = {}
    for ev in nodes:
        if ev["kind"] != "Evidence":
            continue
        text = ev["path"]
        try:
            if any(ord(ch) < 32 for ch in text):
                raise ValueError("control character")
            path = revision_links.file(root, text)
            if path not in by_path:
                before = path.stat()
                digest = revision_links.sha(path)
                after = path.stat()
                if path.resolve() != path or (
                        before.st_ino, before.st_dev, before.st_size, before.st_mtime_ns
                ) != (after.st_ino, after.st_dev, after.st_size, after.st_mtime_ns):
                    raise ValueError("file changed during read")
                by_path[path] = digest
        except (OSError, ValueError, RuntimeError):
            emit("EVIDENCE_PATH", ev["id"], text)
            continue
        if by_path[path] != ev["sha256"]:
            emit("EVIDENCE_SHA256", ev["id"], text)
            continue
        verified[ev["id"]] = by_path[path]
    return verified


def check(nodes, root, emit):
    """Validate a schema-checked graph. Emit all independently observable errors."""
    index = {n["id"]: n for n in nodes}
    verified = _files(nodes, root, emit)
    products = {n["id"] for n in nodes if n["kind"] == "Product"}
    configs = {n["id"]: n for n in nodes if n["kind"] == "Configuration"}
    if nodes and not products:
        emit("MISSING_PRODUCT", nodes[0]["id"], "Product")
    owned = {c["product"] for c in configs.values()}
    for product in sorted(products - owned):
        emit("PRODUCT_WITHOUT_CONFIG", product, product)

    def ref(node, field, value, kind=None):
        other = index.get(value)
        if other is None:
            emit("MISSING_REFERENCE", node["id"], f"{field}={value}")
        elif other is node:
            emit("SELF_REFERENCE", node["id"], field)
        elif kind and other["kind"] != kind:
            emit("REFERENCE_KIND", node["id"], f"{field}={value} expected {kind}")
        elif other["config"] and other["config"] != node["config"]:
            emit("REFERENCE_CONFIG", node["id"], f"{field}={value}")
        elif (other["kind"] == "Product" and node["config"] in configs
              and configs[node["config"]]["product"] != value):
            emit("REFERENCE_PRODUCT", node["id"], f"{field}={value}")
        else:
            return other
        return None

    bindings = {}

    def bind(node, code, key, value):
        previous, origin = bindings.setdefault((code, key), (value, node["id"]))
        if previous != value:
            emit(code, origin, f"{node['id']} / {key}")
            emit(code, node["id"], f"{origin} / {key}")

    def evidence(node, field, value):
        ev = ref(node, field, value, "Evidence")
        if not ev or value not in verified:
            return
        digest = verified[value]
        path = Path(ev["path"])
        if node["config"]:
            bind(node, "FILE_NAME_CONFLICT", (node["config"], _key(path.name)), digest)
        if field in _ROLES.get(node["kind"], ()):
            # Distinct evidence IDs, locators or copies do not confer new roles.
            role = field
            if field == "model" and node.get("role") == "assembly_root":
                role = "assembly"
            bind(node, "FILE_ROLE_CONFLICT", digest, role)
            suffix = path.suffix.casefold()
            if (suffix in _DOCUMENTS or _SUFFIX_ROLE.get(suffix, role) != role
                    or (role == "native" and suffix in {".stp", ".step", ".iges", ".igs", ".stl"})
                    or (role == "pdf" and suffix != ".pdf")):
                emit("FILE_ROLE", node["id"], f"{field}={value} {path.name}")

    drawings = {}
    for node in nodes:
        kind, nid, cfg = node["kind"], node["id"], node["config"]
        if kind in {"Product", "Evidence"}:
            if cfg:
                emit("GLOBAL_SCOPE", nid, cfg)
        elif kind == "Configuration":
            if cfg != nid:
                emit("CONFIG_IDENTITY", nid, cfg)
            ref(node, "product", node["product"], "Product")
        elif cfg not in configs:
            emit("INVALID_CONFIG", nid, cfg)
        elif configs[cfg]["scope"] == "standalone" and kind in {"AssemblyOccurrence", "BOMRow"}:
            emit("STANDALONE_SCOPE", nid, kind)

        for eid in node["evidence"]:
            evidence(node, "evidence", eid)
        for role in _ROLES.get(kind, ()):
            evidence(node, role, node[role])
        for dep in node["depends"]:
            if dep in verified:
                evidence(node, "depends", dep)
            else:
                ref(node, "depends", dep)
        if kind == "Issue":
            for affected in node["affected"]:
                ref(node, "affected", affected)
        if kind == "PartRevision":
            bind(node, "PART_REVISION_CONFLICT", (cfg, _key(node["part"])), nid)
        if kind in _PART_LINKS or kind == "Parameter":
            target = ref(node, "target", node["target"], "PartRevision")
            if target:
                if target["state"] != node["state"]:
                    emit("TARGET_STATE", nid, target["id"])
                if kind in _PART_LINKS and verified.get(target["model"]) != node["model_sha256"]:
                    emit("TARGET_MODEL_SHA256", nid, target["id"])
        if kind == "DrawingLink":
            number, rev = node["drawing"], node["revision"]
            key = cfg, _key(number)
            drawings.setdefault((cfg, number), rev)
            bind(node, "DRAWING_REVISION_CONFLICT", key, (number, rev))
            bind(node, "DUPLICATE_VIEW", (key, _key(node["view"])), nid)
            pair = tuple(verified.get(node[role]) for role in ("native", "pdf"))
            bind(node, "DRAWING_FILE_CONFLICT", key, pair)
        if kind == "ProcessInspectionLink":
            drawing = ref(node, "drawing_link", node["drawing_link"], "DrawingLink")
            if drawing and any(node[k] != drawing[k] for k in ("target", "state", "model_sha256")):
                emit("PROCESS_DRAWING_MISMATCH", nid, drawing["id"])
        for use in node.get("uses", ()):
            param = ref(node, "uses.parameter", use["parameter"], "Parameter")
            if param and not node["state"] == use["state"] == param["state"]:
                emit("PARAMETER_STATE", nid, param["id"])

    # A note may name a drawing whose views occur later in the file.
    for node in nodes:
        for note in node.get("references", ()):
            current = drawings.get((node["config"], note["drawing"]))
            if current != note["revision"]:
                emit("DRAWING_REFERENCE_REVISION", node["id"],
                     f"{note['drawing']} {note['revision']} expected {current}")

"""Configuration graph dependency and change tracing. No files are opened or modified.

dependencies()[consumer] contains upstream ids. Paths returned by impact() run
in the opposite direction, from a changed source to a consumer needing review.
Review links can form cycles. They never imply permission to transfer a value.
"""

from collections import defaultdict, deque


def dependencies(nodes) -> dict[str, set[str]]:
    """Index one snapshot. Keep dangling upstream ids for diagnostics and replay."""
    by_id = {n["id"]: n for n in nodes}
    upstream = {key: set() for key in by_id}
    views = defaultdict(set)
    shared_views = defaultdict(set)
    occurrences = defaultdict(set)
    assembly_members = defaultdict(set)

    def drawing_key(n):
        # Different evidence locators can name the same physical files.
        # Unresolved evidence ids must not all collapse into a null pair.
        files = tuple(by_id.get(n[field], {}).get("sha256") or ("missing", n[field])
                      for field in ("native", "pdf"))
        return n["drawing"], n["revision"], files

    for key, n in by_id.items():
        if n["kind"] == "DrawingLink":
            views[n["config"], n["drawing"]].add(key)
            shared_views[drawing_key(n)].add(key)
        elif n["kind"] == "AssemblyOccurrence":
            occurrences[n["config"], n["target"]].add(key)
            assembly_members[n["config"]].add(key)

    for key, n in by_id.items():
        kind = n["kind"]
        config = n["config"]
        sources = upstream[key]
        sources.update(n["depends"])
        sources.update(n["evidence"])
        for field in ("product", "model", "target", "assembly", "native", "pdf", "drawing_link"):
            if field in n:
                sources.add(n[field])
        sources.update(use["parameter"] for use in n.get("uses", ()))

        if kind == "Issue":
            # Cross-state questions can trigger review, never a value substitution.
            sources.update(n.get("review_sources", ()))
            for target in n["affected"]:
                if target in upstream:
                    upstream[target].add(key)
        elif kind == "Parameter":
            # A model defines the parameter's context. A changed design
            # parameter also invalidates that model, even without a listed use.
            target = n["target"]
            if by_id.get(target, {}).get("kind") == "PartRevision":
                upstream[target].add(key)
        elif kind == "DrawingLink":
            # All views contribute to one version of a drawing. Match references
            # by logical number even when the requested revision is already stale.
            sources.update(views[config, n["drawing"]])
            # Reopen co-published views across configurations, never their
            # target parts. The drawing is downstream of each target.
            sources.update(shared_views[drawing_key(n)])
            for ref in n["references"]:
                sources.update(views.get((config, ref["drawing"]), ()))
        elif kind in ("PartRevision", "AssemblyOccurrence", "BOMRow"):
            if kind == "BOMRow":
                sources.update(occurrences.get((config, n["target"]), ()))
            elif kind == "PartRevision" and n.get("role") == "assembly_root":
                sources.update(assembly_members.get(config, ()))
            # A standalone configuration sums parts directly, without a BOM.
            # Configuration is a roll-up. Membership is not a blanket
            # dependency on the status or total mass of every other part.
            if by_id.get(config, {}).get("kind") == "Configuration":
                upstream[config].add(key)

    for key, sources in upstream.items():
        sources.discard(key)
    return upstream


def impact(old_nodes, new_nodes, changed=()) -> dict[str, list[str]]:
    """Return one deterministic shortest path per affected id, including removals.

    The union preserves consumers of severed edges. A change to a product or
    to the defining scope of a configuration also reopens its members. A
    summary issue or an ordinary change to the roll-up does not.
    """
    old = {n["id"]: n for n in old_nodes}
    new = {n["id"]: n for n in new_nodes}
    seeds = {changed} if isinstance(changed, str) else set(changed)
    seeds.update(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))
    consumers = defaultdict(set)
    for snapshot in (old, new):
        for key, upstream in dependencies(snapshot.values()).items():
            for source in upstream:
                consumers[source].add(key)
        for key, n in snapshot.items():
            config = n["config"]
            parent = snapshot.get(config)
            if not parent or parent["kind"] != "Configuration" or key == config:
                continue
            if parent["product"] in seeds or any(
                old.get(config, {}).get(field) != new.get(config, {}).get(field)
                for field in ("product", "scope", "state")
            ):
                consumers[config].add(key)

    # Sorted multi-source BFS makes ties stable under node, edge and seed order.
    paths = {key: [key] for key in sorted(seeds)}
    queue = deque(paths)
    while queue:
        source = queue.popleft()
        for key in sorted(consumers.get(source, ())):
            if key not in paths:
                paths[key] = paths[source] + [key]
                queue.append(key)
    return paths

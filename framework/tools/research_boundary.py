"""Read an existing WF-001 intake; advise on one follow-up, never authorize it."""
import argparse
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consult_budget
import engineering_workflow as wf

DEPTH = {"L1": "成熟复用", "L2": "适应性设计", "L3": "创新设计", "L4": "专项可靠性验证"}
BASIS = {"A": "已核适用的要求", "B": "同版物理约束或真实工况", "C": "类比或方法", "D": "探索假设"}
OBS = ("failure", "overlap", "met", "unknown")


def action(basis, observation, *, applicable=False, critical=False, gain=False):
    """Advice only. Applicability is not implied by a standard number or a depth."""
    if basis not in BASIS or observation not in OBS:
        raise ValueError("UNKNOWN_BASIS_OR_OBSERVATION")
    confirmed = applicable and basis in ("A", "B")
    if confirmed and observation == "failure":
        return "CORRECT", "退回相关设计，复核改动及连带影响"
    if critical:
        return "HOLD_AFFECTED", "必要或安全证据不足，仅暂停受影响结论，优先补证"
    if observation in ("failure", "overlap"):
        return "CHECK_REACHABILITY", "核工况与约束能否同时出现，保留反例，未据此判废"
    if not confirmed or observation == "unknown":
        return "VERIFY_BASIS", "核原件、同版适用性及最低缺证，不升级为强制要求"
    if gain:
        return "COMPARE", "列判别试验、相反预期、成本和停止条件，按原权限比较"
    return "STOP_OPTIMIZATION", "只停该项追加优化，保留原验收、风险与未决事项"


def render(a):
    cfg = wf._recorded_inputs(a.run, False)
    quota = consult_budget.limits(wf.ROOT, cfg["key"])
    lines = [
        "# 研发边界确认书 · 供审核",
        f"决策 {cfg['key'][:16]}　输入 {cfg['version'][:16]}　建议 {a.depth} {DEPTH[a.depth]}",
        f"咨询 {cfg['mode']}　共用台账 {quota['state']}　已用 {quota['rounds_used']} 轮，余 {quota['rounds_left']} 轮",
        "沿用已授权范围。深度只表示研究投入。确认新增成本、目标或风险接受前不得扩项。",
    ]
    for key, label in (("purpose","交付阶段、用途与收件人"),("fixed","固定条件"),("change","可变范围"),
                       ("required","必做"),("conditional","按需"),("exclude","本轮不做"),
                       ("resources","资源上限"),("stop","停止条件"),("escalate","升级条件")):
        text = getattr(a, key)
        if text and ('\n' in text or len(text)>180):
            raise ValueError("USE_ONE_SHORT_LINE_PER_ITEM")
        lines.append(f"- **{label}**　{(text or '').strip() or '待从原委托核实'}")
    if a.observation:
        if not (a.basis and a.evidence and a.anchor and len(a.anchor.strip()) >= 4):
            raise ValueError("MISSING_LOCAL_BASIS")
        if not a.evidence.is_file() or a.evidence.is_symlink() or a.evidence.stat().st_size>16*1024*1024:
            raise ValueError("INVALID_EVIDENCE")
        raw = a.evidence.read_bytes()
        if a.anchor not in raw.decode("utf-8-sig"):
            raise ValueError("MISSING_ANCHOR")
        code, detail = action(a.basis, a.observation, applicable=a.applicable, critical=a.critical, gain=a.gain)
        lines.extend([f"## {code}　{detail}",
                      f"{a.basis} {BASIS[a.basis]}　{a.evidence.name}　SHA256 {hashlib.sha256(raw).hexdigest()}",
                      "仅核文件与原文定位。事实分类、适用性和增益须另审。"])
    elif any((a.basis, a.applicable, a.critical, a.gain, a.evidence, a.anchor)):
        raise ValueError("MISSING_OBSERVATION")
    lines.append("只读建议 · 不确认授权、不核销任务、不改变签审与放行 · NO_TRANSFER")
    return "\n\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--depth", choices=DEPTH, required=True)
    for key in ("purpose","fixed","change","required","conditional","exclude","resources","stop","escalate","anchor"):
        p.add_argument("--"+key)
    p.add_argument("--observation", choices=OBS)
    p.add_argument("--basis", choices=BASIS)
    p.add_argument("--evidence", type=Path)
    for key in ("applicable","critical","gain"):
        p.add_argument("--"+key,action="store_true")
    try:
        print(render(p.parse_args()))
    except (ValueError, OSError, KeyError, StopIteration) as e:
        p.error(str(e) or "MISSING_INPUT")


if __name__=="__main__":
    main()

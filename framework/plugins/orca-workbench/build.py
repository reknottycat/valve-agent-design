#!/usr/bin/env python3
"""Build a disposable Orca panel from the one shared HTML source."""
import argparse
from pathlib import Path
import shutil
import re

def build(source_root, output):
    if output.exists():
        raise ValueError("Choose a new output directory")
    common = source_root.parent / "industrial-workbench/assets/workbench.html"
    html = common.read_text(encoding="utf-8")
    notices = re.findall(r'<div[^>]*\bid="notice"[^>]*></div>', html)
    if len(notices) != 1:
        raise ValueError("Shared workbench notice anchor changed")
    start = notices[0]
    mode = "const httpMode=['http:','https:'].includes(location.protocol)"
    if html.count(start) != 1 or html.count(mode) != 1 or html.count('</body>') != 1:
        raise ValueError("Shared workbench entry contract changed")
    html = html.replace(mode, "const httpMode=false")
    html = html.replace(start, start + '<section class="notice" aria-label="Orca 原生状态" id="orca-native"></section>')
    native = (source_root / "native-events.js").read_text(encoding="utf-8")
    html = html.replace('</body>', '<script>\n' + native + '\n</script></body>')
    (output / "panel").mkdir(parents=True)
    (output / "panel/index.html").write_text(html, encoding="utf-8")
    shutil.copyfile(source_root / "orca-plugin.json", output / "orca-plugin.json")
    return output

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    args = p.parse_args()
    print(build(Path(__file__).resolve().parent,args.out))

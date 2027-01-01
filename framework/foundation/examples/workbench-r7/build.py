"""Rebuild the frozen offline page, or check it without modifying the checkout."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / "deliverables" / "R7-研发工作台-离线版.html"
DIGEST = "b750a990e6d11a8f8248739fdbf8b9e2c4137665361f48abd7605bb3415b5a4a"
SCRIPTS = ("engine", "data", "ui", "pages", "lab", "app")


def source(name):
    return (ROOT / "src" / name).read_text(encoding="utf-8")


def render():
    # The accepted single file has one blank line after each CSS/JS module.
    js = "\n;\n".join(source(name + ".js") + "\n" for name in SCRIPTS)
    if "</script" in js.lower():
        raise ValueError("模块中出现未转义的脚本结束标签")
    html = source("shell.html").replace("/*STYLE*/", source("style.css") + "\n")
    return html.replace("/*CODE*/", js).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只核对源码、入口和契约")
    args = parser.parse_args()
    data = render()
    actual = hashlib.sha256(data).hexdigest()
    if actual != DIGEST or len(data) >= 5_000_000:
        raise SystemExit(f"重建结果偏离验收版，未写入。SHA-256 {actual}")
    if args.check:
        if ENTRY.read_bytes() != data:
            raise SystemExit("交付入口与重建结果不一致")
        for line in (ROOT / "contract/SHA256SUMS").read_text(encoding="utf-8").splitlines():
            expected, name = line.split("  ", 1)
            if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
                raise SystemExit("测试契约已变化 " + name)
    else:
        ENTRY.parent.mkdir(exist_ok=True)
        ENTRY.write_bytes(data)
    print(len(data), actual)


if __name__ == "__main__":
    main()

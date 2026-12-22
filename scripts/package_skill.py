#!/usr/bin/env python3
"""
打包符合 WorkBuddy / 豆包 / Coze / agentskills.io 开放标准的纯净 Skill ZIP 包：
- 解压根目录直接为 SKILL.md（无多余外层目录，适配 WorkBuddy 与豆包客户端本地上传）
- 仅包含运行时必需文件（SKILL.md、LICENSE、requirements.txt、assets/、scripts/），排除测试与缓存文件
- 自动校验 SKILL.md 的 YAML Frontmatter 符合开放标准（name 格式、description <= 1024 字符）
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

INCLUDE_FILES = [
    "SKILL.md",
    "LICENSE",
    "requirements.txt",
    "assets/reader.html",
    "scripts/build_click_read.py",
    "scripts/validate_reader.py",
]


def validate_skill_md(skill_md: Path) -> None:
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise ValueError("SKILL.md 缺少标准 YAML Frontmatter (--- ... ---)")
    fm = m.group(1)

    name_m = re.search(r"^name:\s*(.+)$", fm, re.M)
    if not name_m:
        raise ValueError("SKILL.md 缺少必填字段 name")
    name = name_m.group(1).strip().strip("\"'")
    if not re.match(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$", name):
        raise ValueError(f"name 不符合 agentskills.io 规范（仅限小写字母/数字/连字符，<=64字符）: {name}")

    desc_m = re.search(r"^description:\s*(.+)$", fm, re.M)
    if not desc_m:
        raise ValueError("SKILL.md 缺少必填字段 description")
    desc = desc_m.group(1).strip().strip("\"'")
    if len(desc) > 1024:
        raise ValueError(f"description 超过 1024 字符上限（当前 {len(desc)} 字符）")

    print(f"[OK] Frontmatter 校验通过: name={name} | description={len(desc)}/1024 字符")


def build_zip(repo_root: Path, out_zip: Path) -> None:
    validate_skill_md(repo_root / "SKILL.md")
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in INCLUDE_FILES:
            src = repo_root / rel
            if not src.exists():
                raise FileNotFoundError(f"缺少打包必需文件: {src}")
            zf.write(src, arcname=rel)
    print(f"[OK] 已生成标准 Skill 安装包: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    out_zip = Path(sys.argv[1]) if len(sys.argv) > 1 else repo_root / "pdf-to-click-read-skill.zip"
    build_zip(repo_root, out_zip)


if __name__ == "__main__":
    main()

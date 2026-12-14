"""Build the compact Claude marketplace plugin from the canonical package."""
from pathlib import Path
import json
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "plugins" / "academic-research-assistant-full"
MAX_FILES = 512
MAX_NON_MEDIA_BYTES = 256 * 1024
MEDIA_SUFFIXES = {
    ".gif", ".jpeg", ".jpg", ".otf", ".png", ".svg", ".ttf", ".webp",
    ".woff", ".woff2",
}


def ignore_binary_documents(directory, names):
    return {
        name for name in names
        if Path(name).suffix.lower() in {".pdf", ".zip"}
    }


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    for source in ("skills", "resources", "docs"):
        shutil.copytree(ROOT / source, OUT / source, ignore=ignore_binary_documents)
    for source in ("agents", "workflows"):
        shutil.copytree(ROOT / source, OUT / source)
    for source in (
        "catalog/routes.json",
        "examples/rubric-review.json",
        "audit/baseline/skills/evidence-research-gaps/SKILL.md",
        "audit/baseline/skills/evidence-systematic-review/SKILL.md",
        "audit/baseline/skills/scholar-research-gaps/SKILL.md",
        "audit/baseline/skills/scholar-systematic-review/SKILL.md",
    ):
        target = OUT / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, target)
    for filename in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / filename, OUT / filename)

    rewrites = {
        "docs/INVENTORY.md": {
            "All original files and archive members are mapped in "
            "[source-map.csv](../audit/source-map.csv) and "
            "[source-map.json](../audit/source-map.json). Full text/metadata "
            "inspection: [source-inspection.json](../audit/source-inspection.json). "
            "Every file has SHA-256; every original directory and explicit archive "
            "directory has a preserved destination.":
            "The complete repository retains the original-file maps and source "
            "inspection reports in its audit directory; those reports are not "
            "included in this compact Claude package.",
        },
        "docs/RELEASE-LICENSES.md": {
            "the [source-to-destination mapping](../audit/review-118/file-mapping.json)":
            "the source-to-destination mapping retained in the repository's audit directory",
        },
        "docs/WORKFLOW-RUNNER.md": {
            "[checkpoint checker](../skills/research-workflow-coordination/references/checkpoint-checker.md)":
            "checkpoint checker",
        },
        "skills/research-assistant/SKILL.md": {
            "[source mapping](../../audit/source-map.json)":
            "source mapping retained in the repository's audit directory",
        },
        "audit/baseline/skills/evidence-research-gaps/SKILL.md": {
            "../../docs/": "../../../../docs/",
        },
        "audit/baseline/skills/evidence-systematic-review/SKILL.md": {
            "../../docs/": "../../../../docs/",
        },
        "audit/baseline/skills/scholar-research-gaps/SKILL.md": {
            "../../docs/": "../../../../docs/",
        },
        "audit/baseline/skills/scholar-systematic-review/SKILL.md": {
            "../../docs/": "../../../../docs/",
        },
    }
    for relative, replacements in rewrites.items():
        path = OUT / relative
        value = path.read_text(encoding="utf-8")
        for before, after in replacements.items():
            if before not in value:
                raise ValueError(f"Expected package text not found in {relative}")
            value = value.replace(before, after)
        path.write_text(value, encoding="utf-8", newline="")

    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    description = (
        "Evidence-grounded academic research, scientific writing and "
        "reproducible artifact workflows."
    )
    manifest = {
        "name": package["name"],
        "version": package["version"],
        "description": description,
        "author": {"name": "Academic Research Assistant contributors"},
        "homepage": "https://github.com/santanu-p/academic-research-assistant",
        "repository": "https://github.com/santanu-p/academic-research-assistant",
        "license": "SEE LICENSE IN LICENSE",
        "keywords": ["academic", "research", "writing", "science"],
    }
    write_json(OUT / ".claude-plugin" / "plugin.json", manifest)
    (OUT / "README.md").write_text(
        "# Academic Research Assistant\n\n"
        "A collection of 118 research skills for evidence review, research "
        "planning, academic writing, scientific communication, and document "
        "preparation. Skills provide instructions; external sources, tools, "
        "credentials, and verification depend on the host and the user's setup.\n\n"
        "This Claude marketplace package contains the skills and their "
        "supporting documentation and resources. It does not include the local "
        "MCP server, original ZIP archives, or binary PDF files. For the complete local Claude "
        "Code bundle with MCP support, export with "
        "`node cli/ara.mjs export --host claude --target NEW_DIRECTORY` from "
        "the repository root.\n\n"
        "Read [LICENSE](LICENSE) and "
        "[third-party notices](THIRD_PARTY_NOTICES.md) before redistribution. "
        "Bundled source components retain their own terms.\n",
        encoding="utf-8",
    )

    files = [path for path in OUT.rglob("*") if path.is_file()]
    if any(path.is_symlink() for path in files):
        raise ValueError("The Claude plugin must not contain symlinks")
    if len(files) > MAX_FILES:
        raise ValueError(
            f"Claude plugin has {len(files)} files; the limit is {MAX_FILES}"
        )
    oversized = [
        path.relative_to(OUT).as_posix()
        for path in files
        if path.suffix.lower() not in MEDIA_SUFFIXES
        and path.stat().st_size >= MAX_NON_MEDIA_BYTES
    ]
    if oversized:
        raise ValueError(
            "Claude plugin has non-media files at or above 256 KiB: "
            + ", ".join(oversized)
        )
    skill_files = list((OUT / "skills").glob("*/SKILL.md"))
    expected_skills = sum(1 for _ in (ROOT / "skills").glob("*/SKILL.md"))
    if len(skill_files) != expected_skills:
        raise ValueError(
            f"Claude plugin has {len(skill_files)} skills; expected {expected_skills}"
        )
    missing_links = []
    for markdown in OUT.rglob("*.md"):
        value = markdown.read_text(encoding="utf-8", errors="replace")
        for target in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", value):
            target = target.split(' "', 1)[0].strip("<>")
            if not target or target.startswith("#") or re.match(
                r"^[A-Za-z][A-Za-z0-9+.-]*:", target
            ):
                continue
            target = target.split("#", 1)[0]
            if not target:
                continue
            destination = (markdown.parent / target).resolve()
            if not destination.is_relative_to(OUT.resolve()) or not destination.exists():
                missing_links.append(
                    f"{markdown.relative_to(OUT).as_posix()}: {target}"
                )
    if missing_links:
        raise ValueError("Broken Claude package links: " + "; ".join(missing_links))
    print(f"Built Claude plugin: {len(skill_files)} skills, {len(files)} files")


if __name__ == "__main__":
    main()

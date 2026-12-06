"""Build the release ZIP on its own runner, preserving PyInstaller's Linux symlinks."""
import argparse
import filecmp
import os
from pathlib import Path
import stat
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def deduplicate_linux_runtime(root):
    desktop = root / "_internal"
    mcp = root / "MCP" / "_internal"
    count = 0
    for child in mcp.rglob("*"):
        if child.is_symlink() or not child.is_file():
            continue
        peer = desktop / child.relative_to(mcp)
        if peer.is_file() and filecmp.cmp(child, peer, shallow=False):
            link = child.with_name("." + child.name + ".shared")
            link.symlink_to(os.path.relpath(peer, child.parent))
            link.replace(child)
            count += 1
    return count


def strip_linux_debug_symbols(root):
    runtimes = (root / "_internal", root / "MCP" / "_internal")
    candidates = {path.resolve(strict=True) for runtime in runtimes
                  for path in runtime.glob("libpython*.so*") if path.is_file()}
    for path in sorted(candidates):
        if not path.is_relative_to(root):
            raise ValueError(f"Python runtime points outside the bundle: {path}")
        subprocess.run(["strip", "--strip-debug", str(path)], check=True)


def create_zip(root, destination):
    with ZipFile(destination, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(root.rglob("*")):
            name = path.relative_to(root).as_posix()
            if path.is_symlink():
                target = path.readlink()
                if target.is_absolute() or not path.resolve(strict=True).is_relative_to(root):
                    raise ValueError(f"Bundle symlink points outside the archive: {name}")
                entry = ZipInfo(name)
                entry.create_system = 3  # Unix file mode, even in a cross-platform ZIP.
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(entry, os.fsencode(target))
            elif path.is_file():
                archive.write(path, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--slim-linux", action="store_true")
    parser.add_argument("--max-bytes", type=int)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    destination = args.zip.resolve()
    if destination.is_relative_to(root):
        parser.error("The output ZIP must be outside the bundle directory.")
    if args.slim_linux:
        count = deduplicate_linux_runtime(root)
        strip_linux_debug_symbols(root)
        print(f"Shared {count} identical runtime files between GUI and MCP.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    create_zip(root, destination)
    size = destination.stat().st_size
    print(f"{destination.name}: {size:,} bytes ({size / 1024**2:.1f} MiB)")
    if args.max_bytes is not None and size > args.max_bytes:
        parser.exit(1, f"ZIP exceeds the package size budget of {args.max_bytes:,} bytes.\n")


if __name__ == "__main__":
    main()

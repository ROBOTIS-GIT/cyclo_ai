"""Verify indexed manuals and components using only a pinned local checkout."""

import argparse
import json
from pathlib import Path
from cyclo_ai.knowledge import index, dynamixel_manual


def probe(checkout):
    docs = index("dynamixel-docs")
    prefix = f"https://raw.githubusercontent.com/ROBOTIS-GIT/docs/{docs['revision']}/"
    verified = set()
    errors = []

    def read(url):
        path = (checkout / url.removeprefix(prefix)).resolve()
        if not url.startswith(prefix) or not path.is_relative_to(checkout):
            raise ValueError("Source path escapes checkout")
        return path.read_bytes()

    count = 0
    for m in docs["models"]:
        try:
            for path in [m["sourcePath"], *m["componentPaths"]]:
                if path not in verified:
                    dynamixel_manual(dict(model=m["id"], sourcePath=path, lineCount=1), read)
                    verified.add(path)
            count += 1
        except Exception as exc:
            errors.append(dict(model=m["id"], error=str(exc)))
    return dict(
        revision=docs["revision"],
        productDocumentsRead=count,
        uniqueSourcesBlobVerified=len(verified),
        errors=errors,
        conditionRendering=False,
        allFeatureClaimsSemanticallyVerified=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    result = probe(parser.parse_args().checkout.resolve())
    output = Path(__file__).parent / "current/model-source-probe.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(output)
    raise SystemExit(bool(result["errors"]))

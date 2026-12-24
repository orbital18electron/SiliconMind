"""Export only trained float32 tensors, in the order used by platform/sage.mjs."""

import hashlib
import json
import struct
from pathlib import Path

SOURCE = "0c5bce6b61d7ac6d10b78cd00279cd8b575b3506abb876d9c6816f03c5b139fc"


def export():
    source = Path("runs/v063-graph/quality.json").read_bytes()
    if hashlib.sha256(source).hexdigest() != SOURCE:
        raise ValueError("Expected the original GraphSAGE move-quality checkpoint")
    weights = json.loads(source)["weights"]
    values = []
    for name in ("first.linear", "second.linear", "head.0", "head.2", "head.4"):
        for row in weights[name + ".weight"]:
            values.extend(row)
        values.extend(weights[name + ".bias"])
    Path("platform/quality.bin").write_bytes(struct.pack(f"<{len(values)}f", *values))


if __name__ == "__main__":
    export()

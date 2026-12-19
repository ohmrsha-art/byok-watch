"""Isolated original Python methods. Verify full source pins before selecting reviewed AST nodes.
The source cache is local and excluded from the SDK and distribution.
"""

import ast
import dataclasses
import hashlib
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.request import urlopen

CACHE = Path(__file__).resolve().parents[1] / ".sources"
SOURCES = {
    "video": (
        "meisijiya/VidDigest-v1",
        "4406d317de99d08245ca19af5dc3710f23860f7d",
        "backend/summarizer.py",
        "e62869eeeda27934b7bced7f020ff5a720180999dd8435c0212fc0f0531d7348",
        "20ca34e565634c1097cf39cdcb707f55d1d30a7ba59dcc47194a8a43dba4e0a7",
    ),
    "graph": (
        "hydra-db/selfgraph",
        "882fed5a17d7e26fd72f60ae3388d900cca1bcda",
        "src/selfgraph/runtime.py",
        "c1b04200ed5c4c39078312d01f06afb5fb035697b32b45ecd4496d996d2a0943",
        "8de531008783beabd432dba7e2ddbdfce931e67fdeee65e9ec2ab2a6147c2035",
    ),
}


def source(name, repaired, download=False):
    repo, revision, path, before, after = SOURCES[name]
    ref = revision if repaired else revision + "~1"
    dest = CACHE / (name + ("-after.py" if repaired else "-before.py"))
    if download and not dest.exists():
        CACHE.mkdir(exist_ok=True)
        with urlopen(f"https://raw.githubusercontent.com/{repo}/{ref}/{path}", timeout=25) as r:
            data = r.read(500_000)
    else:
        if not dest.exists():
            raise FileNotFoundError(
                "Run python -m lab.upstream to fetch the four pinned source files"
            )
        data = dest.read_bytes()
    if hashlib.sha256(data).hexdigest() != (after if repaired else before):
        raise ValueError("Unexpected upstream source digest")
    if download:
        dest.write_bytes(data)
    return ast.parse(data)


def load_functions(nodes, env):
    code = compile(
        ast.Module(body=nodes, type_ignores=[]),
        "<pinned-methods>",
        "exec",
        flags=__import__("__future__").annotations.compiler_flag,
        dont_inherit=True,
    )
    exec(code, env)
    return env


def video(repaired):
    tree = source("video", repaired)
    cls = next(n for n in tree.body if getattr(n, "name", None) == "VideoSummarizer")
    methods = [
        n for n in cls.body if getattr(n, "name", None) in ("_build_chat_prompt", "chat_stream")
    ]
    helper = [n for n in tree.body if getattr(n, "name", None) == "_iter_delta_text"]
    env = load_functions(helper + methods, {})
    return type("VideoMethods", (), {n.name: env[n.name] for n in methods})


class ConfigError(Exception):
    def __init__(self, message, **metadata):
        super().__init__(message)
        self.code = metadata.get("code")


def graph(repaired, environ):
    # Use a private mapping in place of process-wide os.environ. No real keys can enter this run.
    tree = source("graph", repaired)
    names = {"GraphSettings", "settings_from_env", "_build_llm", "_keyed_llm"}
    nodes = [
        n
        for n in tree.body
        if getattr(n, "name", None) in names
        or (
            isinstance(n, ast.Assign)
            and getattr(n.targets[0], "id", None) in ("SETTING_KEYS", "_KEY_SETTINGS")
        )
    ]
    return load_functions(
        nodes,
        {
            "__name__": __name__,
            "dataclass": dataclasses.dataclass,
            "fields": dataclasses.fields,
            "os": SimpleNamespace(environ=environ),
            "re": re,
            "LLMConfig": SimpleNamespace,
            "check_options": lambda *a: None,
            "conflicting_prefix": lambda *a: None,
            "_llm_timeout": lambda x: 120,
            "_llm_concurrency": lambda x: 4,
            "ExtractionError": ConfigError,
            "ValidationError": ConfigError,
            "setting_hint": lambda x: x,
        },
    )


if __name__ == "__main__":
    for app in SOURCES:
        for fixed in (False, True):
            source(app, fixed, download=True)
    print("Four source files verified. The benchmark can now run offline.")

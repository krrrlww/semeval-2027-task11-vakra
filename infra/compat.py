"""Image-only adaptations to avoid unused ST1 and embedding dependencies."""
from pathlib import Path


def replace_once(path, old, new):
    source = path.read_text()
    if source.count(old) != 1:
        raise RuntimeError(f"Review compatibility with the pinned upstream: {path}")
    path.write_text(source.replace(old, new))


def adapt(root):
    replace_once(root / "benchmark_runner.py",
                 "from environment.m3.python_tools.mcp.mcp_server import DataPeek",
                 "DataPeek = dict  # ST1 annotation only")
    module = root / "agents/components/tool_shortlister.py"
    dep = "from sentence_transformers import SentenceTransformer"
    replace_once(module, dep + "\n", "")
    marker = "        self.model = SentenceTransformer(model_name)"
    replace_once(module, marker, f"        {dep}\n{marker}")


if __name__ == "__main__":
    adapt(Path.cwd())

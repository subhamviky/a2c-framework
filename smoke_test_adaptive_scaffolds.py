"""Default, deprecated alias and opted-in scaffold contracts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib

from base_project_bootstrapper import PythonPoetryBootstrapper


def test_adaptive_scaffolds():
    with TemporaryDirectory() as directory:
        for kind, project_type, adaptive in [
            ("fixed", "fastapi_microservice", False),
            ("legacy", "langgraph_agent", False),
            ("adaptive", "fastapi_microservice", True),
        ]:
            request = dict(runtime="python", platform="standalone", build_tool="poetry",
                           project_name=kind, package_name="sample", output_path=directory,
                           project_type=project_type, adaptive=adaptive)
            result = PythonPoetryBootstrapper().bootstrap(request)
            assert result["success"], result
            root = Path(result["project_root"])
            module = root / "src/sample/adaptive_runtime.py"
            assert module.exists() == adaptive
            assert (root / "src/sample/main.py").exists()
            manifest = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["poetry"]
            if adaptive:
                assert manifest["dependencies"]["e2a-framework"]["tag"] == "v1.25.0"
                assert manifest["dependencies"]["e2a-orchestration"]["tag"] == "v0.5.4"
                assert manifest["extras"]["adaptive"] == ["e2a-orchestration"]
                # A2C's own extra installs what a scaffold gets, and CI installs the matching providers
                own = tomllib.loads((Path(__file__).parent / "pyproject.toml").read_text())["project"]
                assert ".git@v0.5.4 " in own["optional-dependencies"]["interactive"][0]
                assert own["dependencies"][0].endswith(".git@v1.25.0")
            else:
                assert "e2a-orchestration" not in manifest["dependencies"]
            (root / "src/sample/main.py").write_text("# consumer-owned\n", encoding="utf-8")
            if adaptive:
                assert "LogicalRead" in module.read_text()
                # A2C-097: ruff wants two blank lines between the imports and a function
                assert "import conversations, route\n\n\ndef " in (root / "tests/test_adaptive_scaffold.py").read_text()
                module.write_text("# application logical bindings\n", encoding="utf-8")
            replay = PythonPoetryBootstrapper().bootstrap(request)
            assert replay["success"] and replay["replayed"]
            assert (root / "src/sample/main.py").read_text() == "# consumer-owned\n"
            if adaptive:
                assert module.read_text() == "# application logical bindings\n"


if __name__ == "__main__":
    test_adaptive_scaffolds()

import json
import sys
import types
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
fastmcp_stub = types.ModuleType("fastmcp")
fastmcp_stub.FastMCP = object
sys.modules.setdefault("fastmcp", fastmcp_stub)

from mcp_fairygui.tools import component_tools


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self):
        def decorator(func):
            self.tools[func.__name__] = func
            return func

        return decorator


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def make_project(tmp_path: Path):
    ui_project = tmp_path / "FGUIProject"
    package = ui_project / "assets" / "PackageA"
    package.mkdir(parents=True)
    write_text(
        package / "package.xml",
        """
        <?xml version="1.0" encoding="utf-8"?>
        <packageDescription id="pkgA">
          <resources>
            <component id="main01" name="MainPage.xml" path="/" exported="true"/>
            <image id="old_img" name="old.png" path="/res/" width="20" height="20"/>
            <image id="new_img" name="new.png" path="/res/" width="20" height="20"/>
          </resources>
        </packageDescription>
        """,
    )
    component_path = package / "MainPage.xml"
    write_text(
        component_path,
        """
        <?xml version="1.0" encoding="utf-8"?>
        <component size="800,600">
          <displayList>
            <text id="n1" name="txt_title" text="Old" xy="10,20" size="100,30"/>
            <image id="n2" name="img_icon_a" src="old_img" xy="0,0" size="20,20"/>
            <image id="n3" name="img_icon_b" src="old_img" xy="30,0" size="20,20"/>
          </displayList>
        </component>
        """,
    )
    mcp = FakeMCP()
    component_tools.register(mcp, tmp_path, ui_project)
    return component_path, mcp.tools


def test_patch_component_dry_run_returns_diff_without_writing(tmp_path):
    component_path, tools = make_project(tmp_path)
    before = component_path.read_text(encoding="utf-8")
    operations = [
        {
            "op": "set_attr",
            "selector": {"by": "name", "value": "txt_title"},
            "attrs": {"text": "New", "xy": "40,50", "size": "200,60"},
        }
    ]

    result = json.loads(tools["fg_patch_component"]("PackageA", "MainPage", json.dumps(operations)))

    assert result["status"] == "success"
    assert result["applied"] is False
    assert result["dry_run"] is True
    assert result["operation_count"] == 1
    assert 'text="Old"' in result["diff"]
    assert 'text="New"' in result["diff"]
    assert component_path.read_text(encoding="utf-8") == before


def test_patch_component_apply_writes_backup_and_updates_node_attrs(tmp_path):
    component_path, tools = make_project(tmp_path)
    operations = [
        {
            "op": "set_attr",
            "selector": {"by": "id", "value": "n1"},
            "attrs": {"text": "Applied", "xy": "60,70"},
        }
    ]

    result = json.loads(
        tools["fg_patch_component"](
            "PackageA",
            "MainPage",
            json.dumps(operations),
            apply=True,
        )
    )

    updated = component_path.read_text(encoding="utf-8")
    assert result["status"] == "success"
    assert result["applied"] is True
    assert Path(result["backup_path"]).exists()
    assert 'text="Applied"' in updated
    assert 'xy="60,70"' in updated


def test_patch_component_batch_replace_updates_matching_attrs(tmp_path):
    component_path, tools = make_project(tmp_path)
    operations = [
        {
            "op": "replace_attr",
            "attr": "src",
            "old": "old_img",
            "new": "new_img",
        }
    ]

    result = json.loads(
        tools["fg_patch_component"](
            "PackageA",
            "MainPage",
            json.dumps(operations),
            apply=True,
        )
    )

    updated = component_path.read_text(encoding="utf-8")
    assert result["status"] == "success"
    assert result["operations"][0]["changed"] == 2
    assert 'src="old_img"' not in updated
    assert updated.count('src="new_img"') == 2


def test_patch_component_missing_node_does_not_write_or_backup(tmp_path):
    component_path, tools = make_project(tmp_path)
    before = component_path.read_text(encoding="utf-8")
    operations = [
        {
            "op": "set_attr",
            "selector": {"by": "id", "value": "missing"},
            "attrs": {"text": "Nope"},
        }
    ]

    result = json.loads(
        tools["fg_patch_component"](
            "PackageA",
            "MainPage",
            json.dumps(operations),
            apply=True,
        )
    )

    assert result["status"] == "error"
    assert result["code"] == "NODE_NOT_FOUND"
    assert component_path.read_text(encoding="utf-8") == before
    assert not (component_path.parent / ".mcp_backups").exists()


def test_patch_component_rolls_back_when_validation_adds_missing_reference(tmp_path):
    component_path, tools = make_project(tmp_path)
    before = component_path.read_text(encoding="utf-8")
    operations = [
        {
            "op": "replace_attr",
            "attr": "src",
            "old": "old_img",
            "new": "missing_img",
        }
    ]

    result = json.loads(
        tools["fg_patch_component"](
            "PackageA",
            "MainPage",
            json.dumps(operations),
            apply=True,
        )
    )

    assert result["status"] == "error"
    assert result["code"] == "VALIDATION_FAILED_ROLLED_BACK"
    assert Path(result["backup_path"]).exists()
    assert "missing_img" in "\n".join(result["new_errors"])
    assert component_path.read_text(encoding="utf-8") == before

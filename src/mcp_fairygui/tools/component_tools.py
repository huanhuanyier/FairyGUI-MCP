"""组件操作工具"""

import difflib
import json
import re
import time
from pathlib import Path
from typing import Optional, Any, Dict, List, Tuple
from fastmcp import FastMCP
import xml.etree.ElementTree as ET


NAME_PREFIXES = {
    "image": ("img_",),
    "text": ("txt_", "text_"),
    "loader": ("loader_", "lod_"),
    "component": ("com_", "Com_", "btn_", "bar_", "item_", "card_", "icon_", "mc_"),
    "list": ("lst_", "list_"),
    "graph": ("graph_",),
    "group": ("grp_", "group_"),
}

PATCH_ALLOWED_ATTRS = {
    "text",
    "xy",
    "size",
    "src",
    "url",
    "font",
    "fontSize",
    "color",
    "align",
    "vAlign",
    "visible",
    "alpha",
    "rotation",
}


class ComponentPatchError(Exception):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


def _json(data: Dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def _split_csv(value: str) -> List[str]:
    if not value:
        return []
    return [item for item in value.split(",") if item != ""]


def _parse_int(value: Optional[str], default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(float(value))
    except ValueError:
        return default


def _parse_pair(value: str, default: Tuple[int, int] = (0, 0)) -> List[int]:
    if not value:
        return [default[0], default[1]]
    parts = value.split(",")
    if len(parts) < 2:
        return [default[0], default[1]]
    return [_parse_int(parts[0], default[0]), _parse_int(parts[1], default[1])]


def _resource_path(pkg_dir: Path, resource: Dict[str, Any]) -> Path:
    rel = resource.get("path", "/").replace("\\", "/").strip("/")
    name = resource.get("name", "")
    return pkg_dir / rel / name if rel else pkg_dir / name


def _resource_public(resource: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not resource:
        return None
    public = {
        "type": resource.get("type", ""),
        "id": resource.get("id", ""),
        "name": resource.get("name", ""),
        "path": resource.get("path", "/"),
        "exported": resource.get("exported", False),
    }
    for key in ("width", "height", "scale9grid"):
        if resource.get(key) not in (None, ""):
            public[key] = resource[key]
    return public


def _load_package_index(ui_project_path: Path, package_name: str) -> Dict[str, Any]:
    pkg_dir = ui_project_path / "assets" / package_name
    package_xml = pkg_dir / "package.xml"

    if not pkg_dir.exists():
        raise FileNotFoundError(f"包不存在：{package_name}")
    if not package_xml.exists():
        raise FileNotFoundError(f"package.xml 不存在：{package_xml}")

    tree = ET.parse(package_xml)
    root = tree.getroot()
    resources_elem = root.find("resources")

    resources: List[Dict[str, Any]] = []
    by_id: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}

    if resources_elem is not None:
        for elem in resources_elem:
            resource = {
                "type": elem.tag,
                "id": elem.get("id", ""),
                "name": elem.get("name", ""),
                "path": elem.get("path", "/"),
                "exported": elem.get("exported", "false").lower() == "true",
                "width": elem.get("width"),
                "height": elem.get("height"),
                "scale9grid": elem.get("scale9grid", ""),
            }
            resources.append(resource)
            if resource["id"]:
                by_id[resource["id"]] = resource
            if resource["name"]:
                by_name[resource["name"]] = resource
                by_name[resource["name"].replace(".xml", "")] = resource

    return {
        "package": package_name,
        "package_id": root.get("id", ""),
        "pkg_dir": pkg_dir,
        "resources": resources,
        "by_id": by_id,
        "by_name": by_name,
    }


def _resolve_resource(index: Dict[str, Any], value: str) -> Optional[Dict[str, Any]]:
    if not value:
        return None
    return index["by_id"].get(value) or index["by_name"].get(value)


def _resolve_component(ui_project_path: Path, package_name: str, component_name: str) -> Dict[str, Any]:
    index = _load_package_index(ui_project_path, package_name)
    pkg_dir = index["pkg_dir"]
    normalized = component_name.replace(".xml", "")
    resource = None

    for candidate in index["resources"]:
        if candidate["type"] != "component":
            continue
        candidate_name = candidate["name"].replace(".xml", "")
        if candidate_name == normalized:
            resource = candidate
            break

    possible_paths: List[Path] = []
    if resource:
        possible_paths.append(_resource_path(pkg_dir, resource))
    possible_paths.extend([
        pkg_dir / f"{normalized}.xml",
        pkg_dir / "Items" / f"{normalized}.xml",
        pkg_dir / "control" / f"{normalized}.xml",
        pkg_dir / "Com" / f"{normalized}.xml",
    ])

    for path in possible_paths:
        if path.exists():
            return {
                "index": index,
                "resource": resource,
                "path": path,
                "xml": path.read_text(encoding="utf-8"),
            }

    raise FileNotFoundError(f"组件不存在：{package_name}/{component_name}")


def _parse_pages(controller: ET.Element) -> List[Dict[str, Any]]:
    pages = _split_csv(controller.get("pages", ""))
    result = []
    for pos in range(0, len(pages), 2):
        if pos + 1 >= len(pages):
            continue
        result.append({
            "index": pos // 2,
            "id": pages[pos],
            "name": pages[pos + 1],
        })

    for remark in controller.findall("remark"):
        page = remark.get("page", "")
        value = remark.get("value", "")
        for item in result:
            if item["id"] == page or str(item["index"]) == page:
                item["remark"] = value
    return result


def _parse_controllers(root: ET.Element) -> List[Dict[str, Any]]:
    controllers = []
    for ctrl in root.findall("controller"):
        controllers.append({
            "name": ctrl.get("name", ""),
            "alias": ctrl.get("alias", ""),
            "exported": ctrl.get("exported", "false").lower() == "true",
            "selected": _parse_int(ctrl.get("selected"), 0),
            "pages": _parse_pages(ctrl),
            "actions": [dict(action.attrib) for action in ctrl.findall("action")],
        })
    return controllers


def _parse_transitions(root: ET.Element) -> List[Dict[str, Any]]:
    transitions = []
    for transition in root.findall("transition"):
        items = []
        for item in transition.findall("item"):
            items.append({
                "time": _parse_int(item.get("time"), 0),
                "type": item.get("type", ""),
                "target": item.get("target", ""),
                "tween": item.get("tween", "false").lower() == "true",
                "duration": _parse_int(item.get("duration"), 0),
            })
        transitions.append({
            "name": transition.get("name", ""),
            "autoPlay": transition.get("autoPlay", "false").lower() == "true",
            "frameRate": _parse_int(transition.get("frameRate"), 24),
            "items": items,
        })
    return transitions


def _parse_loader_url(url: str) -> Dict[str, str]:
    if not url.startswith("ui://"):
        return {"raw": url, "package_id": "", "resource_id": url}
    payload = url[5:]
    if "/" in payload:
        package_id, resource_id = payload.rsplit("/", 1)
        return {"raw": url, "package_id": package_id, "resource_id": resource_id}
    if len(payload) <= 8:
        return {"raw": url, "package_id": "", "resource_id": payload}
    return {
        "raw": url,
        "package_id": payload[:-5],
        "resource_id": payload[-5:],
    }


def _node_resource(index: Dict[str, Any], elem: ET.Element) -> Optional[Dict[str, Any]]:
    if elem.tag in ("image", "component"):
        return _resource_public(_resolve_resource(index, elem.get("src", "")))
    if elem.tag == "loader":
        parsed = _parse_loader_url(elem.get("url", ""))
        if parsed["package_id"] in ("", index["package_id"]):
            return _resource_public(_resolve_resource(index, parsed["resource_id"]))
    if elem.tag == "text":
        return _resource_public(_resolve_resource(index, elem.get("font", "")))
    return None


def _parse_gears(elem: ET.Element) -> List[Dict[str, Any]]:
    gears = []
    for child in elem:
        if not child.tag.startswith("gear"):
            continue
        gears.append({
            "gear_type": child.tag,
            "controller": child.get("controller", ""),
            "pages": _split_csv(child.get("pages", "")),
            "values": _split_csv(child.get("values", "")),
            "default": child.get("default", ""),
        })
    return gears


def _parse_relations(elem: ET.Element) -> List[Dict[str, str]]:
    return [
        {
            "target": rel.get("target", ""),
            "sidePair": rel.get("sidePair", ""),
        }
        for rel in elem.findall("relation")
    ]


def _parse_nodes(root: ET.Element, index: Dict[str, Any]) -> List[Dict[str, Any]]:
    display_list = root.find("displayList")
    if display_list is None:
        return []

    nodes = []
    for elem in display_list:
        attrs = dict(elem.attrib)
        for key in ("id", "name", "xy", "size"):
            attrs.pop(key, None)
        nodes.append({
            "type": elem.tag,
            "id": elem.get("id", ""),
            "name": elem.get("name", ""),
            "xy": _parse_pair(elem.get("xy", "0,0")),
            "size": _parse_pair(elem.get("size", "0,0")),
            "attributes": attrs,
            "resource": _node_resource(index, elem),
            "gears": _parse_gears(elem),
            "relations": _parse_relations(elem),
        })
    return nodes


def _component_tree(ui_project_path: Path, package_name: str, component_name: str) -> Dict[str, Any]:
    resolved = _resolve_component(ui_project_path, package_name, component_name)
    root = ET.fromstring(resolved["xml"])
    return {
        "package": package_name,
        "component": component_name.replace(".xml", ""),
        "component_path": str(resolved["path"]),
        "resource": _resource_public(resolved["resource"]),
        "size": _parse_pair(root.get("size", "0,0")),
        "extention": root.get("extention", ""),
        "pivot": root.get("pivot", ""),
        "controllers": _parse_controllers(root),
        "nodes": _parse_nodes(root, resolved["index"]),
        "transitions": _parse_transitions(root),
    }


def _component_controller_report(ui_project_path: Path, package_name: str, component_name: str) -> Dict[str, Any]:
    tree = _component_tree(ui_project_path, package_name, component_name)
    gear_bindings = []
    for node in tree["nodes"]:
        for gear in node["gears"]:
            gear_bindings.append({
                "element_id": node["id"],
                "element_name": node["name"],
                **gear,
            })
    return {
        "package": package_name,
        "component": component_name.replace(".xml", ""),
        "controllers": tree["controllers"],
        "gear_bindings": gear_bindings,
    }


def _component_refs(ui_project_path: Path, package_name: str, component_name: str) -> Dict[str, Any]:
    resolved = _resolve_component(ui_project_path, package_name, component_name)
    root = ET.fromstring(resolved["xml"])
    index = resolved["index"]
    refs = {
        "images": [],
        "components": [],
        "fonts": [],
        "loaders": [],
    }
    missing = []

    display_list = root.find("displayList")
    if display_list is not None:
        for elem in display_list:
            node_name = elem.get("name", "")
            if elem.tag == "image":
                src = elem.get("src", "")
                resource = _resolve_resource(index, src)
                refs["images"].append({
                    "id": src,
                    "node": node_name,
                    "source": "src",
                    "resource": _resource_public(resource),
                })
                if src and not resource:
                    missing.append({"kind": "image", "id": src, "node": node_name, "source": "src"})
            elif elem.tag == "component":
                src = elem.get("src", "")
                resource = _resolve_resource(index, src)
                refs["components"].append({
                    "id": src,
                    "node": node_name,
                    "source": "src",
                    "resource": _resource_public(resource),
                })
                if src and not resource:
                    missing.append({"kind": "component", "id": src, "node": node_name, "source": "src"})
            elif elem.tag == "loader":
                url = elem.get("url", "")
                parsed = _parse_loader_url(url)
                resource = None
                if parsed["package_id"] in ("", index["package_id"]):
                    resource = _resolve_resource(index, parsed["resource_id"])
                refs["loaders"].append({
                    "id": parsed["resource_id"],
                    "package_id": parsed["package_id"],
                    "node": node_name,
                    "source": "url",
                    "resource": _resource_public(resource),
                })
                if parsed["resource_id"] and parsed["package_id"] in ("", index["package_id"]) and not resource:
                    missing.append({"kind": "loader", "id": parsed["resource_id"], "node": node_name, "source": "url"})
            elif elem.tag == "text":
                font = elem.get("font", "")
                resource = _resolve_resource(index, font)
                if font:
                    refs["fonts"].append({
                        "id": font,
                        "node": node_name,
                        "source": "font",
                        "resource": _resource_public(resource),
                    })

    return {
        "package": package_name,
        "component": component_name.replace(".xml", ""),
        "references": refs,
        "missing_references": missing,
    }


def _name_is_valid(element_type: str, name: str) -> bool:
    if not name or re.fullmatch(r"n\d+", name):
        return True
    prefixes = NAME_PREFIXES.get(element_type)
    if not prefixes:
        return True
    return name.startswith(prefixes)


def _image_needs_scale9(node: Dict[str, Any]) -> bool:
    resource = node.get("resource") or {}
    if node.get("type") != "image" or not resource:
        return False
    width = _parse_int(str(resource.get("width", "")), 0)
    height = _parse_int(str(resource.get("height", "")), 0)
    if width <= 0 or height <= 0:
        return False
    node_w, node_h = node.get("size", [0, 0])
    stretched = node_w > width or node_h > height
    return stretched and not resource.get("scale9grid")


def _validate_component(ui_project_path: Path, package_name: str, component_name: str) -> Dict[str, Any]:
    tree = _component_tree(ui_project_path, package_name, component_name)
    refs = _component_refs(ui_project_path, package_name, component_name)
    errors: List[str] = []
    warnings: List[str] = []

    if tree["size"] == [0, 0]:
        errors.append("缺少或无效 size 属性")

    for missing in refs["missing_references"]:
        errors.append(f"缺失资源: {missing['kind']} {missing['id']} (node={missing['node']}, source={missing['source']})")

    controller_by_name = {controller["name"]: controller for controller in tree["controllers"]}
    for controller in tree["controllers"]:
        if not controller["name"]:
            errors.append("控制器缺少 name 属性")
        page_count = len(controller["pages"])
        if page_count == 0:
            warnings.append(f"控制器页面为空: {controller['name']}")
        elif controller["selected"] < 0 or controller["selected"] >= page_count:
            errors.append(f"控制器默认页越界: {controller['name']} selected={controller['selected']} pages={page_count}")

    ids = set()
    names = set()
    for node in tree["nodes"]:
        node_id = node["id"]
        node_name = node["name"]
        if node_id:
            if node_id in ids:
                errors.append(f"元素 ID 重复: {node_id}")
            ids.add(node_id)
        if node_name:
            if node_name in names:
                warnings.append(f"元素名称重复: {node_name}")
            names.add(node_name)
        if not _name_is_valid(node["type"], node_name):
            warnings.append(f"命名不规范: {node_name} (type={node['type']})")
        if _image_needs_scale9(node):
            warnings.append(f"九宫格缺失: {node_name} (resource={node['resource']['id']})")
        for gear in node["gears"]:
            controller_name = gear["controller"]
            if controller_name and controller_name not in controller_by_name:
                errors.append(f"Gear 引用不存在的控制器: {node_name}.{gear['gear_type']} -> {controller_name}")

    return {
        "package": package_name,
        "component": component_name.replace(".xml", ""),
        "errors": errors,
        "warnings": warnings,
        "issue_count": len(errors) + len(warnings),
    }


def _format_validation_report(result: Dict[str, Any]) -> str:
    title = f"{result['package']}/{result['component']}"
    lines = [f"# 组件验证报告：{title}", ""]
    if result["errors"]:
        lines.append("## 错误")
        for error in result["errors"]:
            lines.append(f"- {error}")
        lines.append("")
    if result["warnings"]:
        lines.append("## 警告")
        for warning in result["warnings"]:
            lines.append(f"- {warning}")
        lines.append("")
    if result["issue_count"] == 0:
        lines.append("## 验证通过")
        lines.append("组件符合当前审查规则，未发现问题。")
    return "\n".join(lines)


def _component_names_from_package(ui_project_path: Path, package_name: str) -> List[str]:
    index = _load_package_index(ui_project_path, package_name)
    names = []
    for resource in index["resources"]:
        if resource["type"] == "component":
            names.append(resource["name"].replace(".xml", ""))
    return names


def _format_batch_report(package_name: str, results: List[Dict[str, Any]], heading: str) -> str:
    issue_count = sum(item["issue_count"] for item in results)
    lines = [f"# {heading}: {package_name}", "", f"检查组件数: {len(results)}", f"发现 {issue_count} 个问题", ""]
    for result in results:
        title = f"{result['package']}/{result['component']}"
        lines.append(f"## {title}")
        if result["issue_count"] == 0:
            lines.append("- 验证通过")
        else:
            for error in result["errors"]:
                lines.append(f"- 错误: {error}")
            for warning in result["warnings"]:
                lines.append(f"- 警告: {warning}")
        lines.append("")
    return "\n".join(lines)


def _patch_error(code: str, message: str, **details: Any) -> ComponentPatchError:
    return ComponentPatchError(code, message, **details)


def _load_patch_operations(operations_json: str) -> List[Dict[str, Any]]:
    try:
        operations = json.loads(operations_json)
    except json.JSONDecodeError as e:
        raise _patch_error("INVALID_OPERATIONS_JSON", str(e))
    if not isinstance(operations, list) or not operations:
        raise _patch_error("INVALID_OPERATIONS", "operations_json 必须是非空 JSON 数组")
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise _patch_error("INVALID_OPERATION", "每个 operation 必须是对象", index=index)
    return operations


def _serialize_component_xml(root: ET.Element) -> str:
    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode", short_empty_elements=True)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + xml_body.replace(" />", "/>") + "\n"


def _component_diff(old_xml: str, new_xml: str, component_path: Path) -> str:
    return "".join(difflib.unified_diff(
        old_xml.splitlines(keepends=True),
        new_xml.splitlines(keepends=True),
        fromfile=str(component_path),
        tofile=str(component_path),
    ))


def _iter_nodes_with_path(root: ET.Element) -> List[Tuple[ET.Element, str]]:
    display_list = root.find("displayList")
    if display_list is None:
        return []

    result: List[Tuple[ET.Element, str]] = []

    def visit(parent: ET.Element, prefix: str = "") -> None:
        for child in list(parent):
            token = child.get("name") or child.get("id") or child.tag
            path = f"{prefix}/{token}" if prefix else token
            result.append((child, path))
            visit(child, path)

    visit(display_list)
    return result


def _find_patch_node(root: ET.Element, selector: Dict[str, Any]) -> ET.Element:
    if not isinstance(selector, dict):
        raise _patch_error("INVALID_SELECTOR", "selector 必须是对象")
    by = selector.get("by", "id")
    value = str(selector.get("value", "")).strip()
    if by not in {"id", "name", "path"}:
        raise _patch_error("INVALID_SELECTOR", "selector.by 只支持 id、name、path", by=by)
    if not value:
        raise _patch_error("INVALID_SELECTOR", "selector.value 不能为空", by=by)

    for node, path in _iter_nodes_with_path(root):
        if by == "id" and node.get("id", "") == value:
            return node
        if by == "name" and node.get("name", "") == value:
            return node
        if by == "path" and path == value:
            return node

    raise _patch_error("NODE_NOT_FOUND", f"未找到节点：{value}", selector=selector)


def _check_patch_attr(attr: str) -> None:
    if attr not in PATCH_ALLOWED_ATTRS:
        raise _patch_error(
            "ATTRIBUTE_NOT_ALLOWED",
            f"不允许修改属性：{attr}",
            attr=attr,
            allowed=sorted(PATCH_ALLOWED_ATTRS),
        )


def _apply_set_attr(root: ET.Element, operation: Dict[str, Any], index: int) -> Dict[str, Any]:
    attrs = operation.get("attrs")
    if not isinstance(attrs, dict) or not attrs:
        raise _patch_error("INVALID_OPERATION", "set_attr 需要非空 attrs 对象", index=index)

    node = _find_patch_node(root, operation.get("selector", {}))
    before = {}
    after = {}
    for attr, value in attrs.items():
        _check_patch_attr(attr)
        before[attr] = node.get(attr, "")
        node.set(attr, str(value))
        after[attr] = node.get(attr, "")

    return {
        "op": "set_attr",
        "index": index,
        "node": {
            "id": node.get("id", ""),
            "name": node.get("name", ""),
            "type": node.tag,
        },
        "changed": sum(1 for attr in after if before[attr] != after[attr]),
        "before": before,
        "after": after,
    }


def _apply_replace_attr(root: ET.Element, operation: Dict[str, Any], index: int) -> Dict[str, Any]:
    attr = operation.get("attr", "")
    old = operation.get("old")
    new = operation.get("new")
    tag = operation.get("tag")
    if not attr or old is None or new is None:
        raise _patch_error("INVALID_OPERATION", "replace_attr 需要 attr、old、new", index=index)
    _check_patch_attr(attr)

    changed_nodes = []
    for node, path in _iter_nodes_with_path(root):
        if tag and node.tag != tag:
            continue
        if node.get(attr) == str(old):
            node.set(attr, str(new))
            changed_nodes.append({
                "id": node.get("id", ""),
                "name": node.get("name", ""),
                "type": node.tag,
                "path": path,
            })

    return {
        "op": "replace_attr",
        "index": index,
        "attr": attr,
        "old": str(old),
        "new": str(new),
        "changed": len(changed_nodes),
        "nodes": changed_nodes,
    }


def _apply_patch_operations(root: ET.Element, operations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    results = []
    for index, operation in enumerate(operations):
        op_name = operation.get("op")
        if op_name == "set_attr":
            results.append(_apply_set_attr(root, operation, index))
        elif op_name == "replace_attr":
            results.append(_apply_replace_attr(root, operation, index))
        else:
            raise _patch_error("UNSUPPORTED_OPERATION", f"不支持的操作：{op_name}", index=index)
    return results


def _write_component_xml(component_path: Path, xml_content: str) -> None:
    tmp_path = component_path.with_suffix(component_path.suffix + ".tmp")
    tmp_path.write_text(xml_content, encoding="utf-8", newline="\n")
    ET.parse(tmp_path)
    tmp_path.replace(component_path)


def _make_component_backup(component_path: Path, original_xml: str) -> Path:
    backup_dir = component_path.parent / ".mcp_backups"
    backup_dir.mkdir(exist_ok=True)
    timestamp = int(time.time() * 1000)
    backup_path = backup_dir / f"{component_path.name}.{timestamp}.bak"
    backup_path.write_text(original_xml, encoding="utf-8", newline="\n")
    return backup_path


def _rollback_component(component_path: Path, backup_path: Path) -> None:
    component_path.write_text(backup_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def register(mcp: FastMCP, project_root: Path, ui_project_path: Path):
    """注册组件操作工具"""

    @mcp.tool()
    def fg_read_component(package_name: str, component_name: str) -> str:
        """读取组件 XML 内容

        Args:
            package_name: 包名称
            component_name: 组件名称（不含 .xml 后缀）

        Returns:
            组件 XML 内容
        """
        try:
            return _resolve_component(ui_project_path, package_name, component_name)["xml"]
        except Exception as e:
            return f"读取错误：{str(e)}"

    @mcp.tool()
    def fg_parse_component(package_name: str, component_name: str) -> str:
        """解析组件并生成自然语言描述

        将组件 XML 解析为易于理解的结构化描述，包含：
        - 基础属性（尺寸、扩展类型等）
        - 控制器定义
        - 显示列表元素
        - Gear 和 Relation 配置
        - Transition 动画

        Args:
            package_name: 包名称
            component_name: 组件名称

        Returns:
            组件的结构化描述
        """
        # 先读取组件
        xml_content = fg_read_component(package_name, component_name)
        if xml_content.startswith("错误"):
            return xml_content

        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as e:
            return f"XML 解析错误：{str(e)}"

        # 解析组件
        lines = [f"# 组件描述：{component_name}", ""]

        # 基础属性
        size = root.get("size", "0,0").split(",")
        extention = root.get("extention", "")
        pivot = root.get("pivot", "")
        opaque = root.get("opaque", "true")

        lines.append("## 基础属性")
        lines.append(f"- **尺寸**: {size[0]} x {size[1]}")
        if extention:
            lines.append(f"- **扩展类型**: {extention}")
        if pivot:
            lines.append(f"- **中心点**: {pivot}")
        lines.append(f"- **不透明**: {opaque}")
        lines.append("")

        # 控制器
        controllers = root.findall("controller")
        if controllers:
            lines.append("## 控制器定义")
            lines.append("")
            for i, ctrl in enumerate(controllers, 1):
                name = ctrl.get("name", "")
                alias = ctrl.get("alias", "")
                exported = ctrl.get("exported", "false") == "true"
                selected = ctrl.get("selected", "0")

                lines.append(f"### {i}. {name} 控制器")
                if alias:
                    lines.append(f"- 别名：{alias}")
                if exported:
                    lines.append(f"- 已导出")
                lines.append(f"- 默认页：{selected}")

                # 页面
                pages_str = ctrl.get("pages", "")
                if pages_str:
                    pages = pages_str.split(",")
                    lines.append(f"- 页面:")
                    for j in range(0, len(pages), 2):
                        if j + 1 < len(pages):
                            lines.append(f"  - {pages[j]}: {pages[j+1]}")

                # 备注
                remarks = ctrl.findall("remark")
                if remarks:
                    lines.append(f"- 备注:")
                    for remark in remarks:
                        page = remark.get("page", "")
                        value = remark.get("value", "")
                        lines.append(f"  - 页面 {page}: {value}")

                lines.append("")

        # 显示列表
        display_list = root.find("displayList")
        if display_list is not None:
            elements = list(display_list)
            if elements:
                lines.append("## 显示列表")
                lines.append(f"共 {len(elements)} 个元素")
                lines.append("")

                for i, elem in enumerate(elements, 1):
                    tag = elem.tag
                    elem_id = elem.get("id", "")
                    elem_name = elem.get("name", "")
                    xy = elem.get("xy", "0,0")
                    size = elem.get("size", "")

                    lines.append(f"### {i}. [{tag}] {elem_name}")
                    lines.append(f"- ID: {elem_id}")
                    lines.append(f"- 位置：{xy}")
                    if size:
                        lines.append(f"- 尺寸：{size}")

                    # 元素特有属性
                    if tag == "image":
                        src = elem.get("src", "")
                        if src:
                            lines.append(f"- 资源：{src}")
                        color = elem.get("color", "")
                        if color:
                            lines.append(f"- 颜色：{color}")

                    elif tag == "text":
                        text_content = elem.get("text", "")
                        font = elem.get("font", "")
                        font_size = elem.get("fontSize", "")
                        color = elem.get("color", "")
                        align = elem.get("align", "")
                        v_align = elem.get("vAlign", "")

                        if text_content:
                            lines.append(f"- 文本：\"{text_content}\"")
                        if font:
                            lines.append(f"- 字体：{font}")
                        if font_size:
                            lines.append(f"- 字号：{font_size}")
                        if color:
                            lines.append(f"- 颜色：{color}")
                        if align or v_align:
                            lines.append(f"- 对齐：{align} / {v_align}")

                    elif tag == "loader":
                        url = elem.get("url", "")
                        fill = elem.get("fill", "")
                        if url:
                            lines.append(f"- URL: {url}")
                        if fill:
                            lines.append(f"- 填充：{fill}")

                    elif tag == "list":
                        layout = elem.get("layout", "")
                        default_item = elem.get("defaultItem", "")
                        overflow = elem.get("overflow", "")
                        auto_clear = elem.get("autoClearItems", "")
                        margin = elem.get("margin", "")
                        line_gap = elem.get("lineGap", "")
                        col_gap = elem.get("colGap", "")
                        if layout:
                            lines.append(f"- 布局：{layout}")
                        if default_item:
                            lines.append(f"- 默认项：{default_item}")
                        if overflow:
                            lines.append(f"- 溢出：{overflow}")
                        if auto_clear == "true":
                            lines.append(f"- 自动清理项：true")
                        if margin:
                            lines.append(f"- 边距：{margin}")
                        if line_gap:
                            lines.append(f"- 行间距：{line_gap}")
                        if col_gap:
                            lines.append(f"- 列间距：{col_gap}")

                    elif tag == "component":
                        src = elem.get("src", "")
                        pkg = elem.get("pkg", "")
                        if src:
                            lines.append(f"- 组件：{src}")
                        if pkg:
                            lines.append(f"- 包：{pkg}")

                    # customData（插件配置：i18n/feature_lock/shortNumber 等）
                    custom_data = elem.get("customData", "")
                    if custom_data:
                        lines.append(f"- customData: {custom_data}")

                    # group 归属
                    group = elem.get("group", "")
                    if group:
                        lines.append(f"- 所属分组: {group}")

                    # Gear
                    gears = [child for child in elem if child.tag.startswith("gear")]
                    if gears:
                        lines.append(f"- Gear:")
                        for gear in gears:
                            gear_name = gear.tag
                            controller = gear.get("controller", "")
                            pages = gear.get("pages", "")
                            values = gear.get("values", "")
                            lines.append(f"  - {gear_name}: 控制器={controller}, 页面={pages}")
                            if values:
                                lines.append(f"    值：{values}")

                    # Relation
                    relations = elem.findall("relation")
                    if relations:
                        lines.append(f"- Relation:")
                        for rel in relations:
                            target = rel.get("target", "")
                            side_pair = rel.get("sidePair", "")
                            lines.append(f"  - 目标：{target or '组件本身'}, 关系：{side_pair}")

                    # 元素内扩展属性（Button/Label 等子节点）
                    ext_tags = ("Button", "Label", "ProgressBar", "Slider", "ComboBox", "Tree")
                    for child in elem:
                        if child.tag in ext_tags:
                            ext_attrs = child.attrib
                            if ext_attrs:
                                lines.append(f"- {child.tag} 扩展:")
                                for attr, value in ext_attrs.items():
                                    lines.append(f"  - {attr}: {value}")

                    lines.append("")

        # 扩展属性
        for ext_tag in ["Button", "Label", "ProgressBar", "Slider"]:
            ext_elem = root.find(ext_tag)
            if ext_elem is not None:
                lines.append(f"## {ext_tag} 扩展属性")
                for attr, value in ext_elem.attrib.items():
                    lines.append(f"- {attr}: {value}")
                lines.append("")

        # Transition
        transitions = root.findall("transition")
        if transitions:
            lines.append("## 动画定义")
            lines.append("")
            for trans in transitions:
                name = trans.get("name", "")
                auto_play = trans.get("autoPlay", "false") == "true"
                frame_rate = trans.get("frameRate", "24")

                lines.append(f"### {name}")
                lines.append(f"- 自动播放：{auto_play}")
                lines.append(f"- 帧率：{frame_rate}")

                items = trans.findall("item")
                if items:
                    lines.append(f"- 动画帧 ({len(items)} 个):")
                    for item in items[:10]:  # 限制显示数量
                        time = item.get("time", "")
                        item_type = item.get("type", "")
                        target = item.get("target", "")
                        lines.append(f"  - 帧 {time}: {item_type} -> {target}")

                lines.append("")

        return "\n".join(lines)

    @mcp.tool()
    def fg_component_tree(package_name: str, component_name: str) -> str:
        """读取组件完整 UI 树，返回机器可读 JSON

        中文定位：组件 UI 树读取器。
        英文技术名：fg_component_tree。
        用途：读取组件尺寸、控制器、显示列表节点、节点属性、Gear、Relation、动效和直接资源引用。
        """
        try:
            return _json(_component_tree(ui_project_path, package_name, component_name))
        except Exception as e:
            return _json({"error": str(e), "package": package_name, "component": component_name})

    @mcp.tool()
    def fg_component_controllers(package_name: str, component_name: str) -> str:
        """读取组件控制器、页面、默认状态和 Gear 绑定，返回 JSON"""
        try:
            return _json(_component_controller_report(ui_project_path, package_name, component_name))
        except Exception as e:
            return _json({"error": str(e), "package": package_name, "component": component_name})

    @mcp.tool()
    def fg_component_refs(package_name: str, component_name: str) -> str:
        """读取组件关联资源，包含图片、组件、字体、loader 引用和缺失引用，返回 JSON"""
        try:
            return _json(_component_refs(ui_project_path, package_name, component_name))
        except Exception as e:
            return _json({"error": str(e), "package": package_name, "component": component_name})

    # ========== fg_write_component 已暂时禁用 ==========
    # @mcp.tool()
    # def fg_write_component(
    #     package_name: str,
    #     component_name: str,
    #     xml_content: str,
    #     create_if_not_exists: bool = False
    # ) -> str:
    #     """写入组件 XML 内容
    #
    #     Args:
    #         package_name: 包名称
    #         component_name: 组件名称
    #         xml_content: XML 内容
    #         create_if_not_exists: 如果组件不存在是否创建
    #
    #     Returns:
    #         操作结果
    #     """
    #     pkg_dir = ui_project_path / "assets" / package_name
    #     if not pkg_dir.exists():
    #         return f"错误：包不存在：{package_name}"
    #
    #     # 查找组件文件
    #     component_file = None
    #     package_xml = pkg_dir / "package.xml"
    #
    #     if package_xml.exists():
    #         try:
    #             tree = ET.parse(package_xml)
    #             root = tree.getroot()
    #             resources = root.find("resources")
    #             if resources:
    #                 for res in resources:
    #                     if res.tag == "component" and res.get("name", "").replace(".xml", "") == component_name:
    #                         res_path = res.get("path", "")
    #                         if res_path:
    #                             component_file = pkg_dir / res_path / f"{component_name}.xml"
    #                         break
    #         except Exception:
    #             pass
    #
    #     if not component_file:
    #         component_file = pkg_dir / f"{component_name}.xml"
    #
    #     if not component_file.exists() and not create_if_not_exists:
    #         return f"错误：组件不存在：{component_name}，如需创建请设置 create_if_not_exists=true"
    #
    #     try:
    #         # 验证 XML 格式
    #         ET.fromstring(xml_content)
    #
    #         # 确保目录存在
    #         component_file.parent.mkdir(parents=True, exist_ok=True)
    #
    #         # 写入文件
    #         with open(component_file, "w", encoding="utf-8") as f:
    #             f.write(xml_content)
    #
    #         return f"成功写入组件：{package_name}/{component_name}"
    #     except ET.ParseError as e:
    #         return f"XML 格式错误：{str(e)}"
    #     except Exception as e:
    #         return f"写入错误：{str(e)}"

    @mcp.tool()
    def fg_patch_component(
        package_name: str,
        component_name: str,
        operations_json: str,
        apply: bool = False,
        create_backup: bool = True,
        rollback_on_new_errors: bool = True,
    ) -> str:
        """安全补丁式修改组件 XML

        中文定位：组件安全补丁工具。
        英文技术名：fg_patch_component。
        用途：在默认 dry-run 下生成 diff；显式 apply=True 时才写入。写入前创建备份，
        写入后重新解析 XML 并运行组件校验；如果新增错误且开启 rollback_on_new_errors，
        会恢复备份并返回结构化错误。

        operations_json 示例：
        [
          {
            "op": "set_attr",
            "selector": {"by": "id", "value": "n1"},
            "attrs": {"text": "标题", "xy": "10,20", "size": "120,40"}
          },
          {
            "op": "replace_attr",
            "attr": "src",
            "old": "old_img",
            "new": "new_img"
          }
        ]
        """
        backup_path = None
        try:
            operations = _load_patch_operations(operations_json)
            resolved = _resolve_component(ui_project_path, package_name, component_name)
            component_path = resolved["path"]
            original_xml = resolved["xml"]
            root = ET.fromstring(original_xml)
            before_validation = _validate_component(ui_project_path, package_name, component_name)

            operation_results = _apply_patch_operations(root, operations)
            new_xml = _serialize_component_xml(root)
            ET.fromstring(new_xml)
            diff = _component_diff(original_xml, new_xml, component_path)

            base_result = {
                "status": "success",
                "package": package_name,
                "component": component_name.replace(".xml", ""),
                "component_path": str(component_path),
                "dry_run": not apply,
                "applied": False,
                "operation_count": len(operation_results),
                "operations": operation_results,
                "diff": diff,
            }

            if not apply:
                return _json(base_result)

            if not diff:
                base_result["dry_run"] = False
                base_result["validation"] = before_validation
                return _json(base_result)

            if create_backup:
                backup_path = _make_component_backup(component_path, original_xml)
                base_result["backup_path"] = str(backup_path)

            _write_component_xml(component_path, new_xml)

            after_validation = _validate_component(ui_project_path, package_name, component_name)
            before_errors = set(before_validation.get("errors", []))
            after_errors = set(after_validation.get("errors", []))
            new_errors = sorted(after_errors - before_errors)

            if new_errors and rollback_on_new_errors and backup_path:
                _rollback_component(component_path, backup_path)
                return _json({
                    "status": "error",
                    "code": "VALIDATION_FAILED_ROLLED_BACK",
                    "message": "写入后组件校验出现新增错误，已回滚到备份",
                    "package": package_name,
                    "component": component_name.replace(".xml", ""),
                    "component_path": str(component_path),
                    "backup_path": str(backup_path),
                    "new_errors": new_errors,
                    "validation_before": before_validation,
                    "validation_after": after_validation,
                    "diff": diff,
                })

            base_result["applied"] = True
            base_result["dry_run"] = False
            base_result["validation"] = after_validation
            if new_errors:
                base_result["new_errors"] = new_errors
            return _json(base_result)

        except ComponentPatchError as e:
            return _json({
                "status": "error",
                "code": e.code,
                "message": e.message,
                **e.details,
            })
        except Exception as e:
            if backup_path:
                try:
                    _rollback_component(Path(component_path), backup_path)
                    return _json({
                        "status": "error",
                        "code": "WRITE_FAILED_ROLLED_BACK",
                        "message": str(e),
                        "backup_path": str(backup_path),
                    })
                except Exception as rollback_error:
                    return _json({
                        "status": "error",
                        "code": "WRITE_FAILED_ROLLBACK_FAILED",
                        "message": str(e),
                        "rollback_error": str(rollback_error),
                        "backup_path": str(backup_path),
                    })
            return _json({
                "status": "error",
                "code": "PATCH_COMPONENT_FAILED",
                "message": str(e),
            })

    @mcp.tool()
    def fg_validate_component(package_name: str, component_name: str) -> str:
        """验证组件规范

        检查组件是否符合 FairyGUI 规范和项目最佳实践：
        - XML 格式正确性
        - 必要属性完整性
        - 命名规范
        - 资源引用有效性

        Args:
            package_name: 包名称
            component_name: 组件名称

        Returns:
            验证结果
        """
        try:
            return _format_validation_report(_validate_component(ui_project_path, package_name, component_name))
        except Exception as e:
            return f"验证失败：{str(e)}"

    @mcp.tool()
    def fg_validate_package(package_name: str) -> str:
        """批量校验包内全部组件

        中文定位：包级审查器。
        英文技术名：fg_validate_package。
        用途：检查一个 FairyGUI 包内所有已登记组件的缺图、引用断链、命名、九宫格和控制器状态。
        """
        try:
            results = [
                _validate_component(ui_project_path, package_name, component_name)
                for component_name in _component_names_from_package(ui_project_path, package_name)
            ]
            return _format_batch_report(package_name, results, "Package Validation")
        except Exception as e:
            return f"包校验失败：{str(e)}"

    @mcp.tool()
    def fg_batch_check(package_name: str, component_names: Optional[str] = None) -> str:
        """批量检查一个包内的多个组件

        Args:
            package_name: 包名称
            component_names: 组件名列表，使用逗号、分号或换行分隔；不传则检查全包
        """
        try:
            if component_names:
                names = [
                    item.strip().replace(".xml", "")
                    for item in re.split(r"[,;\n]+", component_names)
                    if item.strip()
                ]
            else:
                names = _component_names_from_package(ui_project_path, package_name)
            results = [
                _validate_component(ui_project_path, package_name, component_name)
                for component_name in names
            ]
            return _format_batch_report(package_name, results, "Batch Check")
        except Exception as e:
            return f"批量检查失败：{str(e)}"

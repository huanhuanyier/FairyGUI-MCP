# FairyGUI MCP 审查型 V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 FairyGUI MCP 增加只读审查型 V1 工具，让 Codex 能稳定读取 UI 树、控制器、资源引用，并执行组件/包级批量校验。

**Architecture:** 先在 Python 离线层实现，不依赖 FairyGUI 编辑器在线状态。新增工具继续注册在 `component_tools.py`，并抽取私有解析/校验 helper，返回 JSON 文本或 Markdown 报告。编辑器操控和写入不进入本轮。

**Tech Stack:** Python 3.10+、FastMCP、`xml.etree.ElementTree`、pytest。

---

### Task 1: 只读审查工具测试

**Files:**
- Create: `tests/test_component_audit_tools.py`
- Modify: none

- [ ] **Step 1: Write failing tests**

测试目标：
- `fg_component_tree` 返回机器可读 UI 树。
- `fg_component_controllers` 返回控制器、页面、默认状态和 gear 绑定。
- `fg_component_refs` 返回图片、组件、字体、loader 引用，并报告缺失资源。
- `fg_validate_component` 报告缺图、断链、命名、九宫格、控制器状态问题。
- `fg_validate_package` / `fg_batch_check` 批量检查包或组件列表。

- [ ] **Step 2: Run tests and verify RED**

Run: `python -m pytest tests/test_component_audit_tools.py -q`

Expected: tests fail because the new MCP tools do not exist yet.

### Task 2: 实现离线审查能力

**Files:**
- Modify: `src/mcp_fairygui/tools/component_tools.py`
- Test: `tests/test_component_audit_tools.py`

- [ ] **Step 1: Implement helper layer**

实现组件路径解析、`package.xml` 资源索引、组件 XML 解析、资源引用提取、命名和控制器校验 helper。

- [ ] **Step 2: Register new tools**

新增：
- `fg_component_tree`
- `fg_component_controllers`
- `fg_component_refs`
- `fg_validate_package`
- `fg_batch_check`

增强：
- `fg_validate_component`

- [ ] **Step 3: Run tests and verify GREEN**

Run: `python -m pytest tests/test_component_audit_tools.py -q`

Expected: all tests pass.

### Task 3: 回归验证

**Files:**
- Existing MCP source and tests

- [ ] **Step 1: Run focused tests**

Run: `python -m pytest tests/test_component_audit_tools.py -q`

- [ ] **Step 2: Run import check**

Run: `python -m compileall src tests`

- [ ] **Step 3: Review no write capability was added**

Confirm no disabled write tools were enabled and no Lua bridge write handler was added.

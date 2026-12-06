"""Structural gate preventing ROS 2 or Linux-only dependencies from returning."""

import ast
from pathlib import Path

FORBIDDEN_MODULES = frozenset({
    'rclpy',
    'ament_copyright',
    'ament_flake8',
    'ament_pep257',
    'ament_index_python',
    'rosidl_runtime_py',
    'action_msgs',
    'builtin_interfaces',
    'std_msgs',
    'std_srvs',
    'sensor_msgs',
    'cv_bridge',
    'fcntl',
    'termios',
    'pty',
    'pwd',
    'grp',
    'syslog',
})

REPO_ROOT = Path(__file__).resolve().parents[1]


def find_forbidden_imports_in_source(source: str, filename: str = '<memory>') -> list[str]:
    """Return any forbidden top-level imports found by parsing Python AST."""
    tree = ast.parse(source, filename=filename)
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split('.')[0]
                if top in FORBIDDEN_MODULES:
                    hits.append(f'{filename}:{node.lineno}: import {alias.name}')
        elif isinstance(node, ast.ImportFrom) and node.module:
            top = node.module.split('.')[0]
            if top in FORBIDDEN_MODULES:
                hits.append(f'{filename}:{node.lineno}: from {node.module} import ...')
    return hits


def _iter_repo_python_files() -> list[Path]:
    files: list[Path] = []
    for folder_name in ('src', 'tools', 'tests'):
        folder = REPO_ROOT / folder_name
        if folder.exists():
            files.extend(p for p in folder.rglob('*.py') if '.venv' not in p.parts)
    files.extend(p for p in REPO_ROOT.glob('*.py'))
    return sorted(files)


def test_no_forbidden_ros2_or_linux_imports():
    """Verify every Python file in the repo imports zero ROS 2 or Linux-only modules."""
    violations: list[str] = []
    py_files = _iter_repo_python_files()
    assert py_files, 'Expected Python files in repository'
    for path in py_files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        violations.extend(find_forbidden_imports_in_source(path.read_text(encoding='utf-8'), rel))
    assert not violations, f'Forbidden imports detected: {violations}'


def test_no_ros2_build_manifests_or_opt_ros_scripts():
    """Verify CMake, package.xml, ROS IDL files, and /opt/ros shell scripts are gone."""
    bad_files: list[str] = []
    for path in REPO_ROOT.rglob('*'):
        if '.git' in path.parts or '.venv' in path.parts or '.audit' in path.parts:
            continue
        if path.is_file() and (
            path.name in ('CMakeLists.txt', 'package.xml')
            or path.suffix in ('.msg', '.action', '.srv')
            or (path.suffix == '.sh' and '/opt/ros' in path.read_text(encoding='utf-8', errors='ignore'))
        ):
            bad_files.append(path.relative_to(REPO_ROOT).as_posix())
    assert not bad_files, f'Legacy ROS 2 / Ubuntu files still present: {bad_files}'


def test_gate_catches_planted_forbidden_imports():
    """Prove the AST gate fails on forbidden ROS 2 and POSIX imports."""
    assert find_forbidden_imports_in_source('import rclpy\n') == ['<memory>:1: import rclpy']
    assert find_forbidden_imports_in_source('from fcntl import flock\n') == [
        '<memory>:1: from fcntl import ...',
    ]

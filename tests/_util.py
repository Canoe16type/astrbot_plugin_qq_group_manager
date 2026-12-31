"""测试公共工具：插件根路径、包导入与测试辅助。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QGM2 = ROOT / "qgm2"
if str(QGM2) not in sys.path:
    sys.path.insert(0, str(QGM2))
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

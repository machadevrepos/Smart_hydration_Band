import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
SCH = os.path.normpath(os.path.join(HERE, '..', '..', 'kicad_project_rev_b', 'project1.kicad_sch'))

from sch_edit import Schematic  # noqa: E402


def load():
    return Schematic(SCH)

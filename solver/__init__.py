"""Custom Solutions: game tree, ranges, action space, EV, strategy evaluation and the solver interface.

The numerical core (CFR, equity matrices, closed formulas) lives in
``strategy``; this package is the layer a study tool talks to.  Every result
is classified by :class:`solver.interface.SolutionClass` so that an equity
simulation or a heuristic is never presented as an equilibrium.
"""

from .action_space import ActionSpace
from .interface import ALGORITHMS, SolutionClass, SolutionStore, SolveJob, classify, run_job
from .tree import TreeInfo, describe_tree

__all__ = ["ALGORITHMS", "ActionSpace", "SolutionClass", "SolutionStore", "SolveJob", "TreeInfo", "classify",
           "describe_tree", "run_job"]

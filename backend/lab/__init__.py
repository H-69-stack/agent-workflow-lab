"""Workflow Research Lab — an independent laboratory for studying agent workflows.

The research question is narrow on purpose: *how much does an evaluation tell you about a
workflow, and how much fidelity can a cheaper run keep?*  This package implements the
instrument (M) and fidelity (F) channels of the plan; the search/credit channel (S/A) is
declared but not built, and says so where you would use it.

Coupling to the main system is one-directional and read-only: see :mod:`lab.registry`
(declarative manifests) and :mod:`lab.taskset` (a frozen task set).  Nothing here imports
the main system's business code, which is why the lab starts in a second rather than the
main system's full capability-discovery pass.
"""

__version__ = "0.1.0"

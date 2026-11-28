"""Research reproduction scripts, run from ``backend/``.

These are not checks: they take minutes to hours and they write the numbers that appear in
``docs/sa-results.md`` and the README.  The point of moving them here is that a published table
must be reproducible from version-controlled code — as shell scripts in a scratch directory
they were not.

Order matters:

    1. python -m scripts.space_ceiling   # decides WHICH tasks are comparable (writes the list)
    2. python -m scripts.arm_sweep       # four arms x those tasks, ~12 minutes
    3. python -m scripts.arm_analyse     # aggregate + paired bootstrap

Step 1 is separate on purpose: if the sweep chose its own tasks, the denominator of the
published table would be an accident and nobody could tell which tasks were left out.
"""

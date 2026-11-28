"""Verification scripts (run by hand, not collected by pytest).

Each script answers one question and prints its answer:

- ``check_ladder``      does the assembled pipeline reproduce the probe's fidelity numbers?
- ``check_export``      does a real candidate translate into a valid main-system payload?
- ``check_import``      does the *main system itself* accept it — create() AND publish()?
- ``check_negative``    is the validator actually able to say no (9 corrupted payloads)?
- ``check_api``         does the HTTP API behave, end to end, as the browser will drive it?

Run from ``backend/``:  python -m tests.check_import
"""

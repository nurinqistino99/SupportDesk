# Evaluation files

These files were supplied as an evaluation package. The 20 test cases are retained in `eval_questions.json`.

The supplied runner is not executable against this project yet. It expects `backend/desk.py`, `backend/graph.py` and
`backend/harness.py`, while this application keeps its modules at the project root and does not implement that
evaluation API. Do not run `eval.py` as a completed project evaluation or claim its report as a result until the
runner is adapted.

When integrated, the real-model run uses the configured model and may incur API charges. The runner replaces the
e-mail sender and does not use the application database. Its `--fake` option only checks the evaluation harness; it
does not satisfy the submission's real-model evaluation requirement.

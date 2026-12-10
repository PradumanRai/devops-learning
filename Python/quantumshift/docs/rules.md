# Writing rules

See the "Rule format" section of the README. Rules are validated by pydantic (`src/quantumshift/rules.py`); unknown keys are rejected, `tests.positive` and `tests.negative` are mandatory, and rule ids must be unique across all loaded directories.

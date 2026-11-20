import math

import pytest

from servewell.evaluation.budget import budget


def test_exact_budget_and_missing_split(tmp_path):
    with pytest.raises(ValueError, match="Frozen split missing"):
        budget(tmp_path / "absent.json")
    result = budget()
    counts = result["counts"]
    assert sum(r["pilot"] for r in counts.values()) == 43
    stage_calls = (4 * sum(counts["dev"].values()) +
                   2 * sum(counts["test"].values()) + sum(counts["edge"].values()))
    assert result["total"] == 5 + stage_calls + math.ceil(stage_calls * .1) + 60

"""Count the results, keep them, and compare them with the run before."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from evals.files import QuestionSet

# The name to print, and the target if there is one: (at least, percent).
METRICS: dict[str, tuple[str, tuple[bool, int] | None]] = {
    "source_correct": ("Correct source", (True, 95)),
    "source_correct_resume": ("  resume questions", None),
    "source_correct_project": ("  project questions", None),
    "generic": ("Generic questions", (False, 20)),
    "generic_resume": ("  resume questions", None),
    "generic_project": ("  project questions", None),
    "marks_match": ("Same marks as mine", (True, 80)),
    "search_top_5": ("Right code in top 5", None),
}


class Metric(BaseModel):
    count: int
    total: int
    # What can change the number: the model and the versions of the prompts.
    made_by: list[str]

    @property
    def percent(self) -> float:
        return 100 * self.count / self.total


Metrics = dict[str, Metric]


class Run(BaseModel):
    date: str
    note: str = ""
    metrics: Metrics


def question_metrics(sets: Sequence[QuestionSet]) -> Metrics:
    """The sets must be fully labelled. The totals need both kinds."""
    result: Metrics = {}
    for name in ("source_correct", "generic"):
        parts = {
            one.kind: Metric(
                count=sum(bool(getattr(question, name)) for question in one.questions),
                total=len(one.questions),
                made_by=[one.model, *one.prompts],
            )
            for one in sets
        }
        if len(parts) == 2:
            result[name] = Metric(
                count=sum(part.count for part in parts.values()),
                total=sum(part.total for part in parts.values()),
                made_by=list(dict.fromkeys(m for p in parts.values() for m in p.made_by)),
            )
        result |= {f"{name}_{kind}": part for kind, part in parts.items()}
    return result


def read_history(path: Path) -> list[Run]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Run.model_validate_json(line) for line in lines if line.strip()]


def add_to_history(path: Path, history: Sequence[Run], metrics: Metrics, note: str) -> bool:
    """Save a run, but not the same numbers again. It holds no text from the data."""
    newest: Metrics = {}
    for run in history:
        newest |= run.metrics
    if all(newest.get(name) == metric for name, metric in metrics.items()):
        return False
    run = Run(
        date=datetime.now(UTC).isoformat(timespec="seconds"), note=note, metrics=metrics
    )
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(run.model_dump(), ensure_ascii=False) + "\n")
    return True


def table(metrics: Metrics, history: Sequence[Run]) -> str:
    lines = [f"{'':22}{'now':>16}{'before':>9}   target"]
    for name, (title, target) in METRICS.items():
        metric = metrics.get(name)
        if metric is None:
            if target or name == "search_top_5":
                lines.append(f"{title:22}{'not ready':>16}")
            continue
        now = f"{metric.percent:.1f}% ({metric.count}/{metric.total})"
        old = _before(name, metric, history)
        before = f"{old.percent:.1f}%" if old else "-"
        line = f"{title:22}{now:>16}{before:>9}"
        if target:
            at_least, percent = target
            reached = metric.percent >= percent if at_least else metric.percent < percent
            words = f"{'at least' if at_least else 'under'} {percent}%"
            line += f"   {words}: {'yes' if reached else 'NO'}"
        lines.append(line)
    return "\n".join(lines)


def _before(name: str, now: Metric, history: Sequence[Run]) -> Metric | None:
    """The newest result that is not simply this one again."""
    old = (run.metrics[name] for run in reversed(history) if name in run.metrics)
    return next((metric for metric in old if metric != now), None)

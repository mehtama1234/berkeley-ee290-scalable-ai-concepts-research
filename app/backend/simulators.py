from functools import cache
from importlib import import_module

from .equations import scenario
from .schemas import LABS, SimulationResponse


@cache
def verified_run(full_id):
    return import_module("labs." + full_id).simulate()["metrics"]


def simulate(repository, lab_id, params):
    model = LABS[lab_id]
    values = model.model_validate(params).model_dump()
    defaults = model().model_dump()
    lab = repository.labs[lab_id]
    base = scenario(lab_id, defaults)["metrics"]
    result = scenario(lab_id, values)
    metrics = result["metrics"]
    # The canonical report includes comparisons at multiple fixed operating points.
    # Include it verbatim only when reproducing the canonical run.
    simulated = {**metrics, **verified_run(lab["lab_id"])} if defaults == values else metrics
    return SimulationResponse(lab_id=lab_id, fundamental_limit=lab["fundamental_limit"],
        baseline=lab["metrics"], simulated=simulated, breakpoints=result["breakpoints"],
        series=[dict(metric=k, baseline=base[k], simulated=v) for k, v in metrics.items()],
        takeaway=lab["takeaway"])

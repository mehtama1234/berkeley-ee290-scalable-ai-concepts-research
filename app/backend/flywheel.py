from .equations import flywheel
from .schemas import FlywheelInputs


def calculate(inputs: FlywheelInputs):
    return flywheel(inputs.model_dump())

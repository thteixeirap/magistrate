"""Public Magistrate contracts shared with targets such as Chronicle."""

from importlib.metadata import version

from magistrate_contracts._base import Direction, MetricType
from magistrate_contracts.calibration import CalibrationItem, CalibrationSet
from magistrate_contracts.case import Case, RequestCase
from magistrate_contracts.config import (
    DatasetConfig,
    GateConfig,
    HttpTarget,
    MetricConfig,
    PythonTarget,
    RunConfig,
    SampleConfig,
    ShellTarget,
    StatsConfig,
    SuiteConfig,
    TargetConfig,
    TraceResolverConfig,
)
from magistrate_contracts.plugins import (
    PluginContext,
    PluginParamError,
    RunImporter,
    RunImporterPlugin,
    TraceResolver,
    TraceResolverPlugin,
)
from magistrate_contracts.protocol import (
    CaseError,
    CaseOutcome,
    CaseRequest,
    ExecutionMode,
    TraceContext,
    TraceRef,
    Usage,
)
from magistrate_contracts.recorded import RecordedExecution
from magistrate_contracts.rubric import Rubric, RubricAnchor, RubricScale
from magistrate_contracts.run import (
    Aggregate,
    CaseResult,
    ConfidenceInterval,
    GitInfo,
    InfraError,
    InfraErrorKind,
    JudgeCall,
    JudgeDefinition,
    JudgeMode,
    MetricDefinition,
    RunArtifact,
    ScoreDetail,
    Totals,
)
from magistrate_contracts.trajectory import Trajectory, TrajectoryStep
from magistrate_contracts.transport import (
    Executed,
    InfraFailure,
    ProtocolViolation,
    TargetResult,
    classify_http,
    classify_shell,
)

__version__ = version("magistrate-contracts")

__all__ = [
    "Aggregate",
    "CalibrationItem",
    "CalibrationSet",
    "Case",
    "CaseError",
    "CaseOutcome",
    "CaseRequest",
    "CaseResult",
    "ConfidenceInterval",
    "DatasetConfig",
    "Direction",
    "Executed",
    "ExecutionMode",
    "GateConfig",
    "GitInfo",
    "HttpTarget",
    "InfraError",
    "InfraErrorKind",
    "InfraFailure",
    "JudgeCall",
    "JudgeDefinition",
    "JudgeMode",
    "MetricConfig",
    "MetricDefinition",
    "MetricType",
    "PluginContext",
    "PluginParamError",
    "ProtocolViolation",
    "PythonTarget",
    "RecordedExecution",
    "RequestCase",
    "Rubric",
    "RubricAnchor",
    "RubricScale",
    "RunArtifact",
    "RunConfig",
    "RunImporter",
    "RunImporterPlugin",
    "SampleConfig",
    "ScoreDetail",
    "ShellTarget",
    "StatsConfig",
    "SuiteConfig",
    "TargetConfig",
    "TargetResult",
    "Totals",
    "TraceContext",
    "TraceRef",
    "TraceResolver",
    "TraceResolverConfig",
    "TraceResolverPlugin",
    "Trajectory",
    "TrajectoryStep",
    "Usage",
    "__version__",
    "classify_http",
    "classify_shell",
]

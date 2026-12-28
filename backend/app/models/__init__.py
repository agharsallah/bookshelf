"""Table models. Importing this package registers every table's metadata."""

from app.models.activity import ActivityMinute
from app.models.app_settings import AppSettings
from app.models.artifact import Artifact
from app.models.build import Build, BuildPlanRecord
from app.models.collection import Collection, CollectionMember
from app.models.discovery import (
    DiscoveryAnswer,
    DiscoveryCard,
    DiscoveryExplanation,
    DiscoveryFeedback,
    DiscoveryPaper,
    DiscoveryPick,
    DiscoveryProfile,
    DiscoveryReport,
    DiscoveryRun,
    DiscoverySignal,
)
from app.models.document import Document, Node
from app.models.glossary import GlossaryReading, GlossaryTerm, GlossaryUse
from app.models.graph import Concept, Edge, node_ref
from app.models.job import Job
from app.models.model_run import ModelRun
from app.models.note import Note
from app.models.paper import (
    Claim,
    PaperMeta,
    PaperPass,
    PaperRating,
    PaperReference,
    PaperSet,
    PaperSynthesis,
    ReadingCandidate,
)
from app.models.pill import Feed, Pill, PillEvent, PillSession
from app.models.reading import ReadingPosition
from app.models.recall import Recall, RecallGrade, ReviewItem, ReviewLog
from app.models.saved_answer import SavedAnswer
from app.models.worker import WorkerRow

__all__ = [
    "ActivityMinute",
    "AppSettings",
    "Artifact",
    "Build",
    "BuildPlanRecord",
    "Claim",
    "Collection",
    "CollectionMember",
    "Concept",
    "DiscoveryAnswer",
    "DiscoveryCard",
    "DiscoveryExplanation",
    "DiscoveryFeedback",
    "DiscoveryPaper",
    "DiscoveryPick",
    "DiscoveryProfile",
    "DiscoveryReport",
    "DiscoveryRun",
    "DiscoverySignal",
    "Document",
    "Edge",
    "Feed",
    "GlossaryReading",
    "GlossaryTerm",
    "GlossaryUse",
    "Job",
    "ModelRun",
    "Node",
    "Note",
    "PaperMeta",
    "PaperPass",
    "PaperRating",
    "PaperReference",
    "PaperSet",
    "PaperSynthesis",
    "Pill",
    "PillEvent",
    "PillSession",
    "ReadingCandidate",
    "ReadingPosition",
    "Recall",
    "RecallGrade",
    "ReviewItem",
    "ReviewLog",
    "SavedAnswer",
    "WorkerRow",
    "node_ref",
]

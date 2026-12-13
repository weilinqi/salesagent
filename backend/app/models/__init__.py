"""
Models package
"""
# Import User first so that other models can reference it in relationships
from app.models.user import User
from app.models.profile import UserSkillLevel
from app.models.knowledge import KnowledgeDocument
from app.models.customer_table import CustomerTable, CustomerTableRow, FollowUpPreparation
from app.models.guide import UserGuideProgress

from app.models.practice import (
    Scenario,
    PracticeSession,
    PracticeDealState,
    PracticeTimer,
    PracticeMessage,
    AIClientRole,
    PracticeSummary,
    PracticeReport,
    IndustryBrief,
    Notification,
)

__all__ = [
    "User",
    "UserSkillLevel",
    "KnowledgeDocument",
    "CustomerTable",
    "CustomerTableRow",
    "FollowUpPreparation",
    "UserGuideProgress",
    "Scenario",
    "PracticeSession",
    "PracticeDealState",
    "PracticeTimer",
    "PracticeMessage",
    "AIClientRole",
    "PracticeSummary",
    "PracticeReport",
    "IndustryBrief",
    "Notification",
]

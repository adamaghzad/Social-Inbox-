from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["reader", "agent", "senior", "admin"]
Channel = Literal["email", "telegram", "whatsapp", "facebook"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=1024)
    totp: str | None = Field(default=None, max_length=10)
    remember: bool = False


class Code(Input):
    code: str = Field(min_length=6, max_length=6)


class DraftInput(Input):
    text: str | None = Field(default=None, min_length=1, max_length=12000)
    instruction: str = Field(default="", max_length=2000)


class Version(Input):
    version: int = Field(ge=1)


class SendInput(Version):
    template: dict | None = None


class TemplateDraftInput(Input):
    name: str = Field(min_length=1, max_length=512)
    language: str = Field(min_length=1, max_length=20)
    parameters: dict[str, list[str]] = Field(default_factory=dict, max_length=2)


class CategoryInput(Input):
    name: str = Field(min_length=1, max_length=100)
    desc: str = Field(min_length=3, max_length=5000)
    risk: int = Field(default=0, ge=0, le=3)
    kw: list[str] = Field(default_factory=list, max_length=100)
    pos: list[str] = Field(default_factory=list, max_length=50)
    neg: list[str] = Field(default_factory=list, max_length=50)
    attachments: list[str] = Field(default_factory=list, max_length=20)
    assignee_id: str | None = None
    actions: dict[str, bool] = Field(default_factory=lambda: {"label": True, "assign": False, "extract": False, "draft": True, "notify": False, "autosend": False})

    @field_validator("kw", "pos", "neg", "attachments")
    @classmethod
    def bounded_examples(cls, values):
        if any(len(value) > 4000 for value in values):
            raise ValueError("Exemple trop long")
        return values

    @field_validator("actions")
    @classmethod
    def no_autosend(cls, actions):
        if actions.get("autosend"):
            raise ValueError("Auto-envoi interdit")
        if set(actions) - {"label", "assign", "extract", "draft", "notify", "autosend"}:
            raise ValueError("Action inconnue")
        return {"label": False, "assign": False, "extract": False, "draft": False, "notify": False, "autosend": False, **actions}

    @model_validator(mode="after")
    def assignment_requires_member(self):
        if self.actions.get("assign") and not self.assignee_id:
            raise ValueError("Choisissez un membre pour l'assignation")
        return self


class RuleInput(Input):
    condition: str = Field(min_length=1, max_length=500)
    terms: list[str] = Field(min_length=1, max_length=40)
    minimum: int = Field(ge=0, le=3)
    enabled: bool = True
    kind: Literal["keywords", "amount_gt", "vip"] = "keywords"

    @model_validator(mode="after")
    def valid_rule(self):
        if self.kind == "amount_gt" and (len(self.terms) != 1 or not self.terms[0].replace(".", "", 1).isdigit() or float(self.terms[0]) < 0):
            raise ValueError("Seuil numérique positif requis")
        return self


class Toggle(Input):
    enabled: bool


class ListInput(Input):
    kind: Literal["block", "allow"]
    value: str = Field(min_length=1, max_length=254)


class SpamAction(Input):
    action: Literal["legit", "block"]


class Decision(Input):
    id: str
    accept: bool


class BatchReview(Input):
    decisions: list[Decision] = Field(max_length=1000)


class AccountInput(Input):
    channel: Channel
    external_id: str = Field(min_length=1, max_length=254)
    name: str = Field(min_length=1, max_length=200)
    credentials: dict[str, str]
    config: dict = Field(default_factory=dict)
    enabled: bool = True


class UserInput(Input):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=1024)
    role: Role
    phone: str | None = Field(default=None, pattern=r"^\+[1-9]\d{6,14}$")


class RoleInput(Input):
    role: Role
    active: bool = True


class CandidateStatus(Input):
    status: Literal["Nouveau", "À étudier", "Entretien", "Refusé", "Archivé"]


class KnowledgeInput(Input):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=200000)
    approved: bool = False
    roles: list[Role] = Field(default_factory=lambda: ["agent", "senior", "admin"])


class RiskCorrection(Input):
    level: int = Field(ge=0, le=3)
    reason: str = Field(min_length=5, max_length=500)


class PolicyInput(Input):
    sla_minutes: list[int] = Field(min_length=4, max_length=4)
    autosend: bool = False

    @field_validator("sla_minutes")
    @classmethod
    def positive_delays(cls, values):
        if any(v < 1 or v > 10080 for v in values):
            raise ValueError("Délai hors limites")
        return values


class ReconcileInput(Input):
    provider_id: str = Field(min_length=1, max_length=254)
    evidence: str = Field(min_length=10, max_length=1000)

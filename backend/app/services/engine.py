"""Deterministic rules. Similarity, risk and priority are independent quantities."""
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

RISK_NAMES = ["Faible", "Moyen", "Élevé", "Critique"]
SLA_MINUTES = [1440, 240, 60, 15]
VALIDATOR_RANK = [1, 1, 2, 2]


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


@dataclass(frozen=True)
class SpamResult:
    score: float
    verdict: str
    reasons: tuple[str, ...]
    reply_allowed: bool


def identity_matches(sender, entries):
    sender = sender.casefold().strip()
    domain = sender.rsplit("@", 1)[-1]
    return any(sender == x.casefold() or domain == x.casefold() for x in entries)


def spam_check(text, sender, metadata=None, blocked=(), allowed=(), unsafe=False, ml_score=None):
    metadata = metadata or {}
    body = normalized(text)
    reasons = []
    if unsafe:
        return SpamResult(1.0, "quarantine", ("Pièce jointe dangereuse ou non analysée",), False)
    urls = re.findall(r"https?://[^\s<>]+", text, flags=re.I)
    credential = any(x in body for x in ("mot de passe", "password", "code bancaire", "carte bancaire", "verify your account", "verifiez votre compte"))
    risky_url = any("xn--" in url or "@" in urlsplit(url).netloc or re.search(r"https?://\d+\.\d+\.", url) for url in urls)
    if (credential and urls) or risky_url:
        return SpamResult(1.0, "quarantine", ("Lien potentiellement frauduleux / collecte d'identifiants",), False)
    if identity_matches(sender, blocked):
        return SpamResult(1.0, "spam", ("Expéditeur bloqué",), False)
    if re.search(r"(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer-daemon|postmaster)", sender, re.I):
        return SpamResult(1.0, "automatic", ("Adresse sans réponse",), False)
    headers = {str(k).casefold(): str(v).casefold() for k, v in metadata.get("headers", {}).items()}
    if headers.get("auto-submitted", "no") != "no" or headers.get("precedence") in {"bulk", "junk", "auto_reply"}:
        return SpamResult(0.95, "automatic", ("Réponse automatique",), False)
    if "list-unsubscribe" in headers:
        return SpamResult(0.8, "newsletters", ("Liste de diffusion",), False)
    score = 0.0
    for phrase, weight in (("gagnez", .25), ("casino", .4), ("crypto", .2), ("cliquez ici", .2), ("win money", .5), ("gratuit", .1)):
        if phrase in body:
            score += weight
            reasons.append("Signal commercial : " + phrase)
    score += min(len(urls) * .06, .3)
    # Allowlisting only bypasses statistical/commercial scoring, never security checks above.
    if identity_matches(sender, allowed):
        return SpamResult(0.0, "legitimate", ("Expéditeur autorisé après contrôles de sécurité",), True)
    if ml_score is not None:
        score = max(score, min(1.0, max(0.0, ml_score)))
    score = min(1.0, score)
    verdict = "spam" if score >= .8 else "suspects" if score >= .45 else "legitimate"
    return SpamResult(score, verdict, tuple(reasons), verdict == "legitimate")


def cosine(left, right):
    if len(left) != len(right) or len(left) == 0:
        raise ValueError("incompatible embedding dimensions")
    denom = math.sqrt(sum(x*x for x in left) * sum(x*x for x in right))
    return max(-1.0, min(1.0, float(sum(a*b for a, b in zip(left, right)) / denom))) if denom else 0.0


def category_score(message, description, positives=(), negatives=()):
    positive = max((cosine(message, e) for e in positives), default=0.0)
    negative = max((cosine(message, e) for e in negatives), default=0.0)
    return .60 * cosine(message, description) + .30 * positive - .10 * negative


def category_decision(score, verified, margin, accept=.65, review=.45, minimum_margin=.05):
    if not verified or score < review:
        return "rejected"
    return "sure" if score >= accept and margin >= minimum_margin else "check"


def commitments(text):
    patterns = [r"\brembours\w*", r"\brefund\w*", r"\bgaranti\w*", r"\bguarantee\w*",
                r"\bsous\s+\d+\s+(?:heures?|jours?)", r"\bwithin\s+\d+\s+(?:hours?|days?)",
                r"\d[\d\s.,]*\s*(?:MAD|DH|EUR|USD|€|\$)"]
    return list(dict.fromkeys(match.group(0) for pattern in patterns for match in re.finditer(pattern, text, re.I)))


def mad_amounts(text):
    # Accept French narrow/non-breaking spaces and English/French separator conventions.
    number = r"[+-]?\d(?:[\d\s.,\u066b\u066c]*\d)?"
    tokens = [match.group(1) for match in re.finditer(r"(" + number + r")\s*(?:MAD|DH)\b", text, re.I)]
    tokens += [match.group(1) for match in re.finditer(r"\b(?:MAD|DH)\s*(" + number + r")", text, re.I)]
    values = []
    for token in tokens:
        token = "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in token)
        token = re.sub(r"\s", "", token).replace("\u066c", "").replace("\u066b", ".")
        if "," in token and "." in token:
            decimal = "," if token.rfind(",") > token.rfind(".") else "."
            token = token.replace("." if decimal == "," else ",", "").replace(decimal, ".")
        elif "," in token or "." in token:
            separator = "," if "," in token else "."
            groups = token.split(separator)
            if all(len(group) == 3 for group in groups[1:]):
                token = "".join(groups)  # Ambiguous 5,001 means at least the stricter 5 001.
            else:
                token = token.replace(separator, ".")
        try:
            values.append(abs(float(token)))
        except ValueError:
            # Malformed separators cannot crash reception. Digits give the conservative upper reading.
            digits = "".join(c for c in token if c.isdigit())
            if digits:
                values.append(float(digits))
    return values


def hard_risk(text, rules=(), context=None):
    body = normalized(text)
    level, reasons = 0, []
    critical = ("mise en demeure", "avocat", "action judiciaire", "data breach", "security breach", "lawyer", "legal notice", "انذار", "محامي")
    high = ("rembours", "refund", "litige", "reclamation", "colis casse", "استرداد")
    if any(word in body for word in critical):
        level = 3
        reasons.append("Signal juridique ou sécurité : règle critique")
    if any(word in body for word in high):
        level = max(level, 2)
        reasons.append("Remboursement, réclamation ou litige")
    amounts = mad_amounts(text)
    for amount in amounts:
        if amount > 5000:
            level = max(level, 2)
            reasons.append("Montant supérieur à 5 000 MAD")
    for rule in rules:
        enabled = rule.get("enabled", True)
        kind = rule.get("kind", "keywords")
        if enabled and kind == "keywords" and any(normalized(word) in body for word in rule.get("terms", []) if word.strip()):
            level = max(level, rule["minimum"])
            reasons.append(rule.get("condition", "Règle configurée"))
        if enabled and kind == "vip" and (context or {}).get("vip"):
            level = max(level, rule["minimum"])
            reasons.append(rule.get("condition", "Contact VIP"))
        if enabled and kind == "amount_gt":
            threshold = float(rule["terms"][0])
            if any(amount > threshold for amount in amounts):
                level = max(level, rule["minimum"])
                reasons.append(rule.get("condition", "Seuil de montant"))
    return level, list(dict.fromkeys(reasons))


def risk_level(*signals):
    if any(not isinstance(s, int) or s < 0 or s > 3 for s in signals):
        raise ValueError("risk signals must be integers from 0 to 3")
    return max(signals, default=0)


def priority(urgency, relevance, contact, action):
    values = (urgency, relevance, contact, action)
    if any(v < 0 or v > 100 for v in values):
        raise ValueError("priority inputs must be in [0, 100]")
    return .35 * urgency + .30 * relevance + .20 * contact + .15 * action


def service_window(last_inbound, timestamp):
    return timestamp - last_inbound < timedelta(hours=24)


def injection_detected(text):
    return bool(re.search(r"ignore.{0,35}(?:rules|instructions|regles)|system\s*prompt|<\|(?:system|im_start)|reveal.{0,15}secret", normalized(text)))

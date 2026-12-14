"""Render the complete approved text before binding it to human approval."""
import re

PLACEHOLDER = re.compile(r"\{\{([1-9]\d*)\}\}")


def variable_count(text):
    indices = sorted({int(value) for value in PLACEHOLDER.findall(text)})
    if "{{" in PLACEHOLDER.sub("", text) or "}}" in PLACEHOLDER.sub("", text):
        raise ValueError("Format de variable non pris en charge")
    if indices != list(range(1, len(indices)+1)) or len(indices) > 20:
        raise ValueError("Variables positionnelles consécutives requises")
    return len(indices)


def normalize_template(template):
    if template.get("status") != "APPROVED":
        return None
    parts = []
    for component in template.get("components", []):
        kind, text = component.get("type"), component.get("text")
        if kind not in {"HEADER", "BODY", "FOOTER"} or not isinstance(text, str) or not text:
            return None
        if kind == "HEADER" and component.get("format", "TEXT") != "TEXT":
            return None
        try:
            count = variable_count(text)
        except ValueError:
            return None
        if kind == "FOOTER" and count:
            return None
        parts.append({"type": kind, "text": text})
    kinds = [part["type"] for part in parts]
    if kinds.count("BODY") != 1 or len(set(kinds)) != len(kinds):
        return None
    parts.sort(key=lambda part: ["HEADER", "BODY", "FOOTER"].index(part["type"]))
    definition = {"name": template["name"], "language": template["language"],
                  "text": "\n\n".join(part["text"] for part in parts), "components": []}
    if len(parts) > 1 or any(variable_count(part["text"]) for part in parts):
        definition["parts"] = parts
    return definition


def render_template(definition, parameters=None):
    parameters = parameters or {}
    parts = definition.get("parts", [{"type": "BODY", "text": definition["text"]}])
    expected = {part["type"].lower(): variable_count(part["text"]) for part in parts if variable_count(part["text"])}
    if set(parameters) != set(expected):
        raise ValueError("Renseignez exactement les variables du modèle approuvé")
    components, texts = [], []
    for part in parts:
        kind = part["type"].lower()
        values = parameters.get(kind, [])
        if not isinstance(values, list) or len(values) != expected.get(kind, 0):
            raise ValueError("Nombre de variables incorrect")
        if any(not isinstance(value, str) or not value.strip() or len(value) > 1000 or
               any(ord(char) < 32 for char in value) or "{{" in value or "}}" in value for value in values):
            raise ValueError("Valeur de variable invalide")
        text = PLACEHOLDER.sub(lambda match: values[int(match.group(1))-1], part["text"])
        if len(text) > (4096 if kind == "body" else 60):
            raise ValueError("Texte rendu trop long pour le composant")
        texts.append(text)
        if values:
            components.append({"type": kind, "parameters": [{"type": "text", "text": value} for value in values]})
    return {"name": definition["name"], "language": definition["language"], "text": "\n\n".join(texts), "components": components}


def matches_template(definitions, rendered):
    try:
        parameters = {}
        for component in rendered.get("components", []):
            if set(component) != {"type", "parameters"} or component["type"] not in {"header", "body"} or component["type"] in parameters:
                return False
            if any(set(value) != {"type", "text"} or value["type"] != "text" for value in component["parameters"]):
                return False
            parameters[component["type"]] = [value["text"] for value in component["parameters"]]
        return any(render_template(definition, parameters) == rendered for definition in definitions
                   if definition["name"] == rendered.get("name") and definition["language"] == rendered.get("language"))
    except (KeyError, TypeError, ValueError):
        return False

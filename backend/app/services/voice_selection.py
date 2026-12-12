"""Resolve TTS voice, including sessions created with a mislabeled voice option."""

import re
from typing import Any

DEFAULT_MALE_VOICE = "male-qn-qingse"
DEFAULT_FEMALE_VOICE = "female-chengshu"
MISLABELED_MALE_VOICE = "Chinese (Mandarin)_Lyrical_Voice"

FEMALE_IDENTITY = re.compile(r"妈妈|母亲|奶奶|姥姥|外婆|祖母|女士|女性|女家长|女学生|女儿本人|姨妈|姑姑|婶婶|阿姨")
MALE_IDENTITY = re.compile(r"爸爸|父亲|爷爷|姥爷|外公|祖父|先生|男性|男家长|男学生|儿子本人|叔叔|伯伯|舅舅")


def _female_customer(customer_context: dict[str, Any] | None) -> bool:
    profile = (customer_context or {}).get("preparation") or {}
    for field in (profile.get("customer_name"), profile.get("target")):
        value = str(field or "").strip()
        female = bool(FEMALE_IDENTITY.search(value))
        male = bool(MALE_IDENTITY.search(value))
        if female != male:
            return female
    return False


def resolve_voice(role_config: dict[str, Any] | None, customer_context: dict[str, Any] | None = None) -> str:
    voice = (role_config or {}).get("voice") or ""
    if _female_customer(customer_context) and voice in ("", MISLABELED_MALE_VOICE):
        return DEFAULT_FEMALE_VOICE
    return voice or DEFAULT_MALE_VOICE

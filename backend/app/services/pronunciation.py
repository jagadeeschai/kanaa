"""How narration is said, as against how it is written: a voice reads a capitalised word letter by letter (ACCOUNT as
"A C C O U N T"), so each line is rewritten for speech before it goes to the voice. Captions keep the written words.

- A word in the lexicon is said as the lexicon says (SQL "sequel", JSON "jay-son", ACCOUNTADMIN "account admin").
  The built-in lexicon covers data and cloud terms; the owner's own entries (set_pronunciation) come first.
- A capitalised English word is said as a word: ACCOUNT, NULL, CREATE, OVERRIDE (and their plurals).
- A name written with underscores is said in its parts: DATA_RETENTION_TIME_IN_DAYS "data retention time in days".
- Anything else in capitals is an acronym and is left for the voice to spell: MFA, DML, SPCS.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from app.core.config import settings

BUILT_IN = {
    # Said as words, the way engineers say them.
    'SQL': 'sequel', 'NoSQL': 'no-sequel', 'MySQL': 'my-sequel', 'PostgreSQL': 'postgres', 'SnowSQL': 'snow-sequel',
    'JSON': 'jay-son', 'YAML': 'yamel', 'SCIM': 'skim', 'SAML': 'sam-el', 'OAuth': 'oh-auth', 'OAUTH': 'oh-auth',
    'GUI': 'gooey', 'ASCII': 'askee', 'CRUD': 'crud', 'DAG': 'dag', 'DAGs': 'dags', 'NAT': 'nat', 'WAN': 'wan', 'LAN': 'lan',
    'RBAC': 'R-back', 'DAC': 'dack', 'ABAC': 'A-back', 'SaaS': 'sass', 'PaaS': 'pass', 'IaaS': 'eye-as',
    'TOML': 'tommel', 'CSV': 'C S V', 'TSV': 'T S V', 'UUID': 'U U I D', 'GUID': 'goo-id',
    # Spelled, where a voice would otherwise say a word.
    'PAT': 'P A T', 'PATs': 'P A Ts', 'IAM': 'I A M', 'AWS': 'A W S', 'GCP': 'G C P', 'API': 'A P I', 'APIs': 'A P Is',
    'CLI': 'C L I', 'PCI': 'P C I', 'ID': 'I D', 'IDs': 'I Ds', 'IP': 'I P', 'OS': 'O S', 'UI': 'U I', 'DB': 'D B', 'IT': 'I T',
    'US': 'U S', 'EU': 'E U', 'UDFs': 'U D Fs', 'UDTFs': 'U D T Fs', 'ETL': 'E T L', 'ELT': 'E L T', 'S3': 'S three',
    'XS': 'extra small', 'XL': 'extra large', 'XXL': 'double extra large', '2XL': 'two X L', '3XL': 'three X L', '4XL': 'four X L',
    'HIPAA': 'hippa', 'GDPR': 'G D P R', 'SOC': 'sock', 'FedRAMP': 'fed-ramp', 'ITAR': 'eye-tar',
    # Snowflake's own names.
    'ACCOUNTADMIN': 'account admin', 'SYSADMIN': 'sys admin', 'SECURITYADMIN': 'security admin', 'USERADMIN': 'user admin',
    'ORGADMIN': 'org admin', 'GLOBALORGADMIN': 'global org admin', 'SnowPro': 'snow pro', 'Snowpark': 'snow-park',
    'Snowpipe': 'snow-pipe', 'Unistore': 'uni-store', 'Fail-safe': 'fail safe', 'INFO': 'info', 'MAX': 'max', 'MIN': 'min',
    'SYS': 'sys', 'ORG': 'org', 'UNDROP': 'un-drop', 'TTL': 'T T L', 'LAG': 'lag',
}
SHORT = frozenset('am an as at be by do go he if in is it me my no of on or so to up us we'.split())
TOKEN = re.compile(r"(?<![\w-])([A-Za-z0-9][A-Za-z0-9_]*(?:-[A-Za-z][A-Za-z]*)?)(?![\w])")


@lru_cache(maxsize=1)
def _english() -> frozenset[str]:
    for path in (Path('/usr/share/dict/words'), Path('/usr/dict/words')):
        if path.is_file():
            return frozenset(word.strip().lower() for word in path.read_text(errors='ignore').split() if word.isalpha())
    return frozenset()


def own_path() -> Path:
    return settings.data_dir / 'voice' / 'pronunciations.json'


def own() -> dict[str, str]:
    try:
        found = json.loads(own_path().read_text())
        return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def set_own(term: str, say: str | None) -> dict[str, str]:
    """The owner's way to say `term` (exactly as written), or none to go back to the built-in way."""
    term = term.strip()
    if not term or len(term) > 60 or (say is not None and (not say.strip() or len(say) > 120)):
        raise ValueError('Give a term (up to 60 characters) and how to say it (up to 120).')
    found = own()
    if say is None:
        found.pop(term, None)
    else:
        found[term] = say.strip()
    own_path().parent.mkdir(parents=True, exist_ok=True)
    own_path().write_text(json.dumps(found, ensure_ascii=False, indent=1))
    return found


def _word(word: str, lexicon: dict[str, str]) -> str:
    if word in lexicon:
        return lexicon[word]
    if word.upper() in lexicon and word.isupper():
        return lexicon[word.upper()]
    if '_' in word:
        return ' '.join(_word(part, lexicon) for part in word.split('_') if part)
    if not word.isupper() or len(word) < 2 or not word.isalpha():
        return word
    lower, english = word.lower(), _english()
    if len(word) == 2:  # Two letters are an acronym (AI, ML) unless a common little word.
        return lower if lower in SHORT else word
    if lower in english or (lower.endswith('s') and lower[:-1] in english) or (lower.endswith('es') and lower[:-2] in english):
        return lower
    return word  # An acronym: the voice spells it.


def spoken(text: str, lexicon: dict[str, str] | None = None) -> str:
    """The line as the voice should say it."""
    words = {**BUILT_IN, **(own() if lexicon is None else lexicon)}
    return TOKEN.sub(lambda match: _word(match.group(1), words), text)


def changes(text: str, lexicon: dict[str, str] | None = None) -> dict[str, str]:
    """The words said differently from how they are written: {written: said}."""
    words = {**BUILT_IN, **(own() if lexicon is None else lexicon)}
    found = {}
    for match in TOKEN.finditer(text):
        said = _word(match.group(1), words)
        if said != match.group(1):
            found[match.group(1)] = said
    return found

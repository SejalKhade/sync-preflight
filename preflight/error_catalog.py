"""Catalog of the checks this project runs.

Two kinds of entries:

1. DOCUMENTED errors: error codes and messages that Agave publishes in its public
   Procore-to-Viewpoint-Vista sync documentation. The code and message text are
   copied from those pages. Nothing here describes Agave internals beyond what the
   public pages say.

2. PROPOSED advisory checks: checks this project adds. They are NOT Agave errors.
   They flag records that would sync successfully but may sync incorrectly.
"""

TROUBLESHOOTING_URL = "https://sync-docs.agaveapi.com/docs/category/troubleshooting-errors-3"
FAQ_URL = "https://sync-docs.agaveapi.com/docs/procore-and-vista/FAQs"
API_FAQ_URL = "https://agaveapi.com/faq"

DOCUMENTED = "documented"
PROPOSED = "proposed"

DEPENDENCY = "dependency"   # fails because a referenced record is not in Vista yet
RECORD = "record"           # fails because of the record's own data
ADVISORY = "advisory"       # would sync, but the data looks inconsistent

CATALOG = {
    "0504": {
        "message": "Associated AP Invoice is Not Synced",
        "applies_to": "AP Payment",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0505": {
        "message": "AR Invoices with no line items cannot be synced to Vista",
        "applies_to": "AR Invoice",
        "kind": RECORD,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0508": {
        "message": "Associated Subcontract is Not Synced",
        "applies_to": "AP Invoice",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0509": {
        "message": "Associated Cost Code is Not Synced",
        "applies_to": "AP Invoice line, AR Invoice line, Budget Line",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0529": {
        "message": "Associated Cost Type is Not Synced",
        "applies_to": "AP Invoice line, Budget Line",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0530": {
        "message": "Associated Employee is Not Synced",
        "applies_to": "Timecard",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0531": {
        "message": "Associated Vendor is Not Synced",
        "applies_to": "Subcontract, AP Invoice",
        "kind": DEPENDENCY,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0563": {
        "message": "The unit of measure field is required.",
        "applies_to": "Budget Line",
        "kind": RECORD,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "0565": {
        "message": "Phase Code is Locked",
        "applies_to": "Budget Line",
        "kind": RECORD,
        "origin": DOCUMENTED,
        "source": TROUBLESHOOTING_URL,
    },
    "UOM-NS": {
        "message": "The Unit of Measure associated with this model has not been synced",
        "applies_to": "Budget Line",
        "kind": RECORD,
        "origin": DOCUMENTED,
        "source": FAQ_URL,
        "note": "Message text is published in the FAQ without a numeric code. "
                "'UOM-NS' is a label used only inside this project.",
    },
    "ADV-CODE": {
        "message": "Cost code partially matches more than one Vista phase code",
        "applies_to": "AP Invoice line, AR Invoice line, Budget Line",
        "kind": ADVISORY,
        "origin": PROPOSED,
        "source": FAQ_URL,
        "note": "The FAQ states a phase code is valid if it fully matches a company "
                "phase code or matches its first N characters. When the first N "
                "characters match several phase codes, the target is ambiguous.",
    },
    "ADV-JOB": {
        "message": "Description names a different job than the record's job",
        "applies_to": "AP Invoice, AR Invoice",
        "kind": ADVISORY,
        "origin": PROPOSED,
        "source": None,
        "note": "Free-text check. Reviewed by Claude when an API key is provided.",
    },
    "ADV-AMT": {
        "message": "Description states a billed total that differs from the record amount",
        "applies_to": "AP Invoice, AR Invoice",
        "kind": ADVISORY,
        "origin": PROPOSED,
        "source": API_FAQ_URL,
        "note": "Agave's FAQ notes that several source systems return dollar amounts "
                "as strings, so amounts are parsed from strings here.",
    },
}

LLM_REVIEWED_CODES = {"ADV-JOB", "ADV-AMT"}


def describe(code: str) -> str:
    entry = CATALOG.get(code)
    return f"{code}: {entry['message']}" if entry else code

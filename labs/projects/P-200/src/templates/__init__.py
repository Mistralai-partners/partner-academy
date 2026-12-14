"""String templates for the synthetic contracts, one set per contract type.

Each clause sits under a numbered heading whose words name the clause kind ("3. Governing law"), so
every contract has one right list of clauses. The seed only picks between the sentence variants
marked VARIANTS; it never changes a value a playbook rule reads.
"""

from string import Template

HEADER = Template(
    "KESTERWOLD GROUP BV - SUPPLIER CONTRACT\n"
    "Contract ID: $contract_id    Supplier ID: $supplier_id\n"
    "\n"
    "# $title\n"
    "\n"
    'This agreement is made between Kesterwold Group BV ("Kesterwold"), a facilities management '
    'company in the Netherlands, and $supplier_name ("the Supplier").'
)

SIGNATURES = (
    "Signed for Kesterwold: Head of Procurement\n"
    "Signed for the Supplier: Managing Director"
)

PREAMBLE = {
    "nda": Template(
        "This agreement protects confidential information shared by both parties while they discuss "
        "$purpose. Neither party is obliged to buy or supply anything under it."
    ),
    "service_agreement": Template(
        "Under this agreement the Supplier provides $service at the office campuses Kesterwold "
        "manages, as ordered by Kesterwold's site managers."
    ),
    "data_processing_agreement": Template(
        "The Supplier processes personal data on Kesterwold's behalf to run $system. This agreement "
        "sets out how the Supplier handles that data."
    ),
}

# Clause kind -> (heading, body template)
CLAUSES = {
    "confidentiality": (
        "Confidentiality",
        Template(
            "Each party keeps the other party's confidential information secret and uses it only for "
            "the discussions described above. $variant"
        ),
    ),
    "term": (
        "Term",
        Template("$term_text"),
    ),
    "governing_law": (
        "Governing law",
        Template("This agreement is governed by the laws of $law. $variant"),
    ),
    "liability": (
        "Liability",
        Template("$liability_text"),
    ),
    "payment": (
        "Payment",
        Template("Kesterwold pays each undisputed invoice within $payment_days days of receiving it. $variant"),
    ),
    "data_location": (
        "Data location",
        Template("The Supplier stores and processes Kesterwold's personal data only in $location."),
    ),
    "breach_notification": (
        "Breach notification",
        Template(
            "The Supplier notifies Kesterwold of any personal data breach within $breach_window of "
            "becoming aware of it. $variant"
        ),
    ),
    "sub_processors": (
        "Sub-processors",
        Template(
            "The Supplier gives Kesterwold at least $notice_days days' written notice before it engages "
            "a new sub-processor, so that Kesterwold can object."
        ),
    ),
}

# Boilerplate sentences the seed picks from. None of them changes what a rule reads.
VARIANTS = {
    "confidentiality": [
        "Each party may share the information with its own staff who need it for that purpose.",
        "Information that is already public is not confidential under this agreement.",
        "On request, each party returns or destroys the other party's confidential information.",
    ],
    "governing_law": [
        "The parties first try to settle any dispute between them in good faith.",
        "A dispute that the parties can't settle goes to the competent courts of that country.",
    ],
    "payment": [
        "Invoices quote Kesterwold's purchase order number.",
        "The Supplier sends invoices monthly, after the work is done.",
    ],
    "breach_notification": [
        "The notice describes the breach and the steps the Supplier has taken.",
        "The Supplier keeps Kesterwold informed until the breach is resolved.",
    ],
}

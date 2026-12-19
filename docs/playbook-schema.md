# Playbook YAML schema

The schema below is derived from the Pydantic v2 models in
`src/rulebook/models.py` (`Playbook`, `PlaybookRule`, `FallbackBand`,
`SurgicalExemplar`, `PrecedentRef`, `CompanyProfile`). A tracked,
synthetic example lives at
[`examples/sample_playbook.yaml`](https://github.com/getrulebook/rulebook-legal/blob/main/examples/sample_playbook.yaml).
Treat the models as authoritative: unknown fields are rejected by the
store, and the `version` stamp is the package version (WC-02), not a
hand-edited number.

## Top level: `Playbook`

| Field | Type | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `version` | string | package version | Schema and release stamp; `scripts/check_versions.py` keeps it in sync |
| `name` | string | `Rulebook Living Playbook` | Display name |
| `our_role` | `vendor` \| `customer` | `vendor` | Which side of the table "we" sit on |
| `updated_at` | string | `""` | Last write timestamp (ISO) |
| `company_profile` | `CompanyProfile` or null | null | Caps, law, venues, insurance, SLA (below) |
| `rules` | list of `PlaybookRule` | `[]` | One rule per clause topic |

## `PlaybookRule`

| Field | Type | Required | Meaning |
| :--- | :--- | :--- | :--- |
| `clause_id` | string | yes | Stable topic id, for example `liability_cap` or `assignment` |
| `title` | string | yes | Human title shown in the editor |
| `our_role` | `vendor` \| `customer` | no (`vendor`) | Role the preferred position assumes |
| `lock_state` | `draft` \| `approved` \| `locked` | no (`approved`) | `locked` rules are never auto-accepted or auto-rewritten |
| `favorable_direction` | string | no | Which party the clause should favor, in words |
| `preferred_position` | string | yes | The instruction sent to the reviewer |
| `standard_language` | string | no | House fallback wording used for replacements |
| `acceptable_range` | list of `FallbackBand` | no (`[]`) | Conditional bands that still count as acceptable |
| `walk_away_red_lines` | list of strings | no (`[]`) | Lines that escalate instead of editing |
| `surgical_exemplars` | list of `SurgicalExemplar` | no (`[]`) | Real before/after spans from past deals |
| `precedents` | list of `PrecedentRef` | no (`[]`) | Cited past-deal evidence |
| `metadata` | object | no (`{}`) | Free-form annotations |

### `FallbackBand`

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `condition` | string (`any` default) | When this band applies |
| `position` | string | The acceptable position under that condition |
| `max_limit` | string | Ceiling for the band, if any |

### `SurgicalExemplar`

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `before_span` / `after_span` | string | The counterparty text and the lawyer's accepted replacement |
| `diff_words` | integer | Word-level diff size of the pair |
| `source_deal` | string | Deal identifier (synthetic or internal id only in tracked files) |
| `notes` | string | Why the edit was made |

### `PrecedentRef`

| Field | Type | Meaning |
| :--- | :--- | :--- |
| `deal_id` | string | Source deal id |
| `section` / `clause_heading` | string | Where in that agreement the precedent lives |
| `date` | string | Deal date |
| `deal_tier` | string (`standard` default) | Tier label for weighting |
| `outcome` | `held_preferred` \| `accepted_fallback` \| `conceded` \| `silent_accept` | How the negotiation ended |
| `summary` / `quote` | string | Short summary and the cited span |

## `CompanyProfile`

Profile fields feed the reviewer and the invariant checks, so keep the
numbers current. The full field list is in `models.py`; the ones that
change review behavior most are:

| Field | Meaning |
| :--- | :--- |
| `company_legal_name`, `legal_notice_email` | Identity used in onboarding and outputs |
| `our_role`, `preferred_governing_law`, `acceptable_venues`, `exclude_un_cisg` | Seat, law, and venue posture |
| `liability_cap`, `super_cap` | The two ceilings invariant checks compare against |
| `insurance_cgl_limit`, `insurance_cyber_eo_limit` | Minimum insurance floors |
| `payment_terms_preferred`, `payment_terms_fallback` | Net terms posture |
| `sla_uptime`, `support_response_standard`, `support_response_paid`, `sla_credit_cap` | SLA table expectations |
| `no_llm_training_on_customer_data`, `retain_anonymized_telemetry` | Data-handling posture flags surfaced to users |
| `onboarding_completed`, `onboarding_tier`, `uploaded_docs_count`, `updated_at` | Onboarding state |

## Minimal example

```yaml
version: "0.2.0b1"  # stamp matches the installed package version
name: Rulebook Living Playbook
our_role: vendor
company_profile:
  company_legal_name: Acme Cloud, Inc.
  legal_notice_email: legal@acme.example
  preferred_governing_law: Delaware
  liability_cap: 1x 12-month fees
  super_cap: 2x 12-month fees (max $1M) for security/indemnity
rules:
  - clause_id: liability_cap
    title: Limitation of Liability
    lock_state: locked
    preferred_position: Cap direct damages at fees paid in the prior 12 months.
    standard_language: >-
      In no event shall either party's aggregate liability exceed the
      fees paid under this agreement in the twelve months preceding
      the claim.
    walk_away_red_lines:
      - Unlimited liability for any claim type
    acceptable_range:
      - condition: Willful infringement carve-out
        position: Higher super-cap permitted for IP indemnity only
        max_limit: 2x 12-month fees
```

Prefer generating Playbooks with `init-saas`, `template init-playbook`,
or `mine` over hand-writing YAML, and review any generated file in the
Playbook editor before locking rules.

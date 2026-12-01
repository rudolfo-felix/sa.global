# Not done

## Outside the take-home scope

- MLflow tracking, a DSPy optimizer, streaming responses and Docker. The brief makes optimization and Docker optional; no MLflow workflow is needed for the local assignment.
- Production authentication/authorization, distributed write coordination, managed database, schema migrations, operational monitoring and rate limiting.
- C4 context, container and component diagrams now describe the take-home implementation in `docs/architecture.md`. A production-specific C4 deployment view and target architecture were not created; they should follow decisions about hosting, identity, networking, recovery and operational ownership.

## Known limits

- Natural-language interpretation is evaluated against the ten official gold questions and ten additional scenarios. Other phrasings and unrelated questions may require clarification or be declined; the system does not claim general-purpose coverage.
- The additional scenarios are a focused regression set, not a broad production evaluation corpus.
- Token and latency logs estimate application payloads. They do not represent provider-billed token usage; the Azure portal is authoritative for billing.
- Non-gold availability periods assume eight hours per weekday and do not account for public holidays.

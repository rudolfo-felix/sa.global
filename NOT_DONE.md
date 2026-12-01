# Not done

- DSPy optimizer, MLflow, streaming responses and Docker are omitted.
- The custom scenarios are focused regression checks for the take-home flows, not a broad production evaluation corpus.
- Arbitrary prompts and every possible paraphrase are not guaranteed. Verified coverage is the ten official gold questions plus the ten documented custom scenarios; unsupported or ambiguous requests should be clarified/refused.
- Token logs are application-payload estimates, not provider-billed usage. The Azure portal remains the source of billing truth.
- Authentication, distributed deployment concurrency, production monitoring and a managed database are outside this local take-home implementation.
